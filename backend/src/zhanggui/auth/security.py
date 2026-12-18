import hashlib
import hmac
import re
import secrets

from zhanggui.core.errors import PlatformError


def normalize_username(value: str) -> str:
    username = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,63}", username):
        raise PlatformError("ACCOUNT_USERNAME_INVALID", "账号需为3至64位字母、数字、点、下划线或连字符。", 422)
    return username


def hash_password(password: str) -> str:
    if not 12 <= len(password) <= 128 or len(password.encode("utf-8")) > 512:
        raise PlatformError("ACCOUNT_PASSWORD_INVALID", "密码需为12至128个字符。", 422)
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, cost, block, parallel, salt, digest = encoded.split("$")
        if (algorithm, cost, block, parallel) != ("scrypt", "16384", "8", "1") or len(password.encode()) > 512:
            return False
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1, dklen=32)
        return hmac.compare_digest(actual.hex(), digest)
    except (ValueError, TypeError):
        return False


def session_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
