"""Run budget enforcement and MongoDB-backed LangGraph checkpointer for Deep Research.

Provides:
- ``RunBudget``: Explicit wall-clock and tool-call budget for a Deep Research
  execution so long runs converge gracefully into ``verdict_node`` with all
  collected evidence instead of hitting hard outer stream timeouts.
- ``MongoCheckpointSaver``: Lightweight async LangGraph ``BaseCheckpointSaver``
  persisting node-level Deep Research graph checkpoints in MongoDB
  (``deep_research_checkpoints``) keyed by ``thread_id`` / ``run_id``.
"""

from __future__ import annotations

import base64
import time
from collections.abc import AsyncIterator, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import structlog
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)

logger = structlog.get_logger()

CHECKPOINT_COLLECTION = "deep_research_checkpoints"
WRITES_COLLECTION = "deep_research_checkpoint_writes"


@dataclass
class RunBudget:
    """Wall-clock and tool-call budget for one Deep Research run."""

    max_wall_seconds: float = 480.0
    verdict_reserve_seconds: float = 90.0
    max_total_tool_calls: int = 40
    started_at: float = field(default_factory=time.perf_counter)
    tool_calls_used: int = 0

    @property
    def elapsed_seconds(self) -> float:
        return max(0.0, time.perf_counter() - self.started_at)

    @property
    def remaining_seconds(self) -> float:
        return max(0.0, self.max_wall_seconds - self.elapsed_seconds)

    def record_tool_calls(self, count: int) -> None:
        if count > 0:
            self.tool_calls_used += count

    def should_converge_to_verdict(self) -> tuple[bool, str | None]:
        """Return (True, reason) when debate/rebuttal should stop early for verdict."""
        if self.remaining_seconds <= self.verdict_reserve_seconds:
            return (
                True,
                f"wall_time_budget_reserve_reached ({self.elapsed_seconds:.0f}s/"
                f"{self.max_wall_seconds:.0f}s)",
            )
        if self.tool_calls_used >= self.max_total_tool_calls:
            return (
                True,
                f"tool_budget_reached ({self.tool_calls_used}/"
                f"{self.max_total_tool_calls})",
            )
        return False, None


class MongoCheckpointSaver(BaseCheckpointSaver[str]):
    """Async MongoDB LangGraph checkpointer for Deep Research resumability.

    Stores serialized LangGraph checkpoints per ``thread_id`` in MongoDB using
    LangGraph's built-in ``serde.dumps_typed`` / ``loads_typed``. All writes
    are best-effort guarded at the caller level when MongoDB is unavailable.
    """

    def __init__(self, db: Any) -> None:
        super().__init__()
        self._db = db
        self._checkpoints = db.get_collection(CHECKPOINT_COLLECTION)
        self._writes = db.get_collection(WRITES_COLLECTION)

    @staticmethod
    def _encode(serde: Any, obj: Any) -> dict[str, str]:
        type_tag, raw = serde.dumps_typed(obj)
        return {"type": type_tag, "data": base64.b64encode(raw).decode("ascii")}

    @staticmethod
    def _decode(serde: Any, payload: dict[str, str]) -> Any:
        raw = base64.b64decode(payload["data"].encode("ascii"))
        return serde.loads_typed((payload["type"], raw))

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        configurable = config.get("configurable", {})
        thread_id = str(configurable.get("thread_id") or "")
        if not thread_id:
            return None
        checkpoint_ns = str(configurable.get("checkpoint_ns") or "")
        checkpoint_id = configurable.get("checkpoint_id")

        query: dict[str, Any] = {
            "thread_id": thread_id,
            "checkpoint_ns": checkpoint_ns,
        }
        if checkpoint_id:
            query["checkpoint_id"] = str(checkpoint_id)
            doc = await self._checkpoints.find_one(query)
        else:
            cursor = self._checkpoints.find(query).sort("created_at", -1).limit(1)
            docs = await cursor.to_list(length=1)
            doc = docs[0] if docs else None

        if not doc:
            return None

        checkpoint: Checkpoint = self._decode(self.serde, doc["checkpoint"])
        metadata: CheckpointMetadata = self._decode(self.serde, doc["metadata"])
        parent_id = doc.get("parent_checkpoint_id")
        parent_config: RunnableConfig | None = (
            {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": parent_id,
                }
            }
            if parent_id
            else None
        )
        return CheckpointTuple(
            config={
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": doc["checkpoint_id"],
                }
            },
            checkpoint=checkpoint,
            metadata=metadata,
            parent_config=parent_config,
            pending_writes=[],
        )

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        configurable = config.get("configurable", {})
        thread_id = str(configurable.get("thread_id") or "")
        checkpoint_ns = str(configurable.get("checkpoint_ns") or "")
        parent_id = configurable.get("checkpoint_id")
        checkpoint_id = str(checkpoint["id"])

        await self._checkpoints.update_one(
            {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint_id,
            },
            {
                "$set": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": checkpoint_id,
                    "parent_checkpoint_id": str(parent_id) if parent_id else None,
                    "checkpoint": self._encode(self.serde, checkpoint),
                    "metadata": self._encode(self.serde, metadata),
                    "created_at": datetime.now(UTC),
                }
            },
            upsert=True,
        )
        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint_id,
            }
        }

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        configurable = config.get("configurable", {})
        thread_id = str(configurable.get("thread_id") or "")
        checkpoint_ns = str(configurable.get("checkpoint_ns") or "")
        checkpoint_id = str(configurable.get("checkpoint_id") or "")
        if not thread_id or not checkpoint_id:
            return
        for idx, (channel, value) in enumerate(writes):
            await self._writes.update_one(
                {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": checkpoint_id,
                    "task_id": task_id,
                    "idx": idx,
                },
                {
                    "$set": {
                        "channel": channel,
                        "value": self._encode(self.serde, value),
                        "task_path": task_path,
                        "created_at": datetime.now(UTC),
                    }
                },
                upsert=True,
            )

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        query: dict[str, Any] = {}
        if config:
            configurable = config.get("configurable", {})
            if configurable.get("thread_id"):
                query["thread_id"] = str(configurable["thread_id"])
            if "checkpoint_ns" in configurable:
                query["checkpoint_ns"] = str(configurable["checkpoint_ns"])
        cursor = self._checkpoints.find(query).sort("created_at", -1)
        if limit is not None:
            cursor = cursor.limit(limit)
        docs = await cursor.to_list(length=limit or 50)
        for doc in docs:
            yield CheckpointTuple(
                config={
                    "configurable": {
                        "thread_id": doc["thread_id"],
                        "checkpoint_ns": doc.get("checkpoint_ns", ""),
                        "checkpoint_id": doc["checkpoint_id"],
                    }
                },
                checkpoint=self._decode(self.serde, doc["checkpoint"]),
                metadata=self._decode(self.serde, doc["metadata"]),
                parent_config=None,
                pending_writes=[],
            )

    # Sync fallbacks required by BaseCheckpointSaver interface (Deep Research is async)
    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return None

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        return iter(())

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return config

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        return None
