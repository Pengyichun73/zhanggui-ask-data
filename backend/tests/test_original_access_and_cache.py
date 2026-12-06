import hashlib

import httpx
import pytest
from pypdf import PdfWriter
from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Route

from zhanggui.api.middleware import RequestLoggingMiddleware
from zhanggui.core.config import Settings
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.originals import authorize_original, byte_range, open_original


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/api/v1/sessions", "/healthz", "/api/v1/knowledge/documents/" + "a" * 64 + "/original"])
@pytest.mark.parametrize("status", [200, 403, 500])
async def test_business_cache_policy_cannot_be_replaced_by_upstream(path, status):
    async def endpoint(request):
        return Response(status_code=status, headers={"Cache-Control": "public, max-age=3600"})

    app = Starlette(routes=[Route(path, endpoint)])
    app.add_middleware(RequestLoggingMiddleware)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test") as client:
        response = await client.get(path)
    assert response.status_code == status
    assert response.headers["cache-control"].startswith("private, no-store")
    if path.endswith("/original"):
        assert "no-transform" in response.headers["cache-control"]
        assert response.headers["x-frame-options"] == "DENY"


@pytest.mark.asyncio
async def test_authenticated_original_option_does_not_skip_reference_checks():
    settings = Settings(knowledge_original_enabled=True, knowledge_original_allow_authenticated=False,
                        knowledge_original_allowed_owners="")
    with pytest.raises(PlatformError) as denied:
        await authorize_original(settings, None, None, "viewer", "document", "revision", "run")
    assert denied.value.code == "ORIGINAL_FORBIDDEN"
    settings.knowledge_original_allow_authenticated = True
    with pytest.raises(PlatformError) as missing:
        await authorize_original(settings, None, None, "viewer", "document", "revision", "run")
    assert missing.value.code == "DEPENDENCY_UNAVAILABLE"


def test_original_hash_range_and_tamper_boundary(tmp_path):
    draft = tmp_path / "draft.pdf"
    with PdfWriter() as writer:
        writer.add_blank_page(width=595, height=842)
        writer.write(draft)
    content = draft.read_bytes()
    identifier = hashlib.sha256(content).hexdigest()
    directory = tmp_path / identifier
    directory.mkdir()
    original = directory / "original.pdf"
    original.write_bytes(content)
    stream, signature = open_original(str(tmp_path), identifier, 1024 * 1024)
    try:
        assert stream.read(5) == b"%PDF-"
        assert byte_range("bytes=0-4", signature[2]) == (0, 4)
        assert byte_range("bytes=-5", signature[2]) == (len(content) - 5, len(content) - 1)
    finally:
        stream.close()
    original.write_bytes(content + b"changed")
    with pytest.raises(PlatformError) as changed:
        open_original(str(tmp_path), identifier, 1024 * 1024)
    assert changed.value.code == "ORIGINAL_CHANGED"
