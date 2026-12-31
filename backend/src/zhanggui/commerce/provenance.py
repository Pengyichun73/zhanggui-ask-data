"""旧沙箱核实凭据仅用于缩小范围，不能创建授权或关联。"""

from sqlalchemy import exists, func, inspect, select
from sqlalchemy.orm import aliased

from zhanggui.commerce.models import CommerceArchive, CommerceLegacyReview, CommerceSandboxOrder


def reviewed(kind, subject, reference, revision=""):
    review = CommerceLegacyReview
    return exists().where(
        review.kind == kind, review.subject_id == subject, review.reference_id == reference,
        review.revision_id == revision, review.verified_at.is_not(None),
        func.length(func.trim(review.verified_by)) > 0, func.length(func.trim(review.evidence_ref)) > 0,
    )


async def has_legacy_index(session):
    # 0022 没有在统一迁移中登记。探查失败时由上层报告不可用，不能解释成空表。
    connection = await session.connection()
    return await connection.run_sync(lambda conn: inspect(conn).has_table(CommerceSandboxOrder.__tablename__))


async def archive_criteria(session):
    archive = CommerceArchive
    criteria = [
        archive.verified_at.is_not(None), func.length(func.trim(archive.verified_by)) > 0,
        func.length(func.trim(archive.owner_id)) > 0,
        func.json_type(archive.snapshot_json) == "OBJECT",
        # 同一客服库主键不能同时认定为旧沙箱和真实订单。新平台订单使用独立命名空间。
        ~exists().where(CommerceLegacyReview.kind == "real_order",
                        CommerceLegacyReview.reference_id.collate("utf8mb4_0900_ai_ci") == archive.order_id),
    ]
    if await has_legacy_index(session):
        criteria.append(~exists().where(
            CommerceSandboxOrder.order_id == archive.order_id.collate("utf8mb4_0900_ai_ci"),
            CommerceSandboxOrder.owner_id.collate("utf8mb4_bin") != archive.owner_id,
        ))
    return criteria


async def real_order_pairs(sessions, customers: list[str] | None, exact: str | None = None, *, keyword: str | None = None):
    """仅后台授权台账传 None。客户、单号同时匹配，不能将两组标识交叉组合。"""
    if customers == []:
        return ()
    review = CommerceLegacyReview
    other = aliased(review)
    statement = select(review.subject_id, review.reference_id).where(
        review.kind == "real_order", review.revision_id == "",
        review.verified_at.is_not(None), func.length(func.trim(review.verified_by)) > 0,
        func.length(func.trim(review.evidence_ref)) > 0,
        ~exists().where(other.kind == "real_order", other.reference_id == review.reference_id,
                        other.subject_id != review.subject_id),
        ~exists().where(CommerceArchive.order_id.collate("utf8mb4_0900_ai_ci") == review.reference_id),
    )
    if customers is not None:
        statement = statement.where(review.subject_id.in_(customers))
    if exact is not None:
        statement = statement.where(review.reference_id == exact)
    if keyword:
        statement = statement.where(review.reference_id.icontains(keyword, autoescape=True))
    async with sessions() as session:
        if await has_legacy_index(session):
            statement = statement.where(~exists().where(CommerceSandboxOrder.order_id == review.reference_id.collate("utf8mb4_0900_ai_ci")))
        rows = await session.execute(statement.order_by(review.subject_id, review.reference_id))
        return tuple((customer, order) for customer, order in rows)
