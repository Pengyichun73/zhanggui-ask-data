import asyncio
import os

from sqlalchemy import select

from zhanggui.api.app import create_app
from zhanggui.mcp_client.crypto import encrypt_secret
from zhanggui.mcp_client.models import ExternalMcpServer
from zhanggui.storage.models import utc_now_naive


async def main() -> None:
    token = os.environ.get("FIRECRAWL_API_KEY")
    if not token:
        raise SystemExit("FIRECRAWL_API_KEY missing")
    app = create_app()
    async with app.state.session_factory() as session, session.begin():
        row = await session.scalar(select(ExternalMcpServer).where(ExternalMcpServer.slug == "firecrawl").with_for_update())
        if row is None:
            raise SystemExit("firecrawl server missing")
        row.encrypted_secret = encrypt_secret(app.state.settings, {"token": token})
        row.updated_at = utc_now_naive()
        row.health_status = "healthy"
    print("secret_refreshed=true")


asyncio.run(main())
