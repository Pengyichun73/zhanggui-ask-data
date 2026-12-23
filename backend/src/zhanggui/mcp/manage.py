import argparse
import asyncio
import json
import sys

from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine, create_session_factory
from zhanggui.core.errors import PlatformError
from zhanggui.mcp.authentication import OWNER_PATTERN
from zhanggui.mcp.credentials import CredentialService


async def execute(arguments):
    if not OWNER_PATTERN.fullmatch(arguments.owner):
        raise PlatformError("MCP_OWNER_INVALID", "请使用经核实的完整业务owner。", 422)
    if arguments.command == "issue" and (not sys.stdin.isatty() or not sys.stdout.isatty()):
        raise PlatformError("MCP_INTERACTIVE_REQUIRED", "密钥发放仅支持交互终端，禁止重定向或流水线。", 422)
    engine = create_database_engine(load_settings())
    try:
        service = CredentialService(create_session_factory(engine))
        if arguments.command == "list":
            result = await service.list_keys(arguments.owner, limit=arguments.limit, before=arguments.before)
        elif arguments.command == "revoke":
            await service.revoke(arguments.owner, arguments.id)
            result = {"id": arguments.id, "revoked": True}
        else:
            print("该凭据将允许第三方客户端使用所选商品、本人任务或 AI 服务范围。", file=sys.stderr)
            print("完整密钥仅显示一次，请勿录屏、共享终端或开启会话转录。", file=sys.stderr)
            if input("输入 ISSUE 确认发放：").strip() != "ISSUE":
                return
            issued = await service.issue(arguments.owner, arguments.label, arguments.scope, valid_days=arguments.days)
            result = {"id": issued.id, "key": issued.key, "shown_once": True}
        print(json.dumps(result, ensure_ascii=False, indent=2))
    finally:
        if engine is not None:
            await engine.dispose()


def main():
    parser = argparse.ArgumentParser(description="可信本机MCP个人凭据管理；不执行数据库迁移。")
    parser.add_argument("--owner", required=True, help="从可信网页身份映射核实的owner，不接受邮箱代替")
    commands = parser.add_subparsers(dest="command", required=True)
    issue = commands.add_parser("issue")
    issue.add_argument("--label", required=True)
    issue.add_argument("--scope", action="append", required=True, choices=[
        "catalog.read", "platform.self.read", "ai.submit", "ai.result.read",
        "ai.knowledge.read", "ai.analytics.read", "ai.service.read",
    ])
    issue.add_argument("--days", type=int, default=30)
    listing = commands.add_parser("list")
    listing.add_argument("--limit", type=int, default=20)
    listing.add_argument("--before")
    revoke = commands.add_parser("revoke")
    revoke.add_argument("--id", required=True)
    try:
        asyncio.run(execute(parser.parse_args()))
    except PlatformError as error:
        print(f"{error.code}: {error.message}", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
