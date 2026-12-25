import base64
import hashlib
import json

from cryptography.fernet import Fernet, InvalidToken

from zhanggui.core.errors import PlatformError


def cipher(settings):
    raw = settings.mcp_external_kms_key.get_secret_value().encode() if settings.mcp_external_kms_key else b''
    if len(raw) < 32:
        raise PlatformError('MCP_EXTERNAL_KMS_UNAVAILABLE', '外部 MCP 凭据保护尚未配置。', 503)
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(raw).digest()))


def encrypt_secret(settings, value):
    if not value:
        return None
    return cipher(settings).encrypt(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()).decode()


def decrypt_secret(settings, value):
    if not value:
        return {}
    try:
        decoded = json.loads(cipher(settings).decrypt(value.encode()).decode())
    except (InvalidToken, ValueError, UnicodeError):
        raise PlatformError('MCP_EXTERNAL_SECRET_INVALID', '外部服务凭据无法读取，请重新保存。', 409) from None
    if not isinstance(decoded, dict):
        raise PlatformError('MCP_EXTERNAL_SECRET_INVALID', '外部服务凭据格式无效。', 409)
    return decoded


def mask_secret(value):
    text = str(value or '')
    return '未配置' if not text else ('*' * 8 if len(text) <= 4 else f"{text[:2]}…{text[-2:]}")
