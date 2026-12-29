"""后台任务领域的纯数据模型与状态定义。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
import time
from typing import Any


class BackgroundTaskStatus(StrEnum):
    """后台任务的统一状态。"""

    PENDING = "pending"
    RUNNING = "running"
    WAITING = "waiting"
    SUCCESS = "success"
    ERROR = "error"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"


ACTIVE_BACKGROUND_TASK_STATUSES = frozenset(
    {
        BackgroundTaskStatus.PENDING,
        BackgroundTaskStatus.RUNNING,
        BackgroundTaskStatus.WAITING,
    }
)
TERMINAL_BACKGROUND_TASK_STATUSES = frozenset(
    {
        BackgroundTaskStatus.SUCCESS,
        BackgroundTaskStatus.ERROR,
        BackgroundTaskStatus.TIMEOUT,
        BackgroundTaskStatus.CANCELLED,
    }
)


@dataclass(slots=True)
class BackgroundTaskRecord:
    """可跨存储层传递的后台任务记录。"""

    task_id: str
    parent_thread_id: str
    owner_user_id: str
    tool_name: str
    agent_name: str
    title: str
    status: BackgroundTaskStatus = BackgroundTaskStatus.PENDING
    parent_tool_call_id: str | None = None
    idempotency_key: str | None = None
    summary: str | None = None
    result_text: str | None = None
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    notification_delivered_at: float | None = None
    worker_id: str | None = None
    heartbeat_at: float | None = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    started_at: float | None = None
    finished_at: float | None = None

    def is_terminal(self) -> bool:
        """判断当前任务是否已经进入终态。

        Args:
            无。
        """
        return self.status in TERMINAL_BACKGROUND_TASK_STATUSES


def clip_text(value: str | None, limit: int) -> str | None:
    """裁剪过长文本并保留省略号。

    Args:
        value: 待裁剪文本。
        limit: 最大字符数。
    """
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if len(text) <= limit:
        return text
    if limit <= 1:
        return text[:limit]
    return text[: limit - 1].rstrip() + "…"