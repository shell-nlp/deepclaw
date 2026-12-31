from __future__ import annotations

import asyncio
import time
from contextlib import aclosing
from dataclasses import dataclass
from typing import Any

from ag_ui.core import EventType, RunAgentInput, RunErrorEvent
from ag_ui.encoder import EventEncoder
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Overwrite
from loguru import logger

from deepclaw.patch.ag_ui_langgraph import DeepClawLangGraphAgent, install_reasoning_text_split
from deepclaw.web_backend.model_store import find_chat_model
from deepclaw.web_backend.pg_pool_diagnostics import postgres_pool_diagnostics
from deepclaw.settings import settings
from deepclaw.utils.model_factory import (
    RUN_CHAT_MODEL,
    RUN_CHAT_STRUCTURED_OUTPUT_FORMAT,
    get_chat_model,
)
from deepclaw.web_backend.agent.run_store import (
    RunState,
    RunStore,
    ThreadState,
    get_or_backfill_thread,
    get_run_store,
)

# LangGraph 只在该 configurable 键存在时才构造 Runtime.server_info。
LANGGRAPH_AUTH_USER_KEY = "langgraph_auth_user"
STREAM_BATCH_WINDOW = 0.04
STREAM_BATCH_SIZE = 32
STREAM_BATCH_CHARS = 4096
STREAM_DELTAS = frozenset({
    "TEXT_MESSAGE_CONTENT", "REASONING_MESSAGE_CONTENT", "TOOL_CALL_ARGS",
})


def _classify_agent_error(message: str) -> tuple[str, str]:
    """把运行错误转换为稳定代码和可读文案。

    Args:
        message: AG-UI RUN_ERROR 的原始消息。
    """
    normalized = message.lower()
    if "couldn't get a connection after" in normalized or "pool timeout" in normalized:
        return (
            "DATABASE_POOL_TIMEOUT",
            f"数据库连接池繁忙，未能及时获取 PostgreSQL 连接（{message}）",
        )
    if message.startswith("Recursion limit ") and "GRAPH_RECURSION_LIMIT" in message:
        return (
            "GRAPH_RECURSION_LIMIT",
            "本轮已达到智能体执行步数上限。可以发送「继续」，或将任务拆成几步。",
        )
    return "RUN_ERROR", message


def _delta_identity(event: Any) -> tuple[str, str] | None:
    """返回可合并增量事件的标识（事件类型 + 消息/工具归属）。

    Args:
        event: AG-UI 事件对象。

    Returns:
        可合并增量返回 (类型, 归属)；非增量事件返回 None。
    """
    kind = getattr(event.type, "value", event.type)
    if kind not in STREAM_DELTAS:
        return None
    if kind == "TOOL_CALL_ARGS":
        return (kind, event.tool_call_id)
    return (kind, event.message_id)


async def _write_stream_batches(
    store: RunStore, run_id: str, queue: asyncio.Queue[Any | None],
) -> None:
    """合并提交模型增量：同类同归属的连续分片拼接成单条事件后落库。

    首片与非增量事件立即提交（保住首字延迟与状态边界），其余增量按
    时间窗、分片数或字符数上限合并。逐 token 一行事件时每行信封开销
    远大于正文，合并后行数与写入量随 token 数线性下降。

    Args:
        store: 事件存储。
        run_id: 当前 Run ID。
        queue: 按原始顺序接收 AG-UI 事件对象的有界队列，None 表示流结束。
    """
    loop = asyncio.get_running_loop()
    encoder = EventEncoder()
    pending: Any | None = None
    pending_identity: tuple[str, str] | None = None
    pending_fragments = 0
    deadline = 0.0
    publish_next = True

    async def flush_pending(*, idle: bool = False) -> None:
        """提交并清空挂起的合并事件。

        Args:
            idle: 是否因等待超时（流暂时空闲）而提交。
        """
        nonlocal pending, pending_identity, pending_fragments, publish_next
        if pending is None:
            return
        await store.append_events(run_id, [encoder.encode(pending)])
        pending = None
        pending_identity = None
        pending_fragments = 0
        # 只有流空闲后重新开始时才单独立即发布首片；连续流按批次合并，
        # 否则每批都会拆出一条单行事件，事务数翻倍。
        publish_next = idle

    while True:
        if pending is not None:
            try:
                async with asyncio.timeout_at(deadline):
                    item = await queue.get()
            except TimeoutError:
                await flush_pending(idle=True)
                continue
        else:
            item = await queue.get()
        if item is None:
            await flush_pending()
            return
        event = item
        identity = _delta_identity(event)
        if identity is None:
            # 非增量事件：连同挂起增量按序立即提交，保证状态边界不被延迟。
            frames = []
            if pending is not None:
                frames.append(encoder.encode(pending))
                pending = None
                pending_identity = None
                pending_fragments = 0
            frames.append(encoder.encode(event))
            await store.append_events(run_id, frames)
            publish_next = True
            continue
        if pending is not None and identity != pending_identity:
            await flush_pending()
        if publish_next:
            # 上一批刚提交或流刚起步：突发首片立即下发，降低首字延迟。
            await store.append_events(run_id, [encoder.encode(event)])
            publish_next = False
            continue
        if pending is None:
            pending = event
            pending_identity = identity
            pending_fragments = 1
            deadline = loop.time() + STREAM_BATCH_WINDOW
        else:
            pending = pending.model_copy(
                update={"delta": pending.delta + event.delta}
            )
            pending_fragments += 1
        if (
            pending_fragments >= STREAM_BATCH_SIZE
            or len(pending.delta) >= STREAM_BATCH_CHARS
            or loop.time() >= deadline
        ):
            await flush_pending()


