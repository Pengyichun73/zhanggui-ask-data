import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import httpx
import pytest


def accounts_module():
    source = Path(__file__).resolve().parents[2] / "scripts/backend-acceptance-accounts.py"
    specification = importlib.util.spec_from_file_location("acceptance_accounts", source)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


class AccountApiDouble:
    def __init__(self, *, manager=True, fail_avatar=False, lose_creation_response=False, fail_restore=False):
        self.manager = manager
        self.fail_avatar = fail_avatar
        self.lose_creation_response = lose_creation_response
        self.fail_restore = fail_restore
        self.account = None
        self.password = None
        self.sessions = set()
        self.requests = []
        self.counter = 0
        self.avatar = None
        self.avatar_bytes = b"mock-WEBP"

    def response(self, status=200, payload=None, **kwargs):
        return httpx.Response(status, json=payload if payload is not None else {}, **kwargs)

    def handle(self, request):
        path = request.url.path
        method = request.method
        self.requests.append((method, path))
        admin = request.headers.get("cookie") == "zg_app_session=admin-test-session"
        token = request.headers.get("cookie", "").removeprefix("zg_app_session=")
        authenticated = self.account is not None and self.account["active"] and token in self.sessions
        data = json.loads(request.content) if request.headers.get("content-type", "").startswith("application/json") else {}
        if path == "/api/v1/auth/logout":
            self.sessions.discard(token)
            return self.response(payload={"logged_out": True})
        if path == "/api/v1/auth/login":
            if not self.account or not self.account["active"] or data["password"] != self.password:
                return self.response(401)
            self.counter += 1
            session = "demo-test-session-" + str(self.counter)
            self.sessions.add(session)
            return self.response(payload={"user": dict(self.account)}, headers={"set-cookie": "zg_app_session=" + session + "; Path=/; Secure; HttpOnly"})
        if path == "/api/v1/auth/me":
            if admin:
                return self.response(payload={"user": {"id": "original-admin", "permissions": ["accounts.manage"] if self.manager else [],
                                                        "must_change_password": False}})
            return self.response(payload={"user": dict(self.account)}) if authenticated else self.response(401)
        if path.startswith("/api/v1/admin/accounts"):
            if not admin:
                return self.response(403)
            if method == "GET":
                return self.response(payload={"items": [dict(self.account)] if self.account else [], "more": False})
            if method == "POST":
                if data["roles"] == ["not_a_role"]:
                    return self.response(422)
                if self.account:
                    return self.response(409)
                self.account = {"id": "a" * 32, "username": data["username"], "display_name": data["display_name"],
                                "active": True, "roles": data["roles"], "permissions": [], "must_change_password": True,
                                "avatar_preset": "preset_0", "avatar_url": None, "version": 1}
                self.password = data["password"]
                if self.lose_creation_response:
                    raise httpx.ReadTimeout("response lost", request=request)
                return self.response(payload=dict(self.account))
            if "expected_version" in data and data["expected_version"] != self.account["version"]:
                return self.response(409)
            if "roles" in data:
                self.account["roles"] = data["roles"]
                self.account["permissions"] = ["audit.read"]
                self.account["version"] += 1
            if "active" in data:
                self.account["active"] = data["active"]
            if "password" in data:
                self.password = data["password"]
                self.account["must_change_password"] = True
            self.sessions.clear()
            return self.response(payload=dict(self.account))
        if path.startswith("/api/v1/auth/avatars/"):
            if admin or not authenticated or not self.avatar:
                return self.response(404)
            return httpx.Response(200, content=self.avatar_bytes,
                                  headers={"content-type": "image/webp", "x-content-type-options": "nosniff", "cache-control": "private, max-age=3600"})
        if not authenticated:
            return self.response(401)
        if path == "/api/v1/auth/password":
            self.password = data["new_password"]
            self.account["must_change_password"] = False
            self.sessions.clear()
            return self.response(payload={"login_required": True})
        if self.account["must_change_password"]:
            return self.response(403)
        if path == "/api/v1/auth/profile":
            if not data or data.get("avatar_preset") == "not_a_preset":
                return self.response(422)
            self.account.update(data)
            return self.response(payload={"user": dict(self.account)})
        if path == "/api/v1/auth/avatar":
            if method == "DELETE":
                if self.fail_restore:
                    return self.response(503)
                self.avatar = None
                self.account["avatar_url"] = None
                return self.response(payload={"removed": True})
            if b'filename="invalid.png"' in request.content:
                return self.response(422)
            if len(request.content) > 2 * 1024 * 1024:
                return self.response(413)
            if self.fail_avatar:
                return self.response(503)
            self.avatar = True
            self.account["avatar_url"] = "/api/v1/auth/avatars/" + self.account["id"] + "?v=1"
            return self.response(payload={"user": dict(self.account)})
        raise AssertionError((method, path))


