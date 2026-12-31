from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from contextlib import aclosing, suppress
from copy import deepcopy
from typing import Any, Iterable, cast

from ag_ui.core import RunAgentInput
from ag_ui.encoder import EventEncoder
from anyio import CancelScope
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from starlette.types import Send

from deepclaw.middleware.context_compression import ContextCompressionMiddleware
from deepclaw.settings import settings
from deepclaw.utils import count_message_tokens
from deepclaw.web_backend.agent.run_manager import (
    AgentRunManager,
    ThreadOwnershipError,
    run_state_to_snapshot,
)
from deepclaw.web_backend.agent.run_store import RunStore, get_or_backfill_thread
from deepclaw.web_backend.auth.dependencies import CurrentActor, get_current_actor
from deepclaw.web_backend.common.agui_schemas import (
    AgUiRunRequest,
    ThreadDeleteResponse,
    ThreadListResponse,
    ThreadRunListResponse,
    ThreadSummaryResponse,
)


_SENSITIVE_HEADER_NAMES = {
    "authorization",
    "cookie",
    "proxy-authorization",
    "set-cookie",
    "x-api-key",
}

_MAX_SELECTED_SKILLS = 8
_SSE_HEARTBEAT_SECONDS = 10.0
_SSE_HEARTBEAT_FRAME = ": keepalive\n\n"


def get_agui_runs_path() -> str:
    """返回统一 AG-UI Runs 路径。

    Returns:
        固定为 ``/api/agui/runs``。
    """
    return "/api/agui/runs"


def get_agui_agents_path() -> str:
    """返回统一 AG-UI 智能体列表路径。

    Returns:
        固定为 ``/api/agui/agents``。
    """
    return "/api/agui/agents"


def get_channel_agent_api_url(
    *,
    explicit_url: str | None = None,
    host: str = "127.0.0.1",
    port: int | None = None,
) -> str:
    """解析渠道调用的 Agent Runs 完整 URL。

    Args:
        explicit_url: 可选完整覆盖 URL；非空时直接使用。
        host: 自动拼接时使用的主机名。
        port: 自动拼接时使用的端口；为空时取 settings.PORT。

    Returns:
        渠道可调用的 Agent Runs URL。
    """
    if explicit_url:
        return explicit_url
    resolved_port = settings.PORT if port is None else port
    return f"http://{host}:{resolved_port}{get_agui_runs_path()}"


def get_runtime_api_config(agent_config: dict[str, Any] | None = None) -> dict[str, Any]:
    """构造前端 runtime-config 响应体。

    Args:
        agent_config: 可选的全局智能体配置快照。

    Returns:
        包含统一 AG-UI 路径和必要运行配置的字典。
    """
    configuration: dict[str, Any] = {
        "agui_runs_path": get_agui_runs_path(),
        "agents_path": get_agui_agents_path(),
    }
    if agent_config is not None:
        configuration["agent_config"] = agent_config
    return configuration


runtime_router = APIRouter(tags=["runtime"])


@runtime_router.get(
    "/api/runtime-config",
    summary="获取前端运行时配置",
    description="返回前端需要使用的统一 AG-UI Runs 与智能体列表路径。",
    dependencies=[Depends(get_current_actor)],
)
async def runtime_config() -> dict[str, Any]:
    """返回前端运行时 AG-UI 路径和智能体默认配置。"""
    from deepclaw.web_backend.agent_config_store import get_agent_config_store

    agent_config = await get_agent_config_store().load()
    return get_runtime_api_config(agent_config)


def _event_cursor(run_id: str, value: str | None) -> int:
    """解析 AG-UI Run 的 Last-Event-ID。

    Args:
        run_id: 当前 Run ID。
        value: `Last-Event-ID` 或查询参数中的游标。

    Returns:
        事件序号；格式不合法时返回 0。
    """
    if not value:
        return 0
    prefix = f"{run_id}:"
    raw = value[len(prefix) :] if value.startswith(prefix) else value
    try:
        return max(0, int(raw))
    except ValueError:
        return 0


def _actor_user_id(actor: CurrentActor) -> str:
    """解析服务端可信用户 ID。

    Args:
        actor: 当前鉴权主体。

    Returns:
        登录用户 ID 或固定游客 ID。
    """
    if actor.is_guest or not actor.user_id:
        return "guest"
    return actor.user_id