@dataclass(frozen=True)
class AgentAuthUser:
    """注入给 LangGraph 的最小认证用户对象。

    LangGraph 的 _build_server_info 在 configurable 里读不到用户时不会构造 server_info，
    runtime.server_info.user.identity 就会为空，Store 命名空间只能落到兜底用户；
    这里把已由路由层确认过的用户身份传进去。

    Attributes:
        identity: 用户唯一标识，决定 Store 命名空间。
    """

    identity: str


class ThreadOwnershipError(ValueError):
    """Thread 归属校验失败异常。"""


def run_state_to_snapshot(state: RunState) -> dict[str, Any]:
    """将 Run 状态转换为浏览器可读 Snapshot。

    Args:
        state: 当前 Run 状态。

    Returns:
        Run Snapshot 字典。
    """
    return {
        "runId": state.run_id,
        "threadId": state.thread_id,
        "agentId": state.agent_id,
        "status": state.status,
        "lastEventId": f"{state.run_id}:{state.last_event_id}",
        "eventCount": state.last_event_id,
        "createdAt": state.created_at,
        "updatedAt": state.updated_at,
        "error": state.error,
    }


class AgentRunManager:
    """管理 AG-UI Run 的启动、事件缓存、重放、恢复和取消。

    Args:
        graph: 已装配完成的 LangGraph Agent 图。
        config: 每次 AG-UI 运行共享的 LangGraph 配置。
        store: 可选 Run 存储；为空时使用进程级默认存储。
        langgraph_store: 可选 LangGraph 长期存储，用于运行前同步技能等准备工作。
    """

    def __init__(
        self,
        graph: CompiledStateGraph,
        config: dict[str, Any] | None = None,
        store: RunStore | None = None,
        agent_id: str = "agent",
        runtime_mode: str = "standard",
        backend_type: str | None = None,
        langgraph_store: Any | None = None,
    ) -> None:
        """初始化 Run 管理器。

        Args:
            graph: 已装配完成的 LangGraph Agent 图。
            config: 每次 AG-UI 运行共享的 LangGraph 配置。
            store: 可选 Run 存储。
            agent_id: 当前 Run 管理器绑定的智能体 ID。
            runtime_mode: 当前 Thread 固定的运行模式。
            backend_type: 当前智能体使用的执行后端。
            langgraph_store: 可选 LangGraph 长期存储，区别于 Run 存储。
        """
        self.graph = install_reasoning_text_split(graph)
        self.config = config or {}
        self.store = store or get_run_store()
        self.agent_id = agent_id
        self.runtime_mode = runtime_mode
        self.backend_type = backend_type or settings.BACKEND_TYPE
        self.langgraph_store = langgraph_store
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._watchers: dict[str, asyncio.Task[None]] = {}
        self._cleanup_task: asyncio.Task[None] | None = None
        self._start_cleanup_task()

    @staticmethod
    def _owner_user_id(payload: RunAgentInput) -> str:
        """从可信 AG-UI state 中提取 Run 所属用户。

        Args:
            payload: 已由路由层覆盖可信 state 的 AG-UI 输入。

        Returns:
            登录用户 ID 或 guest。
        """
        state = payload.state if isinstance(payload.state, dict) else {}
        return str(state.get("user_id") or "guest")

    @staticmethod
    def _thread_title(payload: RunAgentInput) -> str | None:
        """从 AG-UI 输入提取 Thread 标题。

        Args:
            payload: AG-UI 标准输入。

        Returns:
            首条用户消息文本；没有时返回 None。
        """
        for message in payload.messages:
            role = getattr(message, "role", None)
            normalized_role = getattr(role, "value", role)
            if normalized_role not in {"user", "human"}:
                continue
            content = getattr(message, "content", None)
            if isinstance(content, str) and content.strip():
                return content.strip()[:240]
        return None

    async def _ensure_thread(self, payload: RunAgentInput) -> ThreadState:
        """确保当前 Run 的 Thread 存在且属于同一用户。

        Args:
            payload: 已由路由层覆盖可信 state 的 AG-UI 输入。

        Returns:
            当前 Run 对应的 Thread 状态。

        Raises:
            ThreadOwnershipError: Thread 已存在但归属其他用户。
        """
        owner_user_id = self._owner_user_id(payload)
        existing = await self.store.get_thread(payload.thread_id)
        if existing is not None:
            if existing.owner_user_id != owner_user_id:
                raise ThreadOwnershipError("thread_id 不属于当前用户")
            if existing.agent_id != self.agent_id:
                raise ThreadOwnershipError("thread_id 已属于其他智能体")
            if existing.runtime_mode != self.runtime_mode:
                raise ThreadOwnershipError("thread_id 已绑定其他运行模式")
            title = self._thread_title(payload)
            if existing.title is None and title is not None:
                existing.title = title
                await self.store.save_thread(existing)
            return existing

        state = ThreadState(
            thread_id=payload.thread_id,
            owner_user_id=owner_user_id,
            agent_id=self.agent_id,
            runtime_mode=self.runtime_mode,
            title=self._thread_title(payload),
        )
        created = await self.store.create_thread(state)
        if created:
            return state
        existing = await self.store.get_thread(payload.thread_id)
        if (
            existing is None
            or existing.owner_user_id != owner_user_id
            or existing.agent_id != self.agent_id
            or existing.runtime_mode != self.runtime_mode
        ):
            raise ThreadOwnershipError("thread_id 不属于当前用户或运行模式不一致")
            raise ThreadOwnershipError("thread_id 不属于当前用户")
        return existing

    def _snapshot(self, state: RunState) -> dict[str, Any]:
        """将 Run 状态转换为浏览器可读 Snapshot。

        Args:
            state: 当前 Run 状态。

        Returns:
            Run Snapshot 字典。
        """
        return run_state_to_snapshot(state)

    def _start_cleanup_task(self) -> None:
        """在当前事件循环中启动过期清理任务。

        Args:
            无。

        Returns:
            无。
        """
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._cleanup_task = loop.create_task(self._cleanup_loop())

    async def _cleanup_loop(self) -> None:
        """周期性清理已过期 Run。

        Args:
            无。

        Returns:
            无。
        """
        interval = float(getattr(self.store, "cleanup_interval_seconds", 60))
        while True:
            await asyncio.sleep(interval)
            try:
                await self.store.prune_expired()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("清理过期 AG-UI Run 失败")

    async def _watch_cancellation(
        self,
        run_id: str,
        task: asyncio.Task[None],
    ) -> None:
        """监听数据库中的取消状态并取消本地执行任务。

        Args:
            run_id: Run ID。
            task: 当前 worker 中执行该 Run 的异步任务。

        Returns:
            无。
        """
        interval = float(getattr(self.store, "poll_interval_seconds", 0.5))
        try:
            while not task.done():
                state = await self.store.get_run(run_id)
                if state is None or state.status in {"cancelling", "cancelled"}:
                    task.cancel()
                    return
                await asyncio.sleep(interval)
        except asyncio.CancelledError:
            return

    def _run_config(self, user_id: str) -> dict[str, Any]:
        """构造带认证用户的 LangGraph 运行配置。

        Args:
            user_id: 当前用户 ID。

        Returns:
            合并了 langgraph_auth_user 的运行配置。
        """
        config = dict(self.config)
        config.setdefault("recursion_limit", settings.AGUI_RUN_RECURSION_LIMIT)
        configurable = dict(config.get("configurable") or {})
        configurable[LANGGRAPH_AUTH_USER_KEY] = AgentAuthUser(identity=user_id)
        config["configurable"] = configurable
        return config

    async def _prepare_langgraph_store(self, user_id: str) -> None:
        """运行前准备当前用户的技能目录与 LangGraph 长期存储。

        所有后端都先按用户物化有效技能（个人技能 + 已启用的共用技能），
        store 后端再把这些技能写进该用户的 Store 命名空间。

        Args:
            user_id: 当前用户 ID。
        """
        from deepclaw.web_backend.skills.service import skill_manager

        effective_skills = await skill_manager.materialize_skills(user_id)
        if self.backend_type != "store" or self.langgraph_store is None:
            return

        from deepclaw.agents.general.utils import sync_skills_store

        await sync_skills_store(effective_skills, self.langgraph_store, user_id)

    def _start_task(self, run_id: str, payload: RunAgentInput) -> asyncio.Task[None]:
        """启动 Run 后台执行任务和取消监听任务。

        Args:
            run_id: Run ID。
            payload: AG-UI 输入。

        Returns:
            已创建的异步任务。
        """
        task = asyncio.create_task(self._execute(run_id, payload))
        self._tasks[run_id] = task
        watcher = asyncio.create_task(self._watch_cancellation(run_id, task))
        self._watchers[run_id] = watcher

        def cleanup(_: asyncio.Task[None]) -> None:
            """清理任务引用。

            Args:
                _: 已结束的执行任务。

            Returns:
                无。
            """
            self._tasks.pop(run_id, None)
            watcher.cancel()
            self._watchers.pop(run_id, None)

        task.add_done_callback(cleanup)
        return task

    async def create(self, payload: RunAgentInput) -> dict[str, Any]:
        """幂等创建并异步启动一个新的 AG-UI Run。

        Args:
            payload: AG-UI 标准 RunAgentInput。

        Returns:
            新建或已存在 Run 的 Snapshot。

        Raises:
            ValueError: run_id 已存在但归属用户或 thread_id 不一致。
        """
        await self._ensure_thread(payload)
        owner_user_id = self._owner_user_id(payload)
        existing = await self.store.get_run(payload.run_id, user_id=owner_user_id)
        if existing is not None:
            if existing.agent_id != self.agent_id:
                raise ValueError("run_id 已存在且属于其他智能体")
            if existing.thread_id != payload.thread_id:
                raise ValueError("run_id 已存在且 thread_id 不一致")
            return self._snapshot(existing)

        state = RunState(
            run_id=payload.run_id,
            thread_id=payload.thread_id,
            input=payload,
            owner_user_id=owner_user_id,
            agent_id=self.agent_id,
        )
        created = await self.store.create_run(state)
        if not created:
            existing = await self.store.get_run(payload.run_id, user_id=owner_user_id)
            if existing is not None and existing.thread_id == payload.thread_id:
                return self._snapshot(existing)
            raise ValueError("run_id 已存在且不属于当前用户或 thread_id 不一致")
        self._start_task(state.run_id, payload)
        return self._snapshot(state)

    async def continue_run(
        self,
        run_id: str,
        payload: RunAgentInput,
        user_id: str | None = None,
    ) -> dict[str, Any]:
        """在同一 Run 资源下启动恢复或 Action 产生的后续执行。

        Args:
            run_id: 路径中的 Run ID。
            payload: 包含同一 thread_id 和顶层 resume[] 的 AG-UI 输入。
            user_id: 可选当前用户 ID，用于归属校验。

        Returns:
            更新后的 Run Snapshot。

        Raises:
            ValueError: Run 不存在、不属于当前用户、仍在运行或输入 ID 不匹配。
        """
        state = await self.store.get_run(run_id, user_id=user_id)
        if state is None:
            raise ValueError("Run 不存在")
        if state.agent_id != self.agent_id:
            raise ValueError("Run 所属智能体与当前管理器不一致")
        if self._owner_user_id(payload) != state.owner_user_id:
            raise ValueError("Run 所属用户与当前输入不一致")
        if state.status in {"queued", "running", "cancelling"}:
            raise ValueError("Run 仍在运行，不能重复提交恢复操作")
        if payload.run_id != run_id or payload.thread_id != state.thread_id:
            raise ValueError("run_id 或 thread_id 与当前 Run 不一致")
        restored_state = dict(payload.state or {})
        for key in ("chat_model_id", "chat_reasoning_effort"):
            restored_state.pop(key, None)
            if (saved_value := (state.input.state or {}).get(key)) is not None:
                restored_state[key] = saved_value
        payload = payload.model_copy(update={"state": restored_state})
        state.input = payload
        state.status = "queued"
        state.error = None
        state.updated_at = time.time()
        await self.store.save_run(state)
        self._start_task(run_id, payload)
        return self._snapshot(state)

    async def get_snapshot(self, run_id: str, user_id: str | None = None) -> dict[str, Any] | None:
        """读取指定 Run 的 Snapshot。

        Args:
            run_id: Run ID。
            user_id: 可选当前用户 ID，用于归属校验。

        Returns:
            Snapshot；Run 不存在或不属于当前用户时返回 None。
        """
        state = await self.store.get_run(run_id, user_id=user_id)
        return self._snapshot(state) if state else None

    async def get_input(self, run_id: str, user_id: str | None = None) -> RunAgentInput | None:
        """读取指定 Run 最近一次输入。

        Args:
            run_id: Run ID。
            user_id: 可选当前用户 ID，用于归属校验。

        Returns:
            最近一次 AG-UI 输入；Run 不存在或不属于当前用户时返回 None。
        """
        state = await self.store.get_run(run_id, user_id=user_id)
        return state.input if state else None

    async def get_thread(
        self,
        thread_id: str,
        user_id: str | None = None,
    ) -> ThreadState | None:
        """读取 Thread 状态，并在必要时从历史 Run 回填。

        Args:
            thread_id: Thread ID。
            user_id: 可选当前用户 ID，用于归属校验。

        Returns:
            Thread 状态；不存在或不属于当前用户时返回 None。
        """
        return await get_or_backfill_thread(
            self.store,
            thread_id,
            user_id=user_id,
        )

    async def list_threads(
        self,
        user_id: str,
        *,
        agent_id: str | None = None,
        limit: int = 100,
    ) -> list[ThreadState]:
        """列出当前用户的 Thread。

        Args:
            user_id: 当前用户 ID。
            agent_id: 可选智能体 ID，用于过滤。
            limit: 最大返回数量。

        Returns:
            按更新时间倒序排列的 Thread 列表。
        """
        return await self.store.list_threads(
            user_id,
            agent_id=agent_id,
            limit=limit,
        )

    async def list_thread_runs(
        self,
        thread_id: str,
        user_id: str | None = None,
        *,
        agent_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]] | None:
        """查询指定 Thread 下的 Run。

        Args:
            thread_id: Thread ID。
            user_id: 可选当前用户 ID，用于归属校验。
            agent_id: 可选智能体 ID，用于过滤。
            limit: 最大返回数量。

        Returns:
            Run Snapshot 列表；Thread 不存在或不属于当前用户时返回 None。
        """
        thread = await self.get_thread(thread_id, user_id=user_id)
        if thread is None:
            return None
        runs = await self.store.list_runs_by_thread(
            thread_id,
            user_id=user_id,
            agent_id=agent_id,
            limit=limit,
        )
        return [self._snapshot(run) for run in runs]

    async def delete_thread(
        self,
        thread_id: str,
        user_id: str | None = None,
    ) -> bool:
        """删除 Thread 及其 Run 记录。

        Args:
            thread_id: Thread ID。
            user_id: 可选当前用户 ID，用于归属校验。

        Returns:
            是否删除成功。
        """
        return await self.store.delete_thread(thread_id, user_id=user_id)

    async def cancel(self, run_id: str, user_id: str | None = None) -> dict[str, Any] | None:
        """请求取消指定 Run。

        Args:
            run_id: Run ID。
            user_id: 可选当前用户 ID，用于归属校验。

        Returns:
            更新后的 Snapshot；Run 不存在或不属于当前用户时返回 None。
        """
        state = await self.store.get_run(run_id, user_id=user_id)
        if state is None:
            return None
        if state.status not in {"queued", "running", "cancelling"}:
            return self._snapshot(state)

        state = await self.store.update_run_status(run_id, "cancelling")
        task = self._tasks.get(run_id)
        if task is not None and not task.done():
            task.cancel()
        return self._snapshot(state) if state else None

    async def events(self, run_id: str, after: int = 0, user_id: str | None = None):
        """订阅指定 Run 的 AG-UI SSE 事件，并支持从事件序号重放。

        Args:
            run_id: Run ID。
            after: 只返回大于该序号的事件。
            user_id: 可选当前用户 ID，用于归属校验。

        Yields:
            带有 SSE id 的 AG-UI 事件帧。
        """
        async for event_id, encoded in self.store.subscribe(
            run_id,
            after=after,
            user_id=user_id,
        ):
            yield f"id: {run_id}:{event_id}\n{encoded}"

    async def _truncate_before_user_message(
        self,
        thread_id: str,
        user_message_id: str,
    ) -> None:
        """重新生成前回退检查点，删除目标用户消息及其后的旧执行过程。

        Args:
            thread_id: 目标 Thread ID。
            user_message_id: 需要重新生成的用户消息 ID。
        """
        if not thread_id or not user_message_id:
            return
        if self.graph is None or not hasattr(self.graph, "aget_state"):
            return
        config = {"configurable": {"thread_id": thread_id}}
        try:
            snapshot = await self.graph.aget_state(config)
            messages = list((snapshot.values or {}).get("messages") or [])
            index = next(
                (
                    position
                    for position, message in enumerate(messages)
                    if getattr(message, "id", None) == user_message_id
                ),
                -1,
            )
            if index < 0:
                return
            await self.graph.aupdate_state(
                config,
                {"messages": Overwrite(messages[:index])},
            )
            logger.info(
                "重新生成已回退检查点 thread_id={} message_id={} kept_messages={}",
                thread_id,
                user_message_id,
                index,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "重新生成回退检查点失败 thread_id={} message_id={} error_type={}",
                thread_id,
                user_message_id,
                type(exc).__name__,
            )

    async def _execute(self, run_id: str, payload: RunAgentInput) -> None:
        """执行 LangGraphAgent 并将 AG-UI 事件写入存储。

        Args:
            run_id: Run ID。
            payload: 本轮 AG-UI 输入。
        """
        encoder = EventEncoder()
        run_started = time.monotonic()
        logger.info(
            "智能体运行开始 run_id={} thread_id={} agent_id={}",
            run_id,
            payload.thread_id,
            self.agent_id,
        )
        await self.store.update_run_status(run_id, "running")
        owner_user_id = self._owner_user_id(payload)
        await self._prepare_langgraph_store(owner_user_id)
        forwarded_props = dict(payload.forwarded_props or {})
        regenerate_user_message_id = forwarded_props.pop("regenerate_user_message_id", None)
        if forwarded_props != (payload.forwarded_props or {}):
            payload = payload.model_copy(update={"forwarded_props": forwarded_props})
        if (
            not payload.resume
            and isinstance(regenerate_user_message_id, str)
            and regenerate_user_message_id
        ):
            await self._truncate_before_user_message(
                payload.thread_id,
                regenerate_user_message_id,
            )
        agent = DeepClawLangGraphAgent(
            name="deepclaw-agent",
            graph=self.graph,
            config=self._run_config(owner_user_id),
            enable_legacy_on_interrupt_event=False,
            emit_interrupt_outcome=True,
            # 前端和渠道不消费原始 LangGraph 事件，关闭 RAW/raw_event 以降低流式传输体积。
            emit_raw_events=False,
            # 子代理内部工具事件不进入父消息列表；由后台任务浮层统一展示任务状态。
            subagent_visibility="hidden",
        )
        model_token = None
        structured_output_token = None
        started = time.monotonic()
        first_event_at: float | None = None
        try:
            state_input = dict(payload.state or {})
            model_id = state_input.pop("chat_model_id", None)
            effort = state_input.pop("chat_reasoning_effort", None)
            if model_id or effort:
                selected = await find_chat_model(model_id)
                if model_id and selected is None:
                    raise ValueError("所选模型已从目录移除，请重新选择模型。")
                if selected is not None:
                    model_token = RUN_CHAT_MODEL.set(get_chat_model(catalog_model=selected, reasoning_effort=effort))
                    structured_output_token = RUN_CHAT_STRUCTURED_OUTPUT_FORMAT.set(
                        selected.get("structured_output_format", "json_schema")
                    )
                payload = payload.model_copy(update={"state": state_input})
            queue: asyncio.Queue[Any | None] = asyncio.Queue(maxsize=STREAM_BATCH_SIZE * 2)
            stream_error: Exception | asyncio.CancelledError | None = None
            run_error: str | None = None
            async with asyncio.TaskGroup() as group:
                group.create_task(_write_stream_batches(self.store, run_id, queue))
                try:
                    async with aclosing(agent.run(payload)) as stream:
                        async for event in stream:
                            if first_event_at is None:
                                first_event_at = time.monotonic()
                                logger.info(
                                    "智能体首事件 run_id={} thread_id={} first_event_ms={:.2f}",
                                    run_id,
                                    payload.thread_id,
                                    (first_event_at - run_started) * 1000,
                                )
                            if event.type == EventType.RUN_ERROR:
                                run_error = event.message
                                error_code, readable_error = _classify_agent_error(run_error)
                                event = event.model_copy(update={
                                    "message": readable_error,
                                    "code": error_code,
                                })
                            await queue.put(event)
                except (Exception, asyncio.CancelledError) as exc:
                    stream_error = exc
                await queue.put(None)
            if stream_error is not None:
                raise stream_error
            if run_error is not None:
                error_code, readable_error = _classify_agent_error(run_error)
                logger.error(
                    "智能体运行失败 run_id={} thread_id={} agent_id={} code={} duration_ms={:.2f} error={} pools={}",
                    run_id,
                    payload.thread_id,
                    self.agent_id,
                    error_code,
                    (time.monotonic() - started) * 1000,
                    run_error,
                    postgres_pool_diagnostics(),
                )
                await self.store.update_run_status(run_id, "error", readable_error)
            else:
                await self.store.update_run_status(run_id, "finished")
                logger.info(
                    "智能体运行完成 run_id={} thread_id={} duration_ms={:.2f}",
                    run_id,
                    payload.thread_id,
                    (time.monotonic() - run_started) * 1000,
                )
        except asyncio.CancelledError:
            await self.store.append_event(
                run_id,
                encoder.encode(RunErrorEvent(message="运行已取消", code="RUN_CANCELLED")),
            )
            await self.store.update_run_status(run_id, "cancelled", "运行已取消")
        except Exception as exc:
            logger.opt(exception=exc).error(
                "智能体运行异常 run_id={} thread_id={} agent_id={} duration_ms={:.2f} error={} pools={}",
                run_id,
                payload.thread_id,
                self.agent_id,
                (time.monotonic() - started) * 1000,
                str(exc),
                postgres_pool_diagnostics(),
            )
            error_message = str(exc)
            await self.store.append_event(
                run_id,
                encoder.encode(RunErrorEvent(message=error_message, code="RUN_ERROR")),
            )
            await self.store.update_run_status(run_id, "error", error_message)
        finally:
            if model_token is not None:
                RUN_CHAT_MODEL.reset(model_token)
            if structured_output_token is not None:
                RUN_CHAT_STRUCTURED_OUTPUT_FORMAT.reset(structured_output_token)

    async def shutdown(self) -> None:
        """取消活动任务但不关闭共享 Run 存储。

        Args:
            无。

        Returns:
            无。
        """
        if self._cleanup_task is not None:
            self._cleanup_task.cancel()
            await asyncio.gather(self._cleanup_task, return_exceptions=True)
            self._cleanup_task = None

        watchers = list(self._watchers.values())
        for watcher in watchers:
            watcher.cancel()
        self._watchers.clear()

        tasks = list(self._tasks.values())
        for task in tasks:
            if not task.done():
                task.cancel()
        self._tasks.clear()

        pending_tasks = [*watchers, *tasks]
        if pending_tasks:
            await asyncio.gather(*pending_tasks, return_exceptions=True)

    async def close(self) -> None:
        """取消活动任务并释放 Run 存储资源。

        Args:
            无。

        Returns:
            无。
        """
        await self.shutdown()
        await self.store.close()
