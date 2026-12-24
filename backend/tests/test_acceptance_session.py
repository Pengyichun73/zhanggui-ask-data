import importlib.util
from pathlib import Path

import httpx
import pytest


def session_module(monkeypatch, saved=None):
    source = Path(__file__).resolve().parents[2] / "scripts/backend-acceptance-session.py"
    specification = importlib.util.spec_from_file_location("acceptance_session", source)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    storage = {"record": saved}
    monkeypatch.setattr(module, "session_record", lambda directory: storage["record"])
    monkeypatch.setattr(module, "save_session_record", lambda record, directory: storage.update(record=record))
    monkeypatch.setattr(module, "remove_session_record", lambda directory: storage.update(record=None))
    return module, storage


@pytest.mark.asyncio
async def test_existing_session_is_verified_without_login_or_logout(monkeypatch):
    record = {"username": "admin", "account_id": "account", "token": "synthetic-session"}
    module, storage = session_module(monkeypatch, record)
    requests = []

    def handle(request):
        requests.append((request.method, request.url.path))
        return httpx.Response(200, json={"user": {"username": "admin", "id": "account"}})

    async with httpx.AsyncClient(base_url="http://test", transport=httpx.MockTransport(handle)) as client:
        result = await module.establish_acceptance_session(client, {})
    assert result["authenticated"]
    assert result["source"] == "reused_application_session"
    assert requests == [("GET", "/api/v1/auth/me")]
    assert storage["record"] == record
    assert "token" not in result


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 403, 503])
async def test_invalid_or_unavailable_session_does_not_repeatedly_login(monkeypatch, status):
    module, storage = session_module(monkeypatch, {"username": "admin", "account_id": "account", "token": "synthetic"})
    requests = []

    def handle(request):
        requests.append(request.url.path)
        return httpx.Response(status, json={})

    async with httpx.AsyncClient(base_url="http://test", transport=httpx.MockTransport(handle)) as client:
        result = await module.establish_acceptance_session(client, {})
    assert not result["authenticated"]
    assert requests == ["/api/v1/auth/me"]
    assert (storage["record"] is None) == (status == 401)


@pytest.mark.asyncio
async def test_first_login_saves_only_verified_session_not_password(monkeypatch):
    from zhanggui.auth.middleware import COOKIE

    module, storage = session_module(monkeypatch)

    def handle(request):
        if request.url.path == "/api/v1/auth/login":
            return httpx.Response(200, json={}, headers={"set-cookie": COOKIE + "=synthetic; Path=/"})
        assert request.url.path == "/api/v1/auth/me"
        return httpx.Response(200, json={"user": {"id": "account", "username": "admin"}})

    async with httpx.AsyncClient(base_url="http://test", transport=httpx.MockTransport(handle)) as client:
        result = await module.establish_acceptance_session(client, {"username": "admin", "password": "synthetic-password"})
    assert result["authenticated"]
    assert storage["record"] == {"username": "admin", "account_id": "account", "token": "synthetic"}
    assert "synthetic-password" not in str(result) + str(storage)


@pytest.mark.asyncio
async def test_missing_session_and_credentials_never_attempts_login(monkeypatch):
    module, storage = session_module(monkeypatch)

    def unexpected(request):
        raise AssertionError("must not send unauthenticated business requests")

    async with httpx.AsyncClient(base_url="http://test", transport=httpx.MockTransport(unexpected)) as client:
        result = await module.establish_acceptance_session(client, {})
    assert not result["authenticated"]
    assert result["reason"] == "initial_login_or_expired_session_credentials_required"
    assert storage["record"] is None


@pytest.mark.asyncio
async def test_saved_identity_mismatch_does_not_replace_session(monkeypatch):
    saved = {"username": "admin", "account_id": "account", "token": "synthetic"}
    module, storage = session_module(monkeypatch, saved)

    async with httpx.AsyncClient(base_url="http://test", transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"user": {"id": "other", "username": "admin"}}))) as client:
        result = await module.establish_acceptance_session(client, {})
    assert not result["authenticated"]
    assert result["reason"] == "saved_session_identity_mismatch"
    assert storage["record"] == saved