def _trusted_state(
    payload: RunAgentInput,
    request: Request,
    actor: CurrentActor,
    allowed_keys: Iterable[str],
) -> dict[str, Any]:
    """构造 AG-UI 运行状态，覆盖客户端不可伪造的身份字段。

    Args:
        payload: 客户端提交的 AG-UI 输入。
        request: 当前 HTTP 请求，用于提取请求头。
        actor: 当前鉴权主体。
        allowed_keys: 允许从客户端 state 传入的运行参数。

    Returns:
        经过服务端信任边界处理后的 LangGraph state。
    """
    source = payload.state if isinstance(payload.state, dict) else {}
    state = {key: source[key] for key in allowed_keys if key in source}
    state["user_id"] = _actor_user_id(actor)
    state["header_info"] = {
        key: value
        for key, value in request.headers.items()
        if key.lower() not in _SENSITIVE_HEADER_NAMES
    }
    return state


def _normalize_selected_skills(raw: Any) -> list[str]:
    """规范化客户端提交的技能名称列表。

    Args:
        raw: 客户端 state 中的 selected_skills 原始值。

    Returns:
        去重并保持顺序的技能名称列表。

    Raises:
        HTTPException: 类型非法、包含空名称或数量超过上限时返回 422。
    """
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise HTTPException(status_code=422, detail="selected_skills 必须是字符串列表")
    names: list[str] = []
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            raise HTTPException(
                status_code=422,
                detail="selected_skills 必须是非空字符串列表",
            )
        normalized = item.strip()
        if normalized not in names:
            names.append(normalized)
    if len(names) > _MAX_SELECTED_SKILLS:
        raise HTTPException(
            status_code=422,
            detail=f"单轮最多选择 {_MAX_SELECTED_SKILLS} 个技能",
        )
    return names


async def _validate_selected_skills(names: list[str], user_id: str) -> None:
    """校验选中技能对当前用户可见且处于启用状态。

    Args:
        names: 已规范化的技能名称列表。
        user_id: 当前用户标识。

    Raises:
        HTTPException: 存在不可用技能时返回 422。
    """
    if not names:
        return
    from deepclaw.web_backend.skills.service import skill_manager

    response = await skill_manager.list_skills(user_id=user_id)
    available: set[str] = set()
    for record in reversed(response.items):
        if record.enabled:
            available.add(record.skill_name)
    unavailable = [name for name in names if name not in available]
    if unavailable:
        raise HTTPException(
            status_code=422,
            detail=f"技能不存在、已停用或无权使用：{', '.join(unavailable)}",
        )


async def _with_trusted_state(
    payload: RunAgentInput,
    request: Request,
    actor: CurrentActor,
    allowed_keys: Iterable[str],
) -> RunAgentInput:
    """返回带有可信服务端 state 的 AG-UI 输入副本。

    Args:
        payload: 原始 AG-UI 输入。
        request: 当前 HTTP 请求。
        actor: 当前鉴权主体。
        allowed_keys: 允许的客户端运行参数字段。

    Returns:
        更新后的 AG-UI 输入。
    """
    allowed = list(allowed_keys)
    state = _trusted_state(payload, request, actor, allowed)
    if "selected_skills" in allowed:
        source = payload.state if isinstance(payload.state, dict) else {}
        selected_skills = _normalize_selected_skills(source.get("selected_skills"))
        await _validate_selected_skills(selected_skills, _actor_user_id(actor))
        state["selected_skills"] = selected_skills
    model_id = getattr(payload, "model_id", None)
    if model_id:
        state["chat_model_id"] = model_id
    effort = getattr(payload, "reasoning_effort", None)
    if effort:
        state["chat_reasoning_effort"] = effort
    return payload.model_copy(update={"state": state})


async def list_agui_threads(
    store: RunStore,
    actor: CurrentActor,
    *,
    agent_id: str | None = None,
    limit: int,
) -> ThreadListResponse:
    """查询当前用户的 Thread 列表。

    Args:
        store: 当前域使用的 Run/Thread 存储。
        actor: 当前鉴权主体。
        agent_id: 可选智能体 ID，用于过滤。
        limit: 最大返回数量。

    Returns:
        当前用户的 Thread 列表。
    """
    threads = await store.list_threads(
        _actor_user_id(actor),
        agent_id=agent_id,
        limit=limit,
    )
    items = [
        ThreadSummaryResponse(
            thread_id=thread.thread_id,
            agent_id=thread.agent_id,
            runtime_mode=thread.runtime_mode,
            title=thread.title,
            created_at=thread.created_at,
            updated_at=thread.updated_at,
        )
        for thread in threads
    ]
    return ThreadListResponse(items=items, total=len(items))


