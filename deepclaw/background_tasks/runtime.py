"""后台任务运行时的抽象契约。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from deepclaw.background_tasks.models import (
    BackgroundTaskRecord,
    BackgroundTaskStatus,
)


@dataclass(slots=True)
class BackgroundTaskExecution:
    """后台任务执行期间可用的受控上下文。"""

    task_id: str
    parent_thread_id: str
    owner_user_id: str
    stream_writer: Callable[[Any], None]


@dataclass(slots=True)
class BackgroundTaskOutcome:
    """工具执行完成后回写到后台任务的结果。"""

    content: str = ""
    status: BackgroundTaskStatus = BackgroundTaskStatus.SUCCESS
    summary: str | None = None
    error: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


BackgroundTaskExecutor = Callable[
    [BackgroundTaskExecution],
    Awaitable[BackgroundTaskOutcome],
]


class BackgroundTaskScheduler(Protocol):
    """中间件依赖的后台任务调度契约。"""

    async def submit(
        self,
        *,
        parent_thread_id: str,
        owner_user_id: str,
        parent_tool_call_id: str | None,
        tool_name: str,
        agent_name: str,
        title: str,
        execute: BackgroundTaskExecutor,
        metadata: dict[str, Any] | None = None,
    ) -> BackgroundTaskRecord:
        """提交并调度后台任务。

        Args:
            parent_thread_id: 父 Thread ID。
            owner_user_id: 任务所属用户 ID。
            parent_tool_call_id: 父模型工具调用 ID。
            tool_name: 被后台执行的工具名称。
            agent_name: 展示用执行者名称。
            title: 展示用任务标题。
            execute: 实际执行函数。
            metadata: 可选的脱敏任务元数据。
        """

    async def get_task(
        self,
        task_id: str,
        *,
        owner_user_id: str | None = None,
        parent_thread_id: str | None = None,
    ) -> BackgroundTaskRecord | None:
        """读取后台任务。

        Args:
            task_id: 后台任务 ID。
            owner_user_id: 可选的归属用户过滤条件。
            parent_thread_id: 可选的父 Thread 过滤条件。
        """

    async def list_tasks(
        self,
        parent_thread_id: str,
        owner_user_id: str,
        *,
        limit: int = 50,
    ) -> list[BackgroundTaskRecord]:
        """列出父 Thread 下属于指定用户的任务。

        Args:
            parent_thread_id: 父 Thread ID。
            owner_user_id: 任务所属用户 ID。
            limit: 最大返回数量。
        """

    async def cancel_task(
        self,
        task_id: str,
        *,
        owner_user_id: str | None = None,
        parent_thread_id: str | None = None,
        cancelled_by_user: bool = False,
    ) -> BackgroundTaskRecord | None:
        """取消后台任务。

        Args:
            task_id: 后台任务 ID。
            owner_user_id: 可选的归属用户过滤条件。
            parent_thread_id: 可选的父 Thread 过滤条件。
            cancelled_by_user: 是否由用户手动停止。
        """

    async def claim_notifications(
        self,
        *,
        parent_thread_id: str,
        owner_user_id: str,
        limit: int = 20,
    ) -> list[BackgroundTaskRecord]:
        """领取待注入父代理消息流的终态任务通知。

        Args:
            parent_thread_id: 父 Thread ID。
            owner_user_id: 任务所属用户 ID。
            limit: 最大领取数量。
        """

    async def acknowledge_notification(
        self,
        task_id: str,
        *,
        owner_user_id: str,
    ) -> None:
        """确认通知已经通过显式查询交付给模型，避免重复注入。

        Args:
            task_id: 后台任务 ID。
            owner_user_id: 任务所属用户 ID。
        """