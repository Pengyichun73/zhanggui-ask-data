from types import SimpleNamespace
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from zhanggui.auth.middleware import ApplicationAuthMiddleware
from zhanggui.core.errors import PlatformError


def test_only_exact_requirement_post_allows_anonymous(monkeypatch):
    settings = SimpleNamespace(
        app_auth_enabled=True,
        app_auth_session_ttl_seconds=86400,
        app_auth_session_max_lifetime_seconds=604800,
        app_auth_session_cache_ttl_seconds=300,
        app_auth_origins='http://testserver',
        app_auth_require_gateway=False,
    )
    app = FastAPI()
    app.add_middleware(ApplicationAuthMiddleware)
    app.state.settings = settings
    app.state.session_factory = object()

    async def reject_authentication(self, cookie):
        raise PlatformError('APP_LOGIN_REQUIRED', 'login required', 401)

    monkeypatch.setattr('zhanggui.auth.middleware.AuthService.authenticate', reject_authentication)

    @app.post('/api/v1/catalog/requirements/draft')
    async def draft(request: Request):
        return {'anonymous': True}

    @app.get('/api/v1/catalog/requirements/draft')
    async def draft_get():
        return {'anonymous': False}

    @app.get('/api/v1/catalog/categories')
    async def categories():
        return {'anonymous': False}

    @app.post('/api/v1/catalog/requirements/draft/extra')
    async def extra():
        return {'anonymous': False}

    client = TestClient(app)
    headers = {'Origin': 'http://testserver'}
    assert client.post('/api/v1/catalog/requirements/draft', headers=headers).status_code == 200
    assert client.get('/api/v1/catalog/requirements/draft').status_code == 401
    assert client.get('/api/v1/catalog/categories').status_code == 401
    assert client.post('/api/v1/catalog/requirements/draft/extra', headers=headers).status_code == 401