async def list_agui_thread_runs(
    store: RunStore,
    thread_id: str,
    actor: CurrentActor,
    *,
    limit: int,
) -> ThreadRunListResponse:
    """查询指定 Thread 下的 Run。

    Args:
        store: 当前域使用的 Run/Thread 存储。
        thread_id: Thread ID。
        actor: 当前鉴权主体。
        limit: 最大返回数量。

    Returns:
        Thread 下的 Run 列表。

    Raises:
        HTTPException: Thread 不存在或无权访问时返回 404。
    """
    user_id = _actor_user_id(actor)
    thread = await get_or_backfill_thread(
        store,
        thread_id,
        user_id=user_id,
    )
    if thread is None:
        raise HTTPException(status_code=404, detail="Thread 不存在")
    runs = await store.list_runs_by_thread(
        thread_id,
        user_id=user_id,
        agent_id=thread.agent_id,
        limit=limit,
    )
    items = [run_state_to_snapshot(run) for run in runs]
    return ThreadRunListResponse(thread_id=thread_id, items=items, total=len(items))


async def _collect_message_created_at(
    graph: Any,
    config: dict[str, Any],
) -> dict[str, str]:
    """从 checkpoint 历史推导每条消息第一次出现的创建时间。

    LangGraph 会在每个 super-step 生成一个 checkpoint，并把创建时间写在
    `checkpoint["ts"]` 上（即 `StateSnapshot.created_at`）；消息对象本身没有
    时间字段。这里按时间从新到旧遍历历史，用同一 message_id 覆盖写入，最终
    保留的就是该消息第一次出现的那一步时间。

    只依赖 LangGraph 的图对象与运行配置，不依赖任何 Agent 抽象。

    Args:
        graph: 已编译且带 checkpointer 的 LangGraph 图。
        config: 指向目标 Thread 的 LangGraph 运行配置。

    Returns:
        message_id 到该消息创建时间（UTC ISO8601 字符串）的映射。
    """
    created_at: dict[str, str] = {}
    async for snapshot in graph.aget_state_history(config):
        snapshot_created_at = snapshot.created_at
        if not snapshot_created_at:
            continue
        values = snapshot.values if isinstance(snapshot.values, dict) else {}
        for message in values.get("messages") or []:
            message_id = getattr(message, "id", None)
            if isinstance(message_id, str):
                created_at[message_id] = snapshot_created_at
    return created_at


async def get_agui_thread_state(
    store: RunStore,
    graph: Any,
    thread_id: str,
    actor: CurrentActor,
) -> dict[str, Any]:
    """读取指定 Thread 的图状态。

    Args:
        store: 当前域使用的 Run/Thread 存储。
        graph: 当前域使用的 LangGraph 图。
        thread_id: Thread ID。
        actor: 当前鉴权主体。

    Returns:
        Thread 的完整图状态。

    Raises:
        HTTPException: Thread 或状态不存在时返回 404。
    """
    thread = await get_or_backfill_thread(
        store,
        thread_id,
        user_id=_actor_user_id(actor),
    )
    if thread is None:
        raise HTTPException(status_code=404, detail="Thread 不存在")

    config = {"configurable": {"thread_id": thread_id}}
    state_snapshot = await graph.aget_state(config)
    final_state = deepcopy(state_snapshot.values)
    messages = final_state.get("messages")
    if not messages:
        raise HTTPException(status_code=404, detail="Thread 状态不存在")
    final_state["message_created_at"] = await _collect_message_created_at(
        graph,
        config,
    )
    final_state["runtime_mode"] = thread.runtime_mode
    title = getattr(messages[0], "content", None)
    if isinstance(title, str):
        final_state["title"] = title
    return final_state


