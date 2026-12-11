import base64
import binascii
import hashlib
import json
import re
import uuid
from datetime import datetime

from sqlalchemy import and_, or_, select

from zhanggui.admin.models import AdminAuditLog
from zhanggui.core.errors import PlatformError


def append_audit(session, *, actor, action, target_type, target_id, command_ref, request_hash, summary):
    session.add(AdminAuditLog(id=uuid.uuid4().hex, actor_owner_id=actor, action=action,
        target_type=target_type, target_id=target_id, command_ref=command_ref,
        request_hash=request_hash, summary_json=summary))


def decode_cursor(cursor):
    try:
        if len(cursor) > 256 or not re.fullmatch(r"[A-Za-z0-9_-]+", cursor):
            raise ValueError()
        value = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        if not isinstance(value, list) or len(value) != 2 or not isinstance(value[0], str) or not isinstance(value[1], str) or not re.fullmatch(r"[a-f0-9]{32}", value[1]):
            raise ValueError()
        timestamp = datetime.fromisoformat(value[0])
        if timestamp.tzinfo is not None:
            raise ValueError()
        return timestamp, value[1]
    except (ValueError, TypeError, binascii.Error, UnicodeDecodeError):
        raise PlatformError("ADMIN_CURSOR_INVALID", "审计分页位置无效，请返回最新记录。", 422) from None


async def audit_page(session, owner, cursor, limit):
    statement = select(AdminAuditLog)
    if cursor:
        timestamp, identifier = decode_cursor(cursor)
        statement = statement.where(or_(AdminAuditLog.created_at < timestamp,
            and_(AdminAuditLog.created_at == timestamp, AdminAuditLog.id < identifier)))
    records = list(await session.scalars(statement.order_by(AdminAuditLog.created_at.desc(), AdminAuditLog.id.desc()).limit(limit + 1)))
    visible = records[:limit]
    next_cursor = None
    if len(records) > limit:
        last = visible[-1]
        next_cursor = base64.urlsafe_b64encode(json.dumps([last.created_at.isoformat(), last.id]).encode()).decode().rstrip("=")
    return {"items": [{"id": record.id, "action": record.action, "target_type": record.target_type,
        "target_id": record.target_id, "actor_label": "本人" if record.actor_owner_id == owner else "管理员 · " + hashlib.sha256(record.actor_owner_id.encode()).hexdigest()[:8],
        "created_at": record.created_at.isoformat() + "Z"} for record in visible], "next_cursor": next_cursor}