async def run_accounts(api, monkeypatch):
    class ImageDouble:
        format = "WEBP"
        size = (48, 48)

        @classmethod
        def new(cls, mode, size, color):
            assert mode == "RGB" and size == (48, 48)
            return cls()

        @classmethod
        def open(cls, source):
            assert source.read() == b"mock-WEBP"
            return cls()

        def save(self, output, *, format):
            output.write(("mock-" + format).encode())

        def __enter__(self):
            return self

        def __exit__(self, *arguments):
            return False

    monkeypatch.setitem(sys.modules, "PIL", SimpleNamespace(Image=ImageDouble))
    module = accounts_module()
    secrets = ["test-initial-password", "test-changed-password", "test-reset-password"]
    generated = iter(secrets)
    monkeypatch.setattr(module.secrets, "token_urlsafe", lambda size: next(generated))
    transport = httpx.MockTransport(api.handle)

    def factory(**kwargs):
        return httpx.AsyncClient(transport=transport, **kwargs)

    async with factory(base_url="http://api", headers={"cookie": "=".join(["zg_app_session", "admin-test-session"]), "origin": "http://localhost"}) as admin:
        report = await module.accept_accounts(admin, client_factory=factory)
    serialized = json.dumps(report)
    assert all(secret not in serialized for secret in secrets)
    assert "admin-test-session" not in serialized
    assert "demo-test-session" not in serialized
    assert all(not path.endswith("original-admin") for method, path in api.requests if method == "PATCH")
    return report


@pytest.mark.asyncio
async def test_account_lifecycle_checks_contract_and_keeps_only_inactive_demo(monkeypatch):
    api = AccountApiDouble()
    report = await run_accounts(api, monkeypatch)
    assert report["status"] == "passed"
    assert len(report["checks"]) >= 60
    assert all(check["status"] == "passed" for check in report["checks"])
    assert not api.account["active"]
    assert not api.sessions
    assert not api.avatar
    assert report["mutations"][0]["active_after_cleanup"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["fail_avatar", "lose_creation_response", "fail_restore"])
async def test_account_lifecycle_failure_still_disables_new_account(monkeypatch, failure):
    api = AccountApiDouble(**{failure: True})
    report = await run_accounts(api, monkeypatch)
    assert report["status"] == "failed"
    assert api.account["active"] is False
    assert report["mutations"][0]["active_after_cleanup"] is False


@pytest.mark.asyncio
async def test_account_lifecycle_without_super_permission_never_creates_account(monkeypatch):
    api = AccountApiDouble(manager=False)
    report = await run_accounts(api, monkeypatch)
    assert report["status"] == "blocked"
    assert api.account is None
    assert report["mutations"] == []


def test_account_lifecycle_runner_rejects_masked_password_before_any_operation(monkeypatch):
    source = Path(__file__).resolve().parents[2] / "scripts/backend-acceptance-runtime.py"
    specification = importlib.util.spec_from_file_location("acceptance_runtime", source)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    monkeypatch.setattr(sys, "argv", [str(source), "--account-lifecycle"])
    monkeypatch.setenv("BACKEND_ACCEPTANCE_USERNAME", "admin")
    monkeypatch.setenv("BACKEND_ACCEPTANCE_PASSWORD", "{{" + "masked" + "}}")

    def unexpected_operation(*arguments, **kwargs):
        raise AssertionError("credentials must be checked first")

    monkeypatch.setattr(module, "run_command", unexpected_operation)
    with pytest.raises(SystemExit):
        module.main()