async def compact_agui_thread(
    store: RunStore,
    graph: Any,
    thread_id: str,
    actor: CurrentActor,
    model: Any,
) -> dict[str, Any]:
    """强制压缩指定 Thread 的上下文并写回检查点。

    Args:
        store: 当前使用的 Run/Thread 存储。
        graph: 当前使用的 LangGraph 图。
        thread_id: 需要压缩的 Thread ID。
        actor: 当前鉴权主体。
        model: 用于生成摘要的聊天模型。
    """
    thread = await get_or_backfill_thread(
        store,
        thread_id,
        user_id=_actor_user_id(actor),
    )
    if thread is None:
        raise HTTPException(status_code=404, detail="Thread 不存在")

    config = {"configurable": {"thread_id": thread_id}}
    state_snapshot = await graph.aget_state(config)
    messages = list((state_snapshot.values or {}).get("messages") or [])
    if not messages:
        raise HTTPException(status_code=404, detail="Thread 状态不存在")

    middleware = ContextCompressionMiddleware(
        model=model,
        trigger=("fraction", 0.8),
        token_counter=count_message_tokens,
    )
    result = await middleware.acompact_messages(messages)
    if result is None:
        tokens = count_message_tokens(messages)
        return {
            "compacted": False,
            "before_tokens": tokens,
            "after_tokens": tokens,
        }

    update, before_tokens, after_tokens = result
    await graph.aupdate_state(config, update)
    return {
        "compacted": True,
        "before_tokens": before_tokens,
        "after_tokens": after_tokens,
    }


