from __future__ import annotations

from typing import Any, Literal

from sqlalchemy import select, update

from zhanggui.api.routes.knowledge_uploads import can_manage_knowledge
from zhanggui.catalog.models import DocumentLink

DocumentVisibility = Literal["public", "private"]


async def resolve_document_visibility(session: Any, document_id: str) -> tuple[DocumentVisibility, str]:
    """Determine explicit Public vs Private visibility for a knowledge document.

    - public: at least one confirmed link has access_scope == 'public_catalog'
    - private: restricted / owner_scoped / unlinked (never exposed to unauthorized users)
    """
    rows = list(
        await session.scalars(
            select(DocumentLink.access_scope).where(
                DocumentLink.document_id == document_id,
                DocumentLink.confirmed.is_(True),
            )
        )
    )
    scopes = {str(s or "").strip() for s in rows}
    if "public_catalog" in scopes:
        return "public", "public_catalog"
    if "restricted" in scopes:
        return "private", "restricted"
    if "owner_scoped" in scopes:
        return "private", "owner_scoped"
    return "private", "unlinked_private"


async def set_document_visibility(
    session: Any,
    document_id: str,
    visibility: DocumentVisibility,
) -> tuple[DocumentVisibility, str, int]:
    """Update confirmed catalog_document_links access_scope for a document."""
    target_scope = "public_catalog" if visibility == "public" else "restricted"
    result = await session.execute(
        update(DocumentLink)
        .where(
            DocumentLink.document_id == document_id,
            DocumentLink.confirmed.is_(True),
        )
        .values(access_scope=target_scope)
    )
    return visibility, target_scope, int(result.rowcount or 0)


async def can_access_private_document(request: Any, owner_id: str, document_id: str) -> bool:
    """Admin or original uploader may read a private/restricted document."""
    if await can_manage_knowledge(request, owner_id):
        return True
    state = request.app.state
    if state.session_factory is None or not owner_id:
        return False
    try:
        from sqlalchemy import text

        async with state.session_factory() as session:
            row = (
                await session.execute(
                    text(
                        "SELECT 1 FROM knowledge_upload_jobs "
                        "WHERE owner_id = :owner AND sha256 = :doc LIMIT 1"
                    ),
                    {"owner": owner_id, "doc": document_id},
                )
            ).first()
            return row is not None
    except Exception:
        return False
