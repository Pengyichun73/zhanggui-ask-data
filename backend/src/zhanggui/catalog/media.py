import hashlib
import io
import re
from functools import lru_cache
from urllib.parse import urlsplit

from zhanggui.core.errors import PlatformError

MAX_IMAGE_BYTES = 2 * 1024 * 1024


def transcode(data: bytes, content_type: str) -> tuple[bytes, int, int]:
    try:
        from PIL import Image, ImageOps, UnidentifiedImageError
    except ImportError:
        raise PlatformError("CATALOG_IMAGE_DEPENDENCY", "图片处理依赖尚未安装，请维护者重建包含Pillow的后端镜像。", 503) from None
    formats = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
    if not data or len(data) > MAX_IMAGE_BYTES or content_type not in formats:
        raise PlatformError("CATALOG_IMAGE_INVALID", "仅接受不超过2MiB的PNG、JPEG或WebP。", 422)
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format != formats[content_type] or image.width * image.height > 12_000_000 or image.width > 12000 or image.height > 12000 or getattr(image, "n_frames", 1) != 1:
                raise PlatformError("CATALOG_IMAGE_INVALID", "图片类型、像素或帧数不符合限制；不接受动画。", 422)
            image.verify()
        with Image.open(io.BytesIO(data)) as source:
            source.load()
            image = ImageOps.exif_transpose(source).convert("RGBA" if "A" in source.getbands() or "transparency" in source.info else "RGB")
            image.thumbnail((2048, 2048))
            target = io.BytesIO()
            image.save(target, format="WEBP", quality=85, method=4)
            value = target.getvalue()
            if len(value) > MAX_IMAGE_BYTES:
                raise PlatformError("CATALOG_IMAGE_TOO_LARGE", "重新编码后仍超过2MiB，请缩小图片。", 413)
            return value, image.width, image.height
    except PlatformError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise PlatformError("CATALOG_IMAGE_INVALID", "图片解码失败或像素过大，未保存原始上传文件。", 422) from None


def object_key(key: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{32}\.webp", key):
        raise PlatformError("RESOURCE_NOT_FOUND", "图片标识无效。", 404)
    return "images/" + key


def minio_client(settings):
    endpoint = settings.catalog_minio_endpoint
    try:
        parsed = urlsplit("//" + endpoint)
        parsed.port
    except ValueError:
        raise PlatformError("CATALOG_MEDIA_CONFIG_INVALID", "商品图片存储地址或端口无效。", 503) from None
    if (not endpoint or not parsed.hostname or parsed.username or parsed.password
            or parsed.path or parsed.query or parsed.fragment):
        raise PlatformError("CATALOG_MEDIA_CONFIG_INVALID", "商品图片存储地址尚未正确配置。", 503)
    if not settings.catalog_minio_access_key or not settings.catalog_minio_secret_key:
        raise PlatformError("CATALOG_MEDIA_CONFIG_INVALID", "商品图片存储专用凭据尚未配置。", 503)
    return _client(endpoint, settings.catalog_minio_access_key.get_secret_value(),
        settings.catalog_minio_secret_key.get_secret_value(), settings.catalog_minio_secure, settings.catalog_minio_region)


@lru_cache(maxsize=4)
def _client(endpoint, access_key, secret_key, secure, region):
    try:
        from minio import Minio
        import urllib3
    except ImportError:
        raise PlatformError("CATALOG_IMAGE_DEPENDENCY", "图片存储依赖尚未安装，请重建包含MinIO SDK的后端镜像。", 503) from None

    return Minio(endpoint, access_key=access_key, secret_key=secret_key, secure=secure, region=region,
        http_client=urllib3.PoolManager(maxsize=8, timeout=urllib3.Timeout(connect=3, read=15), retries=False))


def write_media(settings, key: str, data: bytes) -> None:
    client = minio_client(settings)
    from minio.error import MinioException
    from urllib3.exceptions import HTTPError

    try:
        client.put_object(settings.catalog_minio_bucket, object_key(key), io.BytesIO(data),
            len(data), content_type="image/webp", metadata={"sha256": hashlib.sha256(data).hexdigest()})
    except (MinioException, HTTPError, OSError):
        raise PlatformError("CATALOG_MEDIA_UNAVAILABLE", "服务器图片存储不可写，请使用原请求核对状态。", 503) from None


def remove_media(settings, key: str) -> None:
    client = minio_client(settings)
    from minio.error import MinioException
    from urllib3.exceptions import HTTPError

    try:
        client.remove_object(settings.catalog_minio_bucket, object_key(key))
    except (MinioException, HTTPError, OSError):
        raise PlatformError("CATALOG_MEDIA_UNAVAILABLE", "服务器图片清理尚未完成。", 503) from None


def read_media(settings, record) -> bytes:
    client = minio_client(settings)
    from minio.error import MinioException, S3Error
    from urllib3.exceptions import HTTPError

    response = None
    try:
        response = client.get_object(settings.catalog_minio_bucket, object_key(record.object_key))
        value = response.read(MAX_IMAGE_BYTES + 1)
        if len(value) != record.size_bytes or hashlib.sha256(value).hexdigest() != record.sha256:
            raise PlatformError("CATALOG_IMAGE_CHANGED", "图片与登记内容不一致。", 409)
        return value
    except S3Error as error:
        if error.code in {"NoSuchKey", "NoSuchObject"}:
            raise PlatformError("RESOURCE_NOT_FOUND", "图片不存在或已移除。", 404) from None
        raise PlatformError("CATALOG_MEDIA_UNAVAILABLE", "服务器图片存储暂不可读取。", 503) from None
    except (MinioException, HTTPError, OSError):
        raise PlatformError("CATALOG_MEDIA_UNAVAILABLE", "服务器图片存储连接不可用。", 503) from None
    finally:
        if response is not None:
            response.close()
            response.release_conn()


def public_image(image, default_id: str) -> dict:
    return {"id": image.id, "url": f"/api/v1/catalog/images/{image.id}", "alt": image.alt, "sortOrder": image.sort_order,
            "isDefault": image.id == default_id, "width": image.width, "height": image.height,
            "sourceUrl": image.source_url, "sourceNote": image.source_note, "license": image.license}