async def delete_agui_thread(
    store: RunStore,
    checkpointer: Any | None,
    thread_id: str,
    actor: CurrentActor,
) -> ThreadDeleteResponse:
    """删除 Thread 的 checkpoint、Run 和事件记录。

    Args:
        store: 当前域使用的 Run/Thread 存储。
        checkpointer: LangGraph 检查点存储。
        thread_id: Thread ID。
        actor: 当前鉴权主体。

    Returns:
        Thread 删除结果。

    Raises:
        HTTPException: Thread 不存在、无权访问或删除失败时返回错误。
    """
    user_id = _actor_user_id(actor)
    thread = await get_or_backfill_thread(store, thread_id, user_id=user_id)
    if thread is None:
        raise HTTPException(status_code=404, detail="Thread 不存在")

    if checkpointer is not None:
        try:
            await checkpointer.adelete_thread(thread_id)
        except Exception as exc:
            raise HTTPException(status_code=500, detail="删除 Thread 状态失败") from exc

    deleted = await store.delete_thread(thread_id, user_id=user_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Thread 不存在")
    return ThreadDeleteResponse(thread_id=thread_id, deleted=True)


async def create_agui_run(
    manager: AgentRunManager,
    payload: RunAgentInput,
    request: Request,
    actor: CurrentActor,
    allowed_state_keys: Iterable[str],
) -> dict[str, Any]:
    """创建 AG-UI Run。

    Args:
        manager: 当前域使用的 Run 管理器。
        payload: 客户端提交的 AG-UI 输入。
        request: 当前 HTTP 请求。
        actor: 当前鉴权主体。
        allowed_state_keys: 允许从客户端 state 传入的字段。

    Returns:
        Run Snapshot。

    Raises:
        HTTPException: Run ID 冲突时返回 409。
    """
    try:
        trusted_payload = await _with_trusted_state(
            payload, request, actor, allowed_state_keys
        )
        return await manager.create(trusted_payload)
    except ThreadOwnershipError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


async def get_agui_run_snapshot_from_store(
    store: RunStore,
    run_id: str,
    actor: CurrentActor,
) -> dict[str, Any]:
    """从 RunStore 读取 AG-UI Run Snapshot。

    Args:
        store: AG-UI Run 存储。
        run_id: Run ID。
        actor: 当前鉴权主体。

    Returns:
        Run Snapshot。

    Raises:
        HTTPException: Run 不存在时返回 404。
    """
    state = await store.get_run(run_id, user_id=_actor_user_id(actor))
    if state is None:
        raise HTTPException(status_code=404, detail="Run 不存在")
    return run_state_to_snapshot(state)


class _RunEventStreamResponse(StreamingResponse):
    """在客户端断开时取消订阅并等待数据库连接清理。"""

    async def stream_response(self, send: Send) -> None:
        """隔离外层 AnyIO 重复取消，并显式关闭 SSE 生成器。

        Args:
            send: ASGI 响应发送函数。
        """
        frames = cast(AsyncGenerator[str, None], self.body_iterator)
        task = asyncio.create_task(super().stream_response(send))
        try:
            await asyncio.shield(task)
        finally:
            # 将外层重复取消转换成一次取消，让 asyncpg 完成回滚或关闭。
            with CancelScope(shield=True):
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                await frames.aclose()


async def stream_agui_run_events_from_store(
    store: RunStore,
    run_id: str,
    request: Request,
    after: str | None,
    actor: CurrentActor,
) -> StreamingResponse:
    """从 RunStore 构建 AG-UI Run 的 SSE 事件流。

    Args:
        store: AG-UI Run 存储。
        run_id: Run ID。
        request: 当前 HTTP 请求。
        after: 查询参数中的事件游标。
        actor: 当前鉴权主体。

    Returns:
        SSE StreamingResponse。
    """
    user_id = _actor_user_id(actor)
    state = await store.get_run(run_id, user_id=user_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Run 不存在")
    cursor = _event_cursor(run_id, request.headers.get("last-event-id") or after)
    return _RunEventStreamResponse(
        _store_event_frames(
            store,
            run_id,
            after=cursor,
            user_id=user_id,
        ),
        media_type=EventEncoder().get_content_type(),
        # no-transform 告知 Next dev compression 等代理不要压缩/缓冲 SSE 分片；
        # X-Accel-Buffering: no 关闭 Nginx/OpenResty 的代理缓冲。
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


async def _store_event_frames(
    store: RunStore,
    run_id: str,
    *,
    after: int,
    user_id: str,
    heartbeat_seconds: float = _SSE_HEARTBEAT_SECONDS,
) -> AsyncGenerator[str, None]:
    """将 RunStore 事件转换为带 SSE id 的帧。

    Args:
        store: AG-UI Run 存储。
        run_id: Run ID。
        after: 只返回大于该序号的事件。
        user_id: 当前用户 ID。
        heartbeat_seconds: 无事件时发送 SSE 心跳的间隔秒数。

    Yields:
        带 SSE id 的事件帧或 SSE 心跳注释。
    """
    if heartbeat_seconds <= 0:
        raise ValueError("heartbeat_seconds must be positive")
    async with aclosing(store.subscribe(
        run_id,
        after=after,
        user_id=user_id,
    )) as events:
        iterator = events.__aiter__()
        pending: asyncio.Future[tuple[int, str]] | None = None
        try:
            while True:
                if pending is None:
                    pending = asyncio.ensure_future(anext(iterator))
                done, _ = await asyncio.wait(
                    {pending},
                    timeout=heartbeat_seconds,
                )
                if not done:
                    # 代理常把长时间无字节的 SSE 当作空闲连接断开；
                    # 心跳注释没有 data 行，不会改变 Last-Event-ID 或 AG-UI 状态。
                    yield _SSE_HEARTBEAT_FRAME
                    continue
                completed = pending
                pending = None
                try:
                    event_id, frame = completed.result()
                except StopAsyncIteration:
                    break
                yield f"id: {run_id}:{event_id}\n{frame}"
        finally:
            if pending is not None:
                if not pending.done():
                    pending.cancel()
                with suppress(asyncio.CancelledError, StopAsyncIteration):
                    await pending


async def resume_agui_run(
    manager: AgentRunManager,
    run_id: str,
    payload: AgUiRunRequest,
    request: Request,
    actor: CurrentActor,
    allowed_state_keys: Iterable[str],
) -> dict[str, Any]:
    """恢复 AG-UI Run。

    Args:
        manager: 当前域使用的 Run 管理器。
        run_id: Run ID。
        payload: 客户端提交的 AG-UI 输入。
        request: 当前 HTTP 请求。
        actor: 当前鉴权主体。
        allowed_state_keys: 允许从客户端 state 传入的字段。

    Returns:
        Run Snapshot。
    """
    try:
        trusted_payload = await _with_trusted_state(
            payload, request, actor, allowed_state_keys
        )
        return await manager.continue_run(
            run_id,
            trusted_payload,
            user_id=_actor_user_id(actor),
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


async def cancel_agui_run_from_store(
    store: RunStore,
    run_id: str,
    actor: CurrentActor,
) -> dict[str, Any]:
    """从 RunStore 请求取消 AG-UI Run。

    Args:
        store: AG-UI Run 存储。
        run_id: Run ID。
        actor: 当前鉴权主体。

    Returns:
        取消后的 Run Snapshot。

    Raises:
        HTTPException: Run 不存在时返回 404。
    """
    user_id = _actor_user_id(actor)
    state = await store.get_run(run_id, user_id=user_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Run 不存在")
    if state.status in {"queued", "running", "cancelling"}:
        state = await store.update_run_status(run_id, "cancelling")
    if state is None:
        raise HTTPException(status_code=404, detail="Run 不存在")
    return run_state_to_snapshot(state)
