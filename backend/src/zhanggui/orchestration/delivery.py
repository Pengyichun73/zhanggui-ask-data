import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from contextlib import suppress
from typing import Any

from zhanggui.core.errors import PlatformError

Guard = Callable[[], Awaitable[None]]
_sink: ContextVar[Any] = ContextVar("zhanggui_delivery", default=None)


def bind_delivery(sink: Any):
    return _sink.set(sink)


def reset_delivery(token: Any) -> None:
    _sink.reset(token)


async def publish(event_type: str, payload: dict[str, Any], guard: Guard) -> None:
    sink = _sink.get()
    if sink is not None:
        await sink.emit(event_type, payload, guard=guard, wait=True)


async def publish_blocks(blocks: list[dict[str, Any]], guard: Guard) -> None:
    sink = _sink.get()
    if sink is None:
        return
    visible = [block for block in blocks if block.get("type") not in {"citation", "figure_gallery"}]
    for index, block in enumerate(visible):
        await sink.emit("block.upsert", {"block_id": block["id"], "version": 1_000_000,
                        "order": block.get("order", index), "block": block}, guard=guard, wait=index == len(visible) - 1)


def stable_blocks(prefix: str, blocks: list[dict[str, Any]], order: int = 0) -> list[dict[str, Any]]:
    return [{**block, "id": block.get("id") or f"{prefix}:{index}", "order": order + index} for index, block in enumerate(blocks)]


def apply_delivery(result: dict[str, Any] | None, events: list[tuple[str, dict[str, Any]]], attempt: int) -> dict[str, Any]:
    value = dict(result or {})
    prior = value.get("delivery") or {}
    if prior.get("attempt") != attempt:
        value = {"blocks": []}
        prior = {}
    versions = dict(prior.get("versions") or {})
    blocks = {block["id"]: dict(block) for block in value.get("blocks", []) if isinstance(block, dict) and isinstance(block.get("id"), str)}
    evidence = prior.get("_evidence", [])
    for event_type, payload in events:
        if event_type == "blocks.reset":
            evidence = []
            blocks.clear()
            versions.clear()
            continue
        if event_type == "progress":
            continue
        if payload.get("_evidence"):
            evidence = payload["_evidence"]
        identifier, version = payload.get("block_id"), payload.get("version")
        if not isinstance(identifier, str) or not isinstance(version, int) or version <= versions.get(identifier, 0):
            continue
        if event_type == "block.invalidated":
            blocks.pop(identifier, None)
        elif event_type == "content.delta":
            block = blocks.get(identifier, {"id": identifier, "type": "text", "text": "", "order": payload.get("order", 0)})
            text = block.get("text", "")
            if block.get("type") != "text" or len(text) != payload.get("offset"):
                raise PlatformError("DELIVERY_CONFLICT", "正文增量与已持久化内容不一致。", 409)
            blocks[identifier] = {**block, "text": text + payload["text"], "deliveryState": "streaming", "deliveryVersion": version}
        elif event_type in {"block.upsert", "content.completed"}:
            block = payload.get("block")
            if not isinstance(block, dict):
                raise PlatformError("DELIVERY_INVALID", "结果块事件缺少内容。", 500)
            blocks[identifier] = {**block, "id": identifier, "order": payload.get("order", 0),
                                  "deliveryVersion": version, "deliveryState": "completed"}
        versions[identifier] = version
    value["blocks"] = sorted(blocks.values(), key=lambda block: (block.get("order", 0), block["id"]))
    value["delivery"] = {"protocol": "run-content.v1", "attempt": attempt, "versions": versions}
    if evidence:
        value["delivery"]["_evidence"] = evidence
    return value


