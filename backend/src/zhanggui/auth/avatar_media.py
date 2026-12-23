import io
import re
from functools import lru_cache

from zhanggui.catalog.media import minio_client, transcode
from zhanggui.core.errors import PlatformError

PRESETS = frozenset(f"preset_{index}" for index in range(6))
KEY_PATTERN = re.compile(r"avatars/[0-9a-f]{32}/[0-9a-f]{32}\.webp")


def validate_preset(value: str) -> str:
    if value not in PRESETS:
        raise PlatformError("AVATAR_PRESET_INVALID", "头像预设不存在。", 422)
    return value


def write_avatar(settings, key: str, data: bytes) -> None:
    if not KEY_PATTERN.fullmatch(key):
        raise PlatformError("AVATAR_KEY_INVALID", "头像对象标识无效。", 422)
    client = minio_client(settings)
    client.put_object(settings.catalog_minio_bucket, key, io.BytesIO(data), len(data), content_type="image/webp")


def remove_avatar(settings, key: str | None) -> None:
    if not key:
        return
    if not KEY_PATTERN.fullmatch(key):
        raise PlatformError("AVATAR_KEY_INVALID", "头像对象标识无效。", 422)
    minio_client(settings).remove_object(settings.catalog_minio_bucket, key)


def read_avatar(settings, key: str) -> bytes:
    if not KEY_PATTERN.fullmatch(key):
        raise PlatformError("RESOURCE_NOT_FOUND", "头像不存在。", 404)
    response = None
    try:
        response = minio_client(settings).get_object(settings.catalog_minio_bucket, key)
        data = response.read(2 * 1024 * 1024 + 1)
        if len(data) > 2 * 1024 * 1024:
            raise PlatformError("AVATAR_INVALID", "头像文件超过大小限制。", 422)
        return data
    except PlatformError:
        raise
    except Exception:
        raise PlatformError("AVATAR_UNAVAILABLE", "头像存储暂不可读取。", 503) from None
    finally:
        if response is not None:
            response.close()
            response.release_conn()

