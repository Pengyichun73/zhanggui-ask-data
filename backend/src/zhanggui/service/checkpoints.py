"""基于平台 MySQL 的异步 LangGraph checkpoint；建表必须显式执行迁移。"""

from collections.abc import AsyncIterator, Sequence
from datetime import UTC
from hashlib import sha256
from typing import Any, Protocol

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    WRITES_IDX_MAP,
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    get_checkpoint_id,
    get_checkpoint_metadata,
    writes_sort_key,
)
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from sqlalchemy import delete, select
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from zhanggui.core.errors import PlatformError
from zhanggui.storage.models import (
    PlatformRun,
    ServiceCheckpoint,
    ServiceCheckpointWrite,
    utc_now_naive,
)


class CheckpointRunContext(Protocol):
    run_id: str
    worker_id: str
    attempt: int


class SqlCheckpointSaver(BaseCheckpointSaver[int]):
    """每次执行可新建实例，底层数据按 thread_id/checkpoint_ns 共享。

    session_factory 应来自平台数据库。run_context 可直接传 WorkerRunContext；
    其租约标识在构造时固定，无上下文实例仅可读取。写入和删除均在独立事务内
    锁定 platform_runs，失去租约时抛出 WORKER_LEASE_LOST。仅提供异步接口。
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        run_context: CheckpointRunContext | None = None,
    ) -> None:
        super().__init__(
            serde=JsonPlusSerializer(pickle_fallback=False, allowed_msgpack_modules=None)
        )
        self._sessions = session_factory
        self._run_id = run_context.run_id if run_context is not None else None
        self._worker_id = run_context.worker_id if run_context is not None else None
        self._attempt = run_context.attempt if run_context is not None else None

    async def _fence(self, session: AsyncSession) -> None:
        if self._run_id is None or self._worker_id is None or self._attempt is None:
            raise PlatformError("WORKER_LEASE_LOST", "Checkpoint 写入需要有效的任务执行租约。", 409)
        run = await session.scalar(
            select(PlatformRun).where(PlatformRun.id == self._run_id).with_for_update()
        )
        expires_at = run.lease_expires_at if run is not None else None
        if expires_at is not None and expires_at.tzinfo is not None:
            expires_at = expires_at.astimezone(UTC).replace(tzinfo=None)
        if (
            run is None
            or run.status != "running"
            or run.lease_owner != self._worker_id
            or run.attempt != self._attempt
            or expires_at is None
            or expires_at <= utc_now_naive()
        ):
            raise PlatformError("WORKER_LEASE_LOST", "任务执行租约已失效，无法修改 Checkpoint。", 409)

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        configurable = config["configurable"]
        namespace = configurable.get("checkpoint_ns", "")
        statement = select(ServiceCheckpoint).where(
            ServiceCheckpoint.thread_id == configurable["thread_id"],
            ServiceCheckpoint.namespace_hash == _namespace_hash(namespace),
        )
        if checkpoint_id := get_checkpoint_id(config):
            statement = statement.where(ServiceCheckpoint.checkpoint_id == checkpoint_id)
        statement = statement.order_by(ServiceCheckpoint.checkpoint_id.desc()).limit(1)
        async with self._sessions() as session:
            row = await session.scalar(statement)
            return await self._tuple(session, row) if row is not None else None

    async def _tuple(self, session: AsyncSession, row: ServiceCheckpoint) -> CheckpointTuple:
        writes = list((await session.scalars(
            select(ServiceCheckpointWrite).where(
                ServiceCheckpointWrite.thread_id == row.thread_id,
                ServiceCheckpointWrite.namespace_hash == row.namespace_hash,
                ServiceCheckpointWrite.checkpoint_id == row.checkpoint_id,
            )
        )).all())
        writes.sort(key=lambda write: writes_sort_key(write.task_path, write.task_id, write.write_index))
        return CheckpointTuple(
            config=_config(row.thread_id, row.checkpoint_ns, row.checkpoint_id),
            checkpoint=self.serde.loads_typed((row.checkpoint_type, row.checkpoint_blob)),
            metadata=self.serde.loads_typed((row.metadata_type, row.metadata_blob)),
            parent_config=(
                _config(row.thread_id, row.checkpoint_ns, row.parent_checkpoint_id)
                if row.parent_checkpoint_id is not None else None
            ),
            pending_writes=[
                (write.task_id, write.channel, self.serde.loads_typed((write.value_type, write.value_blob)))
                for write in writes
            ],
        )

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        """保存完整快照，包括未变化 channel，因而无需单独存储 channel blobs。"""
        configurable = config["configurable"]
        thread_id = configurable["thread_id"]
        namespace = configurable.get("checkpoint_ns", "")
        checkpoint_type, checkpoint_blob = self.serde.dumps_typed(checkpoint)
        metadata_type, metadata_blob = self.serde.dumps_typed(get_checkpoint_metadata(config, metadata))
        statement = insert(ServiceCheckpoint).values(
            thread_id=thread_id,
            namespace_hash=_namespace_hash(namespace),
            checkpoint_ns=namespace,
            checkpoint_id=checkpoint["id"],
            parent_checkpoint_id=get_checkpoint_id(config),
            checkpoint_type=checkpoint_type,
            checkpoint_blob=checkpoint_blob,
            metadata_type=metadata_type,
            metadata_blob=metadata_blob,
        )
        statement = statement.on_duplicate_key_update(
            checkpoint_ns=statement.inserted.checkpoint_ns,
            parent_checkpoint_id=statement.inserted.parent_checkpoint_id,
            checkpoint_type=statement.inserted.checkpoint_type,
            checkpoint_blob=statement.inserted.checkpoint_blob,
            metadata_type=statement.inserted.metadata_type,
            metadata_blob=statement.inserted.metadata_blob,
        )
        async with self._sessions() as session, session.begin():
            await self._fence(session)
            await session.execute(statement)
        return _config(thread_id, namespace, checkpoint["id"])

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        configurable = config["configurable"]
        statements = []
        for index, (channel, value) in enumerate(writes):
            value_type, value_blob = self.serde.dumps_typed(value)
            write_index = WRITES_IDX_MAP.get(channel, index)
            statement = insert(ServiceCheckpointWrite).values(
                thread_id=configurable["thread_id"],
                namespace_hash=_namespace_hash(configurable.get("checkpoint_ns", "")),
                checkpoint_id=configurable["checkpoint_id"],
                task_id=task_id,
                write_index=write_index,
                task_path=task_path,
                channel=channel,
                value_type=value_type,
                value_blob=value_blob,
            )
            if write_index < 0:
                statement = statement.on_duplicate_key_update(
                    task_path=statement.inserted.task_path,
                    channel=statement.inserted.channel,
                    value_type=statement.inserted.value_type,
                    value_blob=statement.inserted.value_blob,
                )
            else:
                statement = statement.on_duplicate_key_update(
                    write_index=ServiceCheckpointWrite.write_index
                )
            statements.append(statement)
        async with self._sessions() as session, session.begin():
            await self._fence(session)
            for statement in statements:
                await session.execute(statement)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        if limit is not None and limit <= 0:
            return
        statement = select(ServiceCheckpoint)
        if config is not None:
            configurable = config["configurable"]
            statement = statement.where(ServiceCheckpoint.thread_id == configurable["thread_id"])
            if (namespace := configurable.get("checkpoint_ns")) is not None:
                statement = statement.where(ServiceCheckpoint.namespace_hash == _namespace_hash(namespace))
            if checkpoint_id := get_checkpoint_id(config):
                statement = statement.where(ServiceCheckpoint.checkpoint_id == checkpoint_id)
        if before is not None and (checkpoint_id := get_checkpoint_id(before)):
            statement = statement.where(ServiceCheckpoint.checkpoint_id < checkpoint_id)
        statement = statement.order_by(
            ServiceCheckpoint.checkpoint_id.desc(),
            ServiceCheckpoint.thread_id,
            ServiceCheckpoint.namespace_hash,
        )
        if limit is not None and not filter:
            statement = statement.limit(limit)
        results = []
        async with self._sessions() as session:
            rows = (await session.scalars(statement)).all()
            for row in rows:
                metadata = self.serde.loads_typed((row.metadata_type, row.metadata_blob))
                if filter and not all(metadata.get(key) == value for key, value in filter.items()):
                    continue
                results.append(await self._tuple(session, row))
                if limit is not None and len(results) >= limit:
                    break
        for result in results:
            yield result

    async def adelete_thread(self, thread_id: str) -> None:
        async with self._sessions() as session, session.begin():
            await self._fence(session)
            await session.execute(delete(ServiceCheckpointWrite).where(ServiceCheckpointWrite.thread_id == thread_id))
            await session.execute(delete(ServiceCheckpoint).where(ServiceCheckpoint.thread_id == thread_id))


def _namespace_hash(namespace: str) -> str:
    return sha256(namespace.encode("utf-8")).hexdigest()


def _config(thread_id: str, namespace: str, checkpoint_id: str) -> RunnableConfig:
    return {"configurable": {
        "thread_id": thread_id,
        "checkpoint_ns": namespace,
        "checkpoint_id": checkpoint_id,
    }}
