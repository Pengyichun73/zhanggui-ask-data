import argparse
import asyncio
from getpass import getpass
import re
import sys

from sqlalchemy.exc import SQLAlchemyError

from zhanggui.auth.security import normalize_username
from zhanggui.auth.service import AuthService
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine, create_session_factory
from zhanggui.core.errors import PlatformError


async def bootstrap(arguments):
    if not sys.stdin.isatty():
        raise SystemExit("初始化只允许交互执行，不接受管道口令。")
    username = normalize_username(input("超管账号（英文/数字，3至64位）："))
    display_name = input("显示名称：").strip()
    if not 1 <= len(display_name) <= 80 or any(ord(character) < 32 for character in display_name):
        raise SystemExit("显示名称无效。")
    if arguments.legacy_owner:
        if not re.fullmatch(r"access:[a-f0-9]{48}", arguments.legacy_owner):
            raise SystemExit("只接受已核实的 Access owner；不能自动绑定 local-user。")
        if input("已核实此旧身份属于本人，输入 BIND 确认保留其数据与密钥归属：") != "BIND":
            raise SystemExit("已取消。")
    password = getpass("设置超管密码（12至128字符，不回显）：")
    if password != getpass("再次输入密码："):
        raise SystemExit("两次密码不一致。")
    engine = create_database_engine(load_settings())
    if engine is None:
        raise SystemExit("平台数据库尚未配置。")
    try:
        await AuthService(create_session_factory(engine)).create(username=username, display_name=display_name,
            password=password, roles=["super_admin"], bootstrap=True, owner_id=arguments.legacy_owner)
        print("首个超管已创建；未显示口令。请在切换账号模式后登录。")
    finally:
        await engine.dispose()


def main():
    parser = argparse.ArgumentParser(description="交互初始化唯一首个应用超管，不在服务启动时自动执行")
    parser.add_argument("--legacy-owner", help="可选：经本人核实的旧 Access owner，不按邮箱猜测")
    try:
        asyncio.run(bootstrap(parser.parse_args()))
    except PlatformError as error:
        raise SystemExit(error.message) from None
    except SQLAlchemyError:
        raise SystemExit("账号初始化未确认，请核对迁移及账号记录，勿盲目重试。") from None


if __name__ == "__main__":
    main()
