import hashlib
import json
import re
from html import escape

from zhanggui.core.errors import PlatformError

NAMESPACE = re.compile(r'^ext__([a-z][a-z0-9_]{1,46}?)__([A-Za-z][A-Za-z0-9_.-]{0,127})$')
MAX_RESULT_BYTES = 32 * 1024


def namespaced(slug, name):
    value = f'ext__{slug}__{name}'
    if '__' in slug or not NAMESPACE.fullmatch(value):
        raise PlatformError('MCP_EXTERNAL_TOOL_INVALID', '外部工具名称不符合命名空间规则。', 422)
    return value


def parse_namespace(value):
    match = NAMESPACE.fullmatch(value or '')
    if not match:
        raise PlatformError('MCP_EXTERNAL_TOOL_INVALID', '外部工具名称无效。', 422)
    return match[1], match[2]


def digest(arguments):
    raw = json.dumps(arguments or {}, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str).encode()
    return hashlib.sha256(raw).hexdigest()


def bounded_json(value):
    encoded = json.dumps(value, ensure_ascii=False, default=str).encode()
    if len(encoded) <= MAX_RESULT_BYTES:
        return encoded.decode()
    return encoded[:MAX_RESULT_BYTES].decode(errors='ignore') + '…[truncated]'


def wrap_output(slug, value):
    prefix = f'<external_tool_output source="ext__{slug}">\n'
    suffix = '\n</external_tool_output>'
    text = escape(bounded_json(value), quote=False)
    budget = MAX_RESULT_BYTES - len((prefix + suffix).encode())
    return prefix + text.encode()[:budget].decode(errors='ignore') + suffix


def readonly_tool(tool, server_readonly):
    annotation = bool(tool.get('read_only_hint') is True or tool.get('readOnlyHint') is True)
    return annotation and tool.get('admin_readonly') is True and tool.get('destructive_hint', True) is False
