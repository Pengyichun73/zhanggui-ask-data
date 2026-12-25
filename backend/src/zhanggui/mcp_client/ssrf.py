import ipaddress
import socket
from urllib.parse import urlsplit

from zhanggui.core.errors import PlatformError


BLOCKED = [ipaddress.ip_network(value) for value in ('0.0.0.0/8', '10.0.0.0/8', '100.64.0.0/10', '127.0.0.0/8', '169.254.0.0/16', '172.16.0.0/12', '192.0.0.0/24', '192.168.0.0/16', '198.18.0.0/15', '224.0.0.0/4', '240.0.0.0/4', '::/128', '::1/128', 'fc00::/7', 'fe80::/10', 'ff00::/8')]


def allowed_networks(settings):
    values = [item.strip() for item in settings.mcp_external_allow_cidrs.split(',') if item.strip()]
    try:
        return [ipaddress.ip_network(value, strict=False) for value in values]
    except ValueError:
        raise PlatformError('MCP_EXTERNAL_CONFIG_INVALID', '外部 MCP 私网白名单配置无效。', 503) from None


def validate_endpoint(settings, url):
    try:
        if any(ord(char) < 33 for char in url) or '\\' in url:
            raise ValueError()
        parsed = urlsplit(url)
        parsed.port
    except ValueError:
        raise PlatformError('MCP_EXTERNAL_ENDPOINT_DENIED', '外部 MCP 地址格式无效。', 422) from None
    local = settings.environment == 'local'
    if parsed.scheme not in {'https', 'http'} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise PlatformError('MCP_EXTERNAL_ENDPOINT_DENIED', '外部 MCP 地址必须是无凭据、无查询参数的 URL。', 422)
    if parsed.scheme != 'https' and not local:
        raise PlatformError('MCP_EXTERNAL_ENDPOINT_DENIED', '非本地环境仅允许 HTTPS 外部 MCP。', 422)
    if parsed.scheme == 'http' and parsed.hostname not in {'localhost', '127.0.0.1', '::1'}:
        raise PlatformError('MCP_EXTERNAL_ENDPOINT_DENIED', 'HTTP 仅允许本地调试地址。', 422)
    port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    if port in {22, 23, 25, 3306, 3389, 5432, 6379, 9200, 9300, 19530, 27017}:
        raise PlatformError('MCP_EXTERNAL_ENDPOINT_DENIED', '外部 MCP 不允许直接连接基础设施管理端口。', 422)
    return parsed, port


def assert_resolved_target(settings, url):
    parsed, port = validate_endpoint(settings, url)
    allow = allowed_networks(settings)
    try:
        records = socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise PlatformError('MCP_EXTERNAL_ENDPOINT_DENIED', '外部 MCP 地址无法解析。', 422) from None
    addresses = {ipaddress.ip_address(item[4][0].split('%', 1)[0]) for item in records}
    if not addresses:
        raise PlatformError('MCP_EXTERNAL_ENDPOINT_DENIED', '外部 MCP 地址没有可用目标。', 422)
    for address in addresses:
        if address.version == 6 and address.ipv4_mapped:
            raise PlatformError('MCP_EXTERNAL_ENDPOINT_DENIED', '不允许映射地址。', 422)
        local_debug = settings.environment == 'local' and parsed.hostname in {'localhost', '127.0.0.1', '::1'} and address.is_loopback
        if not local_debug and (address.is_loopback or address.is_link_local or address.is_multicast or address.is_reserved or address.is_unspecified):
            raise PlatformError('MCP_EXTERNAL_ENDPOINT_DENIED', '外部 MCP 目标属于禁止连接的地址。', 422)
        blocked = address.is_private or address.is_loopback or address.is_link_local or address.is_multicast or address.is_reserved or address.is_unspecified or any(address in network for network in BLOCKED)
        if blocked and not local_debug and not any(address in network for network in allow):
            raise PlatformError('MCP_EXTERNAL_ENDPOINT_DENIED', '外部 MCP 目标地址不在允许范围内。', 422)
    return sorted(str(address) for address in addresses)
