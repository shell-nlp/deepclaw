"""DeepClaw 原生后台任务运行器。"""

from __future__ import annotations

import asyncio
from functools import lru_cache
import time
from typing import Any
import uuid

from loguru import logger

from deepclaw.background_tasks.models import (
    BackgroundTaskRecord,
    BackgroundTaskStatus,
    clip_text,
)
from deepclaw.background_tasks.runtime import (
    BackgroundTaskExecution,
    BackgroundTaskExecutor,
    BackgroundTaskOutcome,
)
from deepclaw.background_tasks.store import BackgroundTaskStore
from deepclaw.settings import settings
from deepclaw.web_backend.background_tasks.store import get_background_task_store


class _LiveTaskProgress:
    """在任务执行期间收集工具进度，不逐事件写数据库。"""

    def __init__(self) -> None:
        """初始化进度收集器。

        Args:
            无。
        """
        self.last_text: str | None = None
        self.count = 0

    def write(self, value: Any) -> None:
        """接收工具流式输出并提取简短预览。

        Args:
            value: 工具写入的任意进度值。
        """
        self.count += 1
        text = self._event_text(value)
        if text:
            self.last_text = clip_text(text, 240)

    @staticmethod
    def _event_text(value: Any) -> str | None:
        """把进度事件转换为简短文本。

        Args:
            value: 进度事件。
        """
        if isinstance(value, str):
            return value
        if isinstance(value, dict):
            for key in ("message", "text", "status", "output", "delta"):
                item = value.get(key)
                if isinstance(item, str) and item.strip():
                    return item
            nested = value.get("device_execution")
            if isinstance(nested, dict) and isinstance(nested.get("status"), str):
                return f"设备任务状态：{nested['status']}"
        return None