class EventBuffer:
    def __init__(self, repository: Any, run: Any, worker_id: str, window: float = 0.1) -> None:
        self.repository, self.run, self.worker_id = repository, run, worker_id
        self.window = window
        self.closed = False
        self.started = time.monotonic()
        self.first_text = False
        self.queue: asyncio.Queue[Any] = asyncio.Queue(maxsize=64)
        self.task = asyncio.create_task(self._pump())

    async def emit(self, event_type: str, payload: dict[str, Any], *, guard: Guard | None = None, wait: bool = False) -> None:
        if self.closed:
            raise asyncio.CancelledError
        if self.task.done():
            self.task.result()
        if len(json.dumps(payload, ensure_ascii=False).encode()) > 256 * 1024:
            if event_type in {"block.upsert", "content.completed"}:
                logging.getLogger(__name__).info("run.delivery.deferred", extra={"reason": "large_block_waits_for_final_snapshot"})
                return
            raise PlatformError("DELIVERY_TOO_LARGE", "增量事件超过单次传输预算。", 422)
        receipt = asyncio.get_running_loop().create_future() if wait else None
        await asyncio.wait_for(self.queue.put((event_type, payload, guard, receipt, time.monotonic())), timeout=10)
        if self.closed:
            self._discard_queued()
            raise asyncio.CancelledError
        if receipt is not None:
            done, _ = await asyncio.wait([receipt, self.task], return_when=asyncio.FIRST_COMPLETED)
            if self.task in done:
                self.task.result()
            await receipt

    async def _pump(self) -> None:
        while True:
            first = await self.queue.get()
            batch = [first]
            try:
                await asyncio.sleep(self.window)
                while len(batch) < 32 and not self.queue.empty():
                    batch.append(self.queue.get_nowait())
                checked: set[int] = set()
                events = []
                dequeued = time.monotonic()
                for event_type, payload, guard, _, _ in batch:
                    if guard is not None and id(guard) not in checked:
                        await guard()
                        checked.add(id(guard))
                    events.append((event_type, payload))
                if self.closed:
                    raise asyncio.CancelledError
                await self.repository.append_delivery_batch(self.run.id, self.worker_id, self.run.attempt, events)
                # 以持久化为界，不能由此推断客户端已显示。
                logger = logging.getLogger(__name__)
                logger.info("run.delivery.batch", extra={
                    "batch_size": len(batch), "queue_wait_ms": round((dequeued - first[4]) * 1000, 2),
                })
                if not self.first_text and any(
                    (kind == "content.delta" and payload.get("text"))
                    or (kind in {"block.upsert", "content.completed"} and (payload.get("block") or {}).get("type") == "text"
                        and payload["block"].get("text"))
                    for kind, payload in events
                ):
                    self.first_text = True
                    logger.info("run.delivery.first_text_persisted", extra={
                        "duration_ms": round((time.monotonic() - self.started) * 1000, 2),
                    })
                for _, _, _, receipt, _ in batch:
                    if receipt is not None and not receipt.done():
                        receipt.set_result(None)
            finally:
                for _, _, _, receipt, _ in batch:
                    if receipt is not None and not receipt.done():
                        receipt.cancel()
                    self.queue.task_done()

    async def flush(self) -> None:
        join = asyncio.create_task(self.queue.join())
        try:
            done, _ = await asyncio.wait([join, self.task], return_when=asyncio.FIRST_COMPLETED)
            if self.task in done:
                self.task.result()
            await join
        finally:
            join.cancel()
            with suppress(asyncio.CancelledError):
                await join

    async def close(self) -> None:
        if self.closed:
            self._discard_queued()
            return
        self.closed = True
        if not self.task.done() and not self.task.cancelling():
            self.task.cancel()
        done, _ = await asyncio.wait({self.task}, timeout=5)
        if done:
            self._consume_pump(self.task)
        else:
            self.task.add_done_callback(self._consume_pump)
            logging.getLogger(__name__).warning("run.cancel.buffer_cleanup_deferred", extra={"run_id": self.run.id})
        self._discard_queued()
        logging.getLogger(__name__).info("run.cancel.delivery_buffer_closed", extra={"run_id": self.run.id, "attempt": self.run.attempt})

    @staticmethod
    def _consume_pump(task: asyncio.Task[Any]) -> None:
        with suppress(asyncio.CancelledError, Exception):
            task.result()

    def _discard_queued(self) -> None:
        while not self.queue.empty():
            _, _, _, receipt, _ = self.queue.get_nowait()
            if receipt is not None and not receipt.done():
                receipt.cancel()
            self.queue.task_done()


class TextDelivery:
    def __init__(self, identifier: str, guard: Guard, enabled: bool, order: int = 0, *, evidence=None) -> None:
        self.evidence = evidence
        self.identifier, self.guard, self.enabled, self.order = identifier, guard, enabled, order
        self.text = ""
        self.offset = self.version = 0
        self.lock = asyncio.Lock()
        self.task: asyncio.Task[Any] | None = None
        self.stopping = asyncio.Event()
        self.last_flush = time.monotonic()

    async def __aenter__(self):
        if self.enabled:
            self.task = asyncio.create_task(self._pump())
        return self

    async def append(self, text: str) -> None:
        if self.task is not None and self.task.done():
            self.task.result()
        async with self.lock:
            if len(self.text) + len(text) > 64000:
                raise PlatformError("ANSWER_TOO_LARGE", "本次回答超过正文预算。", 422)
            self.text += text
        if self.enabled and (self.offset == 0 or len(self.text) - self.offset >= 4096):
            await self.flush()

    async def flush(self) -> None:
        async with self.lock:
            if self.enabled and self.offset < len(self.text):
                end = min(len(self.text), self.offset + 4096)
                self.version += 1
                await publish("content.delta", {**({"_evidence": self.evidence} if self.evidence else {}),
                                               "block_id": self.identifier, "version": self.version, "order": self.order,
                                               "offset": self.offset, "offset_unit": "codepoint", "text": self.text[self.offset:end]}, self.guard)
                self.offset = end
                self.last_flush = time.monotonic()

    async def _pump(self) -> None:
        while not self.stopping.is_set():
            try:
                await asyncio.wait_for(self.stopping.wait(), timeout=0.1)
            except TimeoutError:
                if len(self.text) - self.offset >= 64 or time.monotonic() - self.last_flush >= 0.4:
                    await self.flush()

    async def __aexit__(self, kind, value, traceback):
        if self.task is not None:
            self.stopping.set()
            if kind is not None:
                self.enabled = False
                self.task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await self.task
            else:
                await self.task
        if kind is None and self.enabled:
            while self.offset < len(self.text):
                await self.flush()
