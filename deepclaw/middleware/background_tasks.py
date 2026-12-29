"""将任意普通工具按模型选择切换到后台执行的 LangChain 中间件。"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
import json
from typing import Any

from langchain.agents.middleware import (
    AgentMiddleware,
    ModelRequest,
    ToolCallRequest,
    hook_config,
)
from langchain.tools import ToolRuntime, tool
from langchain_core.callbacks import AsyncCallbackManager
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.runnables.config import var_child_runnable_config
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_function
from langgraph.runtime import Runtime
from loguru import logger

from deepclaw.background_tasks.models import (
    BackgroundTaskRecord,
    BackgroundTaskStatus,
    clip_text,
)
from deepclaw.background_tasks.notifications import (
    build_background_task_event,
    build_background_task_notification,
    tool_result_to_outcome,
)
from deepclaw.background_tasks.runtime import (
    BackgroundTaskExecution,
    BackgroundTaskOutcome,
    BackgroundTaskScheduler,
)
from deepclaw.settings import settings


EXECUTION_MODE_FIELD = "execution_mode"
EXECUTION_MODE_SYNC = "sync"
EXECUTION_MODE_ASYNC = "async"
BACKGROUND_TASK_CONTROL_TOOL_NAMES = frozenset(
    {
        "check_background_task",
        "cancel_background_task",
        "list_background_tasks",
    }
)
DEFAULT_SYNC_ONLY_TOOL_NAMES = frozenset(
    {
        "ask_user",
        "get_weather",
        "tool_search",
        *BACKGROUND_TASK_CONTROL_TOOL_NAMES,
    }
)
ALREADY_ASYNC_TOOL_PREFIXES = ("device_",)
BACKGROUND_TASK_WAIT_POLL_SECONDS = 0.25


def _default_runtime_provider() -> BackgroundTaskScheduler:
    """延迟获取进程级后台任务运行器。

    Args:
        无。
    """
    from deepclaw.web_backend.background_tasks.runtime import (
        get_background_task_runtime,
    )

    return get_background_task_runtime()


def _config_value(config: dict[str, Any] | None, key: str) -> Any:
    """从 LangGraph 配置中读取 configurable 字段。

    Args:
        config: RunnableConfig 字典。
        key: configurable 字段名。
    """
    if not isinstance(config, dict):
        return None
    configurable = config.get("configurable")
    if not isinstance(configurable, dict):
        return None
    return configurable.get(key)


def _extract_user_id(value: Any) -> str | None:
    """从 LangGraph 认证对象、字典或字符串中提取用户 ID。

    Args:
        value: 认证用户对象。
    """
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, dict):
        identity = value.get("identity") or value.get("user_id")
        return str(identity).strip() if identity else None
    identity = getattr(value, "identity", None)
    return str(identity).strip() if identity else None


def _resolve_runtime_context(
    runtime: Any,
    *,
    state: Any = None,
) -> tuple[str | None, str | None]:
    """解析当前工具或模型运行所属的 Thread 与用户。

    Args:
        runtime: LangGraph Runtime 或 ToolRuntime。
        state: 可选的 LangGraph state 快照。
    """
    execution_info = getattr(runtime, "execution_info", None)
    thread_id = getattr(execution_info, "thread_id", None)
    config = getattr(runtime, "config", None)
    if not thread_id:
        thread_id = _config_value(config, "thread_id")
    if not thread_id:
        metadata = config.get("metadata") if isinstance(config, dict) else None
        if isinstance(metadata, dict):
            thread_id = metadata.get("thread_id")
    resolved_thread = str(thread_id) if thread_id else None

    user_id = None
    runtime_state = state if state is not None else getattr(runtime, "state", None)
    if isinstance(runtime_state, dict):
        raw_user_id = runtime_state.get("user_id")
        if raw_user_id:
            user_id = str(raw_user_id)
    if not user_id:
        user_id = _extract_user_id(_config_value(config, "langgraph_auth_user"))
    if not user_id:
        server_info = getattr(runtime, "server_info", None)
        user = getattr(server_info, "user", None)
        user_id = _extract_user_id(user)
    return resolved_thread, user_id


def _model_finished_without_tools(state: Any) -> bool:
    """判断最近一次模型响应是否尝试结束当前回合。

    Args:
        state: 当前 Agent state。
    """
    messages = (
        state.get("messages")
        if isinstance(state, dict)
        else getattr(state, "messages", None)
    )
    if not isinstance(messages, (list, tuple)):
        return False
    for message in reversed(messages):
        if isinstance(message, AIMessage):
            return not bool(getattr(message, "tool_calls", None))
    return False


def _derive_task_display(
    tool_name: str,
    arguments: dict[str, Any],
) -> tuple[str, str, dict[str, Any]]:
    """根据工具名和参数生成任务列表所需展示信息。

    Args:
        tool_name: 工具名称。
        arguments: 去掉执行模式后的工具参数。
    """
    if tool_name == "task":
        subagent_type = str(arguments.get("subagent_type") or "general-purpose").strip()
        description = arguments.get("description")
        title = (
            clip_text(str(description), 160)
            if isinstance(description, str)
            else None
        ) or f"子智能体任务（{subagent_type}）"
        return subagent_type, title, {"subagent_type": subagent_type}

    candidates = (
        "description",
        "query",
        "prompt",
        "path",
        "file_path",
        "name",
        "command",
        "sql",
    )
    title = None
    for key in candidates:
        value = arguments.get(key)
        if isinstance(value, str) and value.strip():
            title = clip_text(value, 160)
            break
    return tool_name, title or f"后台执行 {tool_name}", {}


@contextmanager
def _detached_langchain_callbacks() -> Iterator[None]:
    """临时剥离父图的 LangChain 回调上下文，避免后台任务事件串入父 AG-UI 流。

    Args:
        无。
    """
    token = var_child_runnable_config.set(None)
    try:
        yield
    finally:
        var_child_runnable_config.reset(token)


async def _emit_background_task_tool_result(
    callbacks: Any,
    *,
    tool_name: str,
    tool_call: dict[str, Any],
    result: ToolMessage,
) -> None:
    """把后台任务启动结果回传父图回调，让父 AG-UI 流立即发出 TOOL_CALL_RESULT。

    Args:
        callbacks: 父图运行配置中的回调管理器。
        tool_name: 工具名称。
        tool_call: 当前工具调用载荷。
        result: 立即返回给父图的 ToolMessage。
    """
    if callbacks is None:
        return
    try:
        manager = AsyncCallbackManager.configure(callbacks, None, None)
        raw_args = tool_call.get("args")
        args = dict(raw_args) if isinstance(raw_args, dict) else {}
        tool_call_id = str(tool_call.get("id") or "")
        run_manager = await manager.on_tool_start(
            {"name": tool_name, "description": ""},
            json.dumps(args, ensure_ascii=False),
            name=tool_name,
            inputs=args,
            tool_call_id=tool_call_id,
        )
        await run_manager.on_tool_end(
            result,
            name=tool_name,
            tool_call_id=tool_call_id,
        )
    except Exception as exc:  # noqa: BLE001
        logger.debug(
            "后台任务启动结果回传父回调失败: tool={} error={}",
            tool_name,
            exc,
        )


class BackgroundTaskMiddleware(AgentMiddleware):
    """给所有可后台工具增加 execution_mode，并把异步调用交给运行器。"""

    def __init__(
        self,
        *,
        runtime_provider: Callable[[], BackgroundTaskScheduler] | None = None,
        sync_only_tools: frozenset[str] | None = None,
    ) -> None:
        """创建后台任务中间件。

        Args:
            runtime_provider: 后台任务调度器提供函数，供测试注入。
            sync_only_tools: 额外禁止异步化的工具名称集合。
        """
        super().__init__()
        self._runtime_provider = runtime_provider or _default_runtime_provider
        self._sync_only_tools = DEFAULT_SYNC_ONLY_TOOL_NAMES | (
            sync_only_tools if sync_only_tools is not None else frozenset()
        )
        self._augmented_tool_names: set[str] = set()
        self.tools = self._build_control_tools()

    def _is_eligible_tool(self, tool_name: str) -> bool:
        """判断工具是否允许由模型选择异步执行。

        Args:
            tool_name: 工具名称。
        """
        if not tool_name:
            return False
        if tool_name in self._sync_only_tools:
            return False
        if tool_name in BACKGROUND_TASK_CONTROL_TOOL_NAMES:
            return False
        if tool_name.startswith(ALREADY_ASYNC_TOOL_PREFIXES):
            return False
        return True

    @staticmethod
    def _default_mode(tool_name: str) -> str:
        """返回工具未显式传入 execution_mode 时的默认模式。

        Args:
            tool_name: 工具名称。
        """
        return EXECUTION_MODE_ASYNC if tool_name == "task" else EXECUTION_MODE_SYNC

    def _augment_tool_schema(self, tool_item: Any) -> Any:
        """为 BaseTool 的模型可见 schema 增加可选 execution_mode 参数。

        Args:
            tool_item: 模型请求中的 BaseTool 或 provider 内置工具字典。
        """
        if not isinstance(tool_item, BaseTool):
            return tool_item
        if not self._is_eligible_tool(tool_item.name):
            return tool_item
        try:
            schema = convert_to_openai_function(tool_item)
        except Exception as exc:  # noqa: BLE001
            logger.debug("跳过无法转换工具 schema 的后台化: {} ({})", tool_item.name, exc)
            return tool_item
        if not isinstance(schema, dict):
            return tool_item
        parameters = schema.get("parameters")
        if parameters is None:
            parameters = {"type": "object", "properties": {}}
            schema["parameters"] = parameters
        if not isinstance(parameters, dict):
            return tool_item
        properties = parameters.setdefault("properties", {})
        if not isinstance(properties, dict):
            return tool_item
        if EXECUTION_MODE_FIELD in properties:
            logger.debug("工具 {} 自己声明了 execution_mode，跳过后台化注入", tool_item.name)
            return tool_item
        default_mode = self._default_mode(tool_item.name)
        description = (
            "是否在后台执行。sync 立即等待结果；async 立即返回 task_id，完成后通过通知注入。"
            if default_mode == EXECUTION_MODE_SYNC
            else "子智能体任务是否在后台执行。默认 async；需要立即拿到结果时设为 sync。"
        )
        properties[EXECUTION_MODE_FIELD] = {
            "type": "string",
            "enum": [EXECUTION_MODE_SYNC, EXECUTION_MODE_ASYNC],
            "default": default_mode,
            "description": description,
        }
        self._augmented_tool_names.add(tool_item.name)
        return schema

    def _override_model_request(self, request: ModelRequest) -> ModelRequest:
        """替换模型请求中的工具 schema，同时保留执行层真实工具对象。

        Args:
            request: 当前模型请求。
        """
        tools = [self._augment_tool_schema(item) for item in (request.tools or [])]
        return request.override(tools=tools)

    def wrap_model_call(self, request: ModelRequest, handler):
        """同步模型调用路径中的工具 schema 增强。

        Args:
            request: 当前模型请求。
            handler: 后续模型调用处理器。
        """
        return handler(self._override_model_request(request))

    async def awrap_model_call(self, request: ModelRequest, handler):
        """异步模型调用路径中的工具 schema 增强。

        Args:
            request: 当前模型请求。
            handler: 后续模型调用处理器。
        """
        return await handler(self._override_model_request(request))

    def _sync_request(self, request: ToolCallRequest) -> ToolCallRequest:
        """移除内部控制参数后返回同步执行请求。

        Args:
            request: 当前工具调用请求。
        """
        raw_args = request.tool_call.get("args")
        if not isinstance(raw_args, dict) or EXECUTION_MODE_FIELD not in raw_args:
            return request
        args = dict(raw_args)
        args.pop(EXECUTION_MODE_FIELD, None)
        return replace(
            request,
            tool_call={**request.tool_call, "args": args},
        )

    def wrap_tool_call(self, request: ToolCallRequest, handler):
        """同步执行路径回退为普通同步调用，后台执行只在异步图运行时启用。

        Args:
            request: 当前工具调用请求。
            handler: 内层中间件与真实工具执行入口。
        """
        return handler(self._sync_request(request))

    async def awrap_tool_call(self, request: ToolCallRequest, handler):
        """拦截 execution_mode=async 的调用，立即返回后台任务句柄。

        Args:
            request: 当前工具调用请求。
            handler: 内层中间件与真实工具执行入口。
        """
        tool_name = str(request.tool_call.get("name") or "")
        if tool_name not in self._augmented_tool_names:
            return await handler(request)

        raw_args = request.tool_call.get("args")
        args = dict(raw_args) if isinstance(raw_args, dict) else {}
        mode = args.get(EXECUTION_MODE_FIELD, self._default_mode(tool_name))
        if mode != EXECUTION_MODE_ASYNC:
            return await handler(self._sync_request(request))

        runtime_template = request.runtime
        if not isinstance(runtime_template, ToolRuntime):
            return await handler(self._sync_request(request))
        parent_thread_id, owner_user_id = _resolve_runtime_context(
            runtime_template,
            state=request.state,
        )
        if not parent_thread_id or not owner_user_id:
            logger.warning(
                "后台任务缺少 thread_id 或 user_id，回退同步执行: tool={} thread={} user={}",
                tool_name,
                parent_thread_id,
                owner_user_id,
            )
            return await handler(self._sync_request(request))

        args.pop(EXECUTION_MODE_FIELD, None)
        tool_call = {**request.tool_call, "args": args}
        state_snapshot = dict(request.state) if isinstance(request.state, dict) else request.state
        agent_name, title, metadata = _derive_task_display(tool_name, args)

        # ToolNode 的 execute 闭包捕获的是 ToolRuntime.config 这个字典对象；
        # 只在副本里删除 callbacks 无法阻止后台模型调用把事件推回父 AG-UI 流，
        # 因此需要就地剥离该次工具调用配置里的 callbacks。
        runtime_config = runtime_template.config
        parent_callbacks = (
            runtime_config.get("callbacks")
            if isinstance(runtime_config, dict)
            else None
        )
        if isinstance(runtime_config, dict):
            runtime_config.pop("callbacks", None)
        config = dict(runtime_config or {})
        config.pop("callbacks", None)
        base_request = request

        async def execute(execution: BackgroundTaskExecution) -> BackgroundTaskOutcome:
            """在后台执行已捕获的真实工具调用。

            Args:
                execution: 后台任务执行上下文。
            """
            background_runtime = replace(
                runtime_template,
                state=state_snapshot,
                stream_writer=execution.stream_writer,
                config=config,
            )
            background_request = replace(
                base_request,
                tool_call=tool_call,
                state=state_snapshot,
                runtime=background_runtime,
            )
            with _detached_langchain_callbacks():
                result = await handler(background_request)
            outcome = tool_result_to_outcome(result)
            max_chars = int(getattr(settings, "BACKGROUND_TASK_RESULT_MAX_CHARS", 20000))
            outcome.content = clip_text(outcome.content, max_chars) or ""
            if outcome.status == BackgroundTaskStatus.ERROR and not outcome.error:
                outcome.error = clip_text(outcome.content, 1000) or "后台工具执行失败。"
            return outcome

        task = await self._runtime_provider().submit(
            parent_thread_id=parent_thread_id,
            owner_user_id=owner_user_id,
            parent_tool_call_id=str(request.tool_call.get("id") or "") or None,
            tool_name=tool_name,
            agent_name=agent_name,
            title=title,
            execute=execute,
            metadata=metadata,
        )
        payload = {
            "status": "started",
            "task_id": task.task_id,
            "tool_name": task.tool_name,
            "agent_name": task.agent_name,
            "title": task.title,
            "execution_mode": EXECUTION_MODE_ASYNC,
            "message": "后台任务已启动，请继续处理其他工作；结果会在后续通知中出现。",
        }
        result = ToolMessage(
            content=json.dumps(payload, ensure_ascii=False),
            tool_call_id=str(request.tool_call.get("id") or ""),
            name=tool_name,
        )
        # 父图在本中间件里直接拿到了 ToolMessage，没有经过 ToolNode 内部
        # tool.ainvoke 的 on_tool_end；这里把“已启动”结果回传父回调，
        # 父 AG-UI 流才能立即发出 TOOL_CALL_RESULT，前端任务胶囊无需等待快照。
        await _emit_background_task_tool_result(
            parent_callbacks,
            tool_name=tool_name,
            tool_call=tool_call,
            result=result,
        )
        return result

    @staticmethod
    async def _wait_until_tasks_terminal(
        scheduler: BackgroundTaskScheduler,
        *,
        parent_thread_id: str,
        owner_user_id: str,
    ) -> None:
        """阻塞等待指定父 Thread 下的全部后台任务进入终态。

        Args:
            scheduler: 后台任务调度器。
            parent_thread_id: 父 Thread ID。
            owner_user_id: 任务所属用户 ID。
        """
        while True:
            tasks = await scheduler.list_tasks(
                parent_thread_id,
                owner_user_id,
                limit=200,
            )
            if not any(not task.is_terminal() for task in tasks):
                return
            await asyncio.sleep(BACKGROUND_TASK_WAIT_POLL_SECONDS)

    @hook_config(can_jump_to=["model"])
    def after_model(self, state: Any, runtime: Runtime) -> dict[str, Any] | None:
        """同步执行路径不在模型响应后阻塞等待后台任务。

        Args:
            state: 当前 Agent state。
            runtime: LangGraph Runtime。
        """
        return None

    @hook_config(can_jump_to=["model"])
    async def aafter_model(
        self,
        state: Any,
        runtime: Runtime,
    ) -> dict[str, Any] | None:
        """后台任务未全部结束时阻塞主代理收尾，完成后注入通知并继续推理。

        Args:
            state: 当前 Agent state。
            runtime: LangGraph Runtime。
        """
        if not _model_finished_without_tools(state):
            return None
        parent_thread_id, owner_user_id = _resolve_runtime_context(runtime, state=state)
        if not parent_thread_id or not owner_user_id:
            return None
        scheduler = self._runtime_provider()
        try:
            tasks = await scheduler.list_tasks(
                parent_thread_id,
                owner_user_id,
                limit=200,
            )
            has_active = any(not task.is_terminal() for task in tasks)
            if not has_active and not any(
                task.is_terminal() and task.notification_delivered_at is None
                for task in tasks
            ):
                return None
            if has_active:
                await self._wait_until_tasks_terminal(
                    scheduler,
                    parent_thread_id=parent_thread_id,
                    owner_user_id=owner_user_id,
                )
            claimed = await scheduler.claim_notifications(
                parent_thread_id=parent_thread_id,
                owner_user_id=owner_user_id,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "等待后台任务或领取通知失败 thread={} user={} error={}",
                parent_thread_id,
                owner_user_id,
                exc,
            )
            return None
        if not claimed:
            return None
        return {
            "messages": [
                build_background_task_notification(task)
                for task in claimed
            ],
            "jump_to": "model",
        }

    async def abefore_model(self, state: Any, runtime: Runtime) -> dict[str, Any] | None:
        """在模型调用前把已完成的后台任务通知注入父代理消息流。

        Args:
            state: 当前 Agent state。
            runtime: LangGraph Runtime。
        """
        parent_thread_id, owner_user_id = _resolve_runtime_context(runtime, state=state)
        if not parent_thread_id or not owner_user_id:
            return None
        tasks = await self._runtime_provider().claim_notifications(
            parent_thread_id=parent_thread_id,
            owner_user_id=owner_user_id,
        )
        if not tasks:
            return None
        return {
            "messages": [
                build_background_task_notification(task)
                for task in tasks
            ]
        }

    def before_model(self, state: Any, runtime: Runtime) -> dict[str, Any] | None:
        """同步执行路径不注入后台通知，保持标准同步调用兼容。

        Args:
            state: 当前 Agent state。
            runtime: LangGraph Runtime。
        """
        return None

    def _build_control_tools(self) -> list[BaseTool]:
        """构造供模型查询、取消和列出后台任务的同步控制工具。

        Args:
            无。
        """
        runtime_provider = self._runtime_provider

        @tool
        async def check_background_task(
            task_id: str,
            tool_runtime: ToolRuntime,
        ) -> str:
            """查询指定后台任务的当前状态；任务已结束时返回结果摘要。

            Args:
                task_id: 后台任务 ID。
                tool_runtime: 自动注入的工具运行上下文。
            """
            thread_id, user_id = _resolve_runtime_context(tool_runtime)
            if not thread_id or not user_id:
                return json.dumps(
                    {"status": "error", "message": "缺少当前会话身份，无法查询后台任务。"},
                    ensure_ascii=False,
                )
            scheduler = runtime_provider()
            task = await scheduler.get_task(
                task_id,
                owner_user_id=user_id,
                parent_thread_id=thread_id,
            )
            if task is None:
                return json.dumps(
                    {"status": "not_found", "task_id": task_id},
                    ensure_ascii=False,
                )
            if task.is_terminal():
                await scheduler.acknowledge_notification(
                    task_id,
                    owner_user_id=user_id,
                )
            return self._task_tool_payload(task, include_result=True)

        @tool
        async def list_background_tasks(tool_runtime: ToolRuntime) -> str:
            """列出当前会话最近的后台任务及其状态。

            Args:
                tool_runtime: 自动注入的工具运行上下文。
            """
            thread_id, user_id = _resolve_runtime_context(tool_runtime)
            if not thread_id or not user_id:
                return json.dumps(
                    {"status": "error", "message": "缺少当前会话身份，无法列出后台任务。"},
                    ensure_ascii=False,
                )
            tasks = await runtime_provider().list_tasks(
                thread_id,
                user_id,
                limit=20,
            )
            return json.dumps(
                {
                    "status": "ok",
                    "items": [build_background_task_event(task) for task in tasks],
                },
                ensure_ascii=False,
            )

        @tool
        async def cancel_background_task(
            task_id: str,
            tool_runtime: ToolRuntime,
        ) -> str:
            """取消当前会话中仍在运行的后台任务。

            Args:
                task_id: 后台任务 ID。
                tool_runtime: 自动注入的工具运行上下文。
            """
            thread_id, user_id = _resolve_runtime_context(tool_runtime)
            if not thread_id or not user_id:
                return json.dumps(
                    {"status": "error", "message": "缺少当前会话身份，无法取消后台任务。"},
                    ensure_ascii=False,
                )
            task = await runtime_provider().cancel_task(
                task_id,
                owner_user_id=user_id,
                parent_thread_id=thread_id,
            )
            if task is None:
                return json.dumps(
                    {"status": "not_found", "task_id": task_id},
                    ensure_ascii=False,
                )
            if task.is_terminal():
                await runtime_provider().acknowledge_notification(
                    task_id,
                    owner_user_id=user_id,
                )
            return self._task_tool_payload(task, include_result=False)

        return [check_background_task, list_background_tasks, cancel_background_task]

    @staticmethod
    def _task_tool_payload(
        task: BackgroundTaskRecord,
        *,
        include_result: bool,
    ) -> str:
        """把任务记录转换为工具可读的 JSON 字符串。

        Args:
            task: 后台任务记录。
            include_result: 是否携带完整结果文本。
        """
        payload = build_background_task_event(task)
        if task.status == BackgroundTaskStatus.ERROR and task.error:
            payload["error"] = task.error
        if include_result and task.result_text:
            max_chars = int(getattr(settings, "BACKGROUND_TASK_RESULT_MAX_CHARS", 20000))
            payload["result"] = clip_text(task.result_text, max_chars)
        return json.dumps(payload, ensure_ascii=False)