class BackgroundTaskRuntime:
    """在 DeepClaw 进程内执行后台工具任务并持久化状态。"""

    def __init__(
        self,
        store: BackgroundTaskStore | None = None,
        *,
        timeout_seconds: float | None = None,
        max_concurrent: int | None = None,
    ) -> None:
        """创建后台任务运行器。

        Args:
            store: 任务存储；为空时使用进程单例。
            timeout_seconds: 单个任务默认超时秒数；为空时读取配置。
            max_concurrent: 当前进程并发执行上限；为空时读取配置。
        """
        self.store = store or get_background_task_store()
        self.timeout_seconds = float(
            timeout_seconds
            if timeout_seconds is not None
            else getattr(settings, "BACKGROUND_TASK_TIMEOUT_SECONDS", 1800)
        )
        concurrent = max_concurrent
        if concurrent is None:
            concurrent = getattr(settings, "BACKGROUND_TASK_MAX_CONCURRENT", 8)
        self._semaphore = asyncio.Semaphore(max(1, int(concurrent)))
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._heartbeats: dict[str, asyncio.Task[None]] = {}
        self._progress: dict[str, _LiveTaskProgress] = {}
        self.worker_id = f"worker_{uuid.uuid4().hex}"
        self.heartbeat_seconds = float(
            getattr(settings, "BACKGROUND_TASK_HEARTBEAT_SECONDS", 10)
        )
        self.recovery_seconds = float(
            getattr(settings, "BACKGROUND_TASK_RECOVERY_STALE_SECONDS", 30)
        )
        self._recovery_task: asyncio.Task[None] | None = None

    async def startup(self) -> None:
        """初始化存储并清理上次进程异常中断遗留的任务。

        Args:
            无。
        """
        await self.store.initialize()
        stale_seconds = float(
            getattr(settings, "BACKGROUND_TASK_RECOVERY_STALE_SECONDS", 30)
        )
        recovered = await self.store.recover_incomplete_tasks(
            stale_before=time.time() - stale_seconds
        )
        if recovered:
            logger.warning("后台任务启动恢复：{} 个未完成任务已标记为取消", recovered)
        if self._recovery_task is None or self._recovery_task.done():
            self._recovery_task = asyncio.create_task(self._recover_stale_loop())

    async def _recover_stale_loop(self) -> None:
        """周期性回收心跳过期的遗留任务，支撑多 worker 租约模型。

        Args:
            无。
        """
        interval = max(5.0, self.recovery_seconds / 2)
        while True:
            try:
                await asyncio.sleep(interval)
                recovered = await self.store.recover_incomplete_tasks(
                    stale_before=time.time() - self.recovery_seconds
                )
                if recovered:
                    logger.warning("后台任务租约回收：{} 个过期任务已标记为取消", recovered)
            except asyncio.CancelledError:
                return
            except Exception as exc:  # noqa: BLE001
                logger.warning("后台任务租约回收循环异常: {}", exc)

    async def shutdown(self) -> None:
        """取消当前进程内所有运行中的后台任务。

        Args:
            无。
        """
        task_ids = list(self._tasks)
        tasks = [task for task in self._tasks.values() if not task.done()]
        heartbeats = [task for task in self._heartbeats.values() if not task.done()]
        for task in [*tasks, *heartbeats]:
            task.cancel()
        if self._recovery_task is not None and not self._recovery_task.done():
            self._recovery_task.cancel()
            heartbeats.append(self._recovery_task)
        if tasks or heartbeats:
            await asyncio.gather(*tasks, *heartbeats, return_exceptions=True)
        for task_id in task_ids:
            task = await self.store.get_task(task_id)
            if (
                task is None
                or task.is_terminal()
                or task.worker_id != self.worker_id
            ):
                continue
            now = time.time()
            task.status = BackgroundTaskStatus.CANCELLED
            task.error = "服务关闭，后台任务已中断。"
            task.heartbeat_at = now
            task.updated_at = now
            task.finished_at = now
            await self.store.save_task(task)
        self._recovery_task = None
        self._tasks.clear()
        self._heartbeats.clear()
        self._progress.clear()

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
        """创建并调度一个后台任务，相同父工具调用自动幂等。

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
        idempotency_key = None
        if parent_tool_call_id:
            idempotency_key = f"{parent_thread_id}:{parent_tool_call_id}"
            existing = await self.store.find_by_idempotency_key(idempotency_key)
            if existing is not None:
                return existing

        now = time.time()
        task = BackgroundTaskRecord(
            task_id=f"bg_{uuid.uuid4().hex}",
            parent_thread_id=parent_thread_id,
            owner_user_id=owner_user_id,
            tool_name=tool_name,
            agent_name=agent_name,
            title=clip_text(title, 500) or tool_name,
            parent_tool_call_id=parent_tool_call_id,
            idempotency_key=idempotency_key,
            metadata=dict(metadata or {}),
            worker_id=self.worker_id,
            heartbeat_at=now,
            created_at=now,
            updated_at=now,
        )
        created = await self.store.create_task(task)
        if not created:
            if idempotency_key:
                existing = await self.store.find_by_idempotency_key(idempotency_key)
                if existing is not None:
                    return existing
            raise RuntimeError("后台任务创建冲突，且未找到幂等记录。")

        self._schedule(task.task_id, execute)
        return task

    def _schedule(self, task_id: str, execute: BackgroundTaskExecutor) -> None:
        """在当前事件循环中启动后台任务。

        Args:
            task_id: 后台任务 ID。
            execute: 实际执行函数。
        """
        existing = self._tasks.get(task_id)
        if existing is not None and not existing.done():
            return
        task = asyncio.create_task(self._execute(task_id, execute))
        self._tasks[task_id] = task
        heartbeat = asyncio.create_task(self._heartbeat(task_id))
        self._heartbeats[task_id] = heartbeat

        def cleanup(_task: asyncio.Task[None], current_task_id: str = task_id) -> None:
            """任务结束时清理执行句柄和心跳协程。

            Args:
                _task: 已结束的执行任务。
                current_task_id: 后台任务 ID。
            """
            self._tasks.pop(current_task_id, None)
            current_heartbeat = self._heartbeats.pop(current_task_id, None)
            if current_heartbeat is not None and not current_heartbeat.done():
                current_heartbeat.cancel()

        task.add_done_callback(cleanup)

    async def _heartbeat(self, task_id: str) -> None:
        """周期性刷新后台任务租约，避免其他 worker 错误回收活跃任务。

        Args:
            task_id: 后台任务 ID。
        """
        try:
            while True:
                await asyncio.sleep(self.heartbeat_seconds)
                await self.store.touch_task(
                    task_id,
                    worker_id=self.worker_id,
                    heartbeat_at=time.time(),
                )
        except asyncio.CancelledError:
            return
        except Exception as exc:  # noqa: BLE001
            logger.warning("后台任务心跳刷新失败 task_id={} error={}", task_id, exc)

    async def _execute(self, task_id: str, execute: BackgroundTaskExecutor) -> None:
        """执行后台任务并写入最终状态。

        Args:
            task_id: 后台任务 ID。
            execute: 实际执行函数。
        """
        task = await self.store.get_task(task_id)
        if task is None or task.is_terminal():
            return

        progress = _LiveTaskProgress()
        self._progress[task_id] = progress
        outcome: BackgroundTaskOutcome | None = None
        failure: Exception | None = None
        timed_out = False
        cancelled = False

        try:
            async with self._semaphore:
                latest = await self.store.get_task(task_id)
                if latest is None or latest.status == BackgroundTaskStatus.CANCELLED:
                    return
                latest.status = BackgroundTaskStatus.RUNNING
                latest.started_at = time.time()
                latest.updated_at = latest.started_at
                latest.worker_id = self.worker_id
                latest.heartbeat_at = latest.started_at
                await self.store.save_task(latest)
                execution = BackgroundTaskExecution(
                    task_id=task_id,
                    parent_thread_id=latest.parent_thread_id,
                    owner_user_id=latest.owner_user_id,
                    stream_writer=progress.write,
                )
                try:
                    outcome = await asyncio.wait_for(
                        execute(execution),
                        timeout=self.timeout_seconds,
                    )
                except TimeoutError:
                    timed_out = True
                except asyncio.CancelledError:
                    cancelled = True
                    raise
                except Exception as exc:  # noqa: BLE001
                    failure = exc
        except asyncio.CancelledError:
            cancelled = True
            raise
        finally:
            self._progress.pop(task_id, None)
            await self._finalize_task(
                task_id,
                outcome=outcome,
                failure=failure,
                timed_out=timed_out,
                cancelled=cancelled,
                progress=progress,
            )

    async def _finalize_task(
        self,
        task_id: str,
        *,
        outcome: BackgroundTaskOutcome | None,
        failure: Exception | None,
        timed_out: bool,
        cancelled: bool,
        progress: _LiveTaskProgress,
    ) -> None:
        """将任务执行结果写入存储，不覆盖外部已取消状态。

        Args:
            task_id: 后台任务 ID。
            outcome: 正常执行结果。
            failure: 执行异常。
            timed_out: 是否超时。
            cancelled: 是否因协程取消而结束。
            progress: 执行期间收集的进度。
        """
        latest = await self.store.get_task(task_id)
        if latest is None or latest.is_terminal():
            return
        now = time.time()
        if cancelled:
            latest.status = BackgroundTaskStatus.CANCELLED
            latest.error = "任务已取消。"
        elif timed_out:
            latest.status = BackgroundTaskStatus.TIMEOUT
            latest.error = f"任务执行超过 {int(self.timeout_seconds)} 秒，已停止。"
            latest.summary = clip_text(latest.error, 240)
        elif failure is not None:
            latest.status = BackgroundTaskStatus.ERROR
            latest.error = str(failure) or type(failure).__name__
            latest.summary = clip_text(latest.error, 240)
        else:
            result = outcome or BackgroundTaskOutcome()
            terminal_statuses = {
                BackgroundTaskStatus.SUCCESS,
                BackgroundTaskStatus.ERROR,
                BackgroundTaskStatus.TIMEOUT,
                BackgroundTaskStatus.CANCELLED,
            }
            latest.status = result.status if result.status in terminal_statuses else BackgroundTaskStatus.SUCCESS
            latest.result_text = result.content or None
            latest.error = result.error or (result.content if latest.status == BackgroundTaskStatus.ERROR else None)
            latest.summary = (
                clip_text(result.summary, 240)
                or clip_text(result.content, 240)
                or clip_text(progress.last_text, 240)
            )
            if result.metadata:
                latest.metadata = {**latest.metadata, **result.metadata}
        if latest.summary is None:
            latest.summary = clip_text(progress.last_text, 240)
        latest.updated_at = now
        latest.heartbeat_at = now
        latest.finished_at = now
        await self.store.save_task(latest)

    async def get_task(
        self,
        task_id: str,
        *,
        owner_user_id: str | None = None,
        parent_thread_id: str | None = None,
    ) -> BackgroundTaskRecord | None:
        """读取任务，并按需校验归属。

        Args:
            task_id: 后台任务 ID。
            owner_user_id: 可选的归属用户过滤条件。
            parent_thread_id: 可选的父 Thread 过滤条件。
        """
        task = await self.store.get_task(task_id)
        if task is None:
            return None
        if owner_user_id is not None and task.owner_user_id != owner_user_id:
            return None
        if parent_thread_id is not None and task.parent_thread_id != parent_thread_id:
            return None
        return task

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
        return await self.store.list_tasks_by_parent(
            parent_thread_id,
            owner_user_id,
            limit=limit,
        )

    async def cancel_task(
        self,
        task_id: str,
        *,
        owner_user_id: str | None = None,
        parent_thread_id: str | None = None,
        cancelled_by_user: bool = False,
    ) -> BackgroundTaskRecord | None:
        """取消后台任务并尝试终止当前进程内执行。

        Args:
            task_id: 后台任务 ID。
            owner_user_id: 可选的归属用户过滤条件。
            parent_thread_id: 可选的父 Thread 过滤条件。
            cancelled_by_user: 是否由用户手动停止。
        """
        task = await self.get_task(
            task_id,
            owner_user_id=owner_user_id,
            parent_thread_id=parent_thread_id,
        )
        if task is None:
            return None
        if task.is_terminal():
            return task
        now = time.time()
        task.status = BackgroundTaskStatus.CANCELLED
        if cancelled_by_user:
            task.error = "用户手动停止了该子代理任务。"
            task.metadata = {**task.metadata, "cancelled_by": "user"}
        else:
            task.error = "任务已取消。"
        task.summary = clip_text(task.error, 240)
        task.updated_at = now
        task.heartbeat_at = now
        task.finished_at = now
        await self.store.save_task(task)
        running = self._tasks.get(task_id)
        if running is not None and not running.done():
            running.cancel()
        return task

    async def claim_notifications(
        self,
        *,
        parent_thread_id: str,
        owner_user_id: str,
        limit: int = 20,
    ) -> list[BackgroundTaskRecord]:
        """领取待注入父代理事件流的任务通知。

        Args:
            parent_thread_id: 父 Thread ID。
            owner_user_id: 任务所属用户 ID。
            limit: 最大领取数量。
        """
        return await self.store.claim_pending_notifications(
            parent_thread_id,
            owner_user_id,
            limit=limit,
        )

    async def acknowledge_notification(
        self,
        task_id: str,
        *,
        owner_user_id: str,
    ) -> None:
        """标记终态任务的结果已经通过显式查询交付给模型。

        Args:
            task_id: 后台任务 ID。
            owner_user_id: 任务所属用户 ID。
        """
        task = await self.get_task(task_id, owner_user_id=owner_user_id)
        if task is None or not task.is_terminal() or task.notification_delivered_at is not None:
            return
        task.notification_delivered_at = time.time()
        await self.store.save_task(task)


@lru_cache(maxsize=1)
def get_background_task_runtime() -> BackgroundTaskRuntime:
    """获取当前进程的后台任务运行器单例。

    Args:
        无。
    """
    return BackgroundTaskRuntime()