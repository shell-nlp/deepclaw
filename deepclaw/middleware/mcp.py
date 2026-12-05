import asyncio
import json
from copy import deepcopy
from inspect import signature
from time import perf_counter
from typing import Any, cast
from uuid import uuid4

from langchain.agents.middleware import (
    AgentMiddleware,
    ExtendedModelResponse,
    ModelRequest,
    ToolCallRequest,
)
from langchain_core.callbacks import adispatch_custom_event
from langchain_core.messages import SystemMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.runnables.config import ensure_config
from langchain_core.tools import BaseTool, StructuredTool, ToolException
from langgraph.types import Command
from loguru import logger

from deepclaw.agents.general.state import StateSchema
from deepclaw.middleware.common import get_request_header_info
from deepclaw.settings import settings
from deepclaw.web_backend.mcp_store import get_mcp_config_store
from deepclaw.web_backend.auth.rbac.dependencies import agent_has_permission
from mcp2tool.fastmcp_to_langchain import load_langchain_tools_from_mcp_config
from mcp2tool.skills import MCPDiscoveredSkill, list_mcp_skills, load_mcp_skill

_SKIP_FORWARD_HEADERS = frozenset({"host", "content-length"})
MCP_PROMPT_MARKER = "#以下是 MCP 动态工具"
MCP_SKILL_PROMPT_MARKER = "## 可用 MCP 技能"
MCP_SERVER_LOAD_TIMEOUT_SECONDS = 10


class MCPMiddleware(AgentMiddleware):
    """MCP 中间件，用于处理 MCP 相关相关的逻辑"""

    state_schema = StateSchema
    # 部署级 MCP_CONFIG 用于全局配置首次入库播种。
    mcp_config: dict[str, Any] = settings.MCP_CONFIG

    def __init__(self) -> None:
        """初始化按会话隔离的 MCP 配置和工具缓存。

        Args:
            无。
        """
        super().__init__()
        self._mcp_resources_by_thread_id: dict[str, tuple[dict[str, Any], list[Any]]] = {}
        self._mcp_skills_by_thread_id: dict[
            str,
            tuple[dict[str, Any], list[MCPDiscoveredSkill], BaseTool | None],
        ] = {}

    def _build_progress_callback(self, tool_call_id: str):
        """创建将 MCP 进度通知绑定到当前工具卡片的回调。

        Args:
            tool_call_id: 当前 LangChain 工具调用标识。

        Returns:
            接收 MCP 进度通知并发送 AG-UI 自定义事件的异步回调。
        """

        async def progress_callback(
            progress: float,
            total: float | None,
            message: str | None,
        ) -> None:
            """发送结构化 MCP 进度事件。

            Args:
                progress: 当前已完成进度。
                total: 可选的总进度。
                message: 可选的用户可见状态说明。
            """
            await adispatch_custom_event(
                "mcp_progress",
                {
                    "tool_call_id": tool_call_id,
                    "progress": progress,
                    "total": total,
                    "message": message,
                },
            )

        return progress_callback

    def _override_system_message(
        self,
        request: ModelRequest,
        tools: list[Any],
        skills: list[MCPDiscoveredSkill] | None = None,
    ) -> SystemMessage | None:
        """向系统消息注入本次动态加载 MCP 工具和技能目录。

        Args:
            request: LangChain 当前模型调用请求。
            tools: 本次成功加载的 MCP 工具列表。
            skills: 本次成功发现的 MCP 技能目录。
        """
        tool_descriptions = [
            f"## {tool.name}\n{tool.description}"
            for tool in tools
            if getattr(tool, "description", None)
        ]
        skill_descriptions = [
            f"- [{skill.server_name}] {skill.name}: {skill.description}\n  URI: {skill.uri}"
            for skill in (skills or [])
        ]
        if not tool_descriptions and not skill_descriptions:
            return request.system_message

        prompt_sections: list[str] = []
        if tool_descriptions:
            prompt_sections.append(f"{MCP_PROMPT_MARKER}\n" + "\n\n".join(tool_descriptions))
        if skill_descriptions:
            prompt_sections.append(
                f"{MCP_SKILL_PROMPT_MARKER}\n"
                "需要时调用 `load_mcp_skill` 加载完整技能内容；不要猜测未加载的技能。\n"
                + "\n".join(skill_descriptions)
            )
        prompt_suffix = "\n\n" + "\n\n".join(prompt_sections)

        if request.system_message is not None:
            existing_text = "\n".join(str(block) for block in request.system_message.content_blocks)
            if MCP_PROMPT_MARKER in existing_text or MCP_SKILL_PROMPT_MARKER in existing_text:
                return request.system_message
            new_system_content = [
                *request.system_message.content_blocks,
                {"type": "text", "text": prompt_suffix},
            ]
        else:
            new_system_content = [{"type": "text", "text": prompt_suffix}]

        return SystemMessage(content=cast("list[str | dict[str, str]]", new_system_content))

    def _prepare_mcp_request_headers(self, request) -> dict[str, Any]:
        """准备传给 MCP 服务的请求头。

        Args:
            request: 当前 LangChain 模型或工具调用请求。

        Returns:
            需要传给 MCP 服务的请求头。
        """
        header_info = get_request_header_info(request)
        authorization = header_info.pop("authorization", None)
        if authorization is not None:
            header_info["Authorization"] = authorization
        header_info["X-Conversation-Id"] = request.runtime.execution_info.thread_id
        header_info["X-Turn-Id"] = str(uuid4())
        return header_info

    async def _load_global_mcp_config(self, request) -> dict[str, Any] | None:
        """读取面向所有用户生效的全局 MCP 配置。

        Args:
            request: 当前请求，保留参数以便按运行上下文扩展。
        """
        enabled, configuration = await get_mcp_config_store().load_runtime()
        if not enabled:
            return None
        normalized = self.normalize_mcp_config(configuration)
        servers = {
            name: config
            for name, config in normalized["mcpServers"].items()
            if isinstance(config, dict) and config.get("disabled") is not True
        }
        return {"mcpServers": servers} if servers else None

    async def _authorized_mcp_config(self, request) -> dict[str, Any] | None:
        """读取服务端全局 MCP 配置，拒绝浏览器覆盖。

        Args:
            request: 带运行时身份的模型或工具调用请求。
        """
        return await self._load_global_mcp_config(request)

    def _inject_context_headers(
        self,
        mcp_config: dict[str, Any],
        header_info: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """将入站请求头合并进每个 MCP 服务的请求头。

        ``header_info`` 里的头会覆盖同名静态头，但逐跳头（``host``、``content-length``）
        会被自动过滤，避免污染下游请求。

        Args:
            mcp_config: 待使用的 MCP 配置。
            header_info: 入站请求的原始 HTTP 头字典。

        Returns:
            不修改原配置的、包含用户请求头的 MCP 配置。
        """
        normalized_config = deepcopy(self.normalize_mcp_config(mcp_config))
        header_info = header_info or {}

        for server_config in normalized_config["mcpServers"].values():
            headers = server_config.get("headers")
            merged_headers = dict(headers) if isinstance(headers, dict) else {}
            for name, value in header_info.items():
                if not isinstance(name, str):
                    continue
                if name.lower() in _SKIP_FORWARD_HEADERS:
                    continue
                merged_headers[name] = str(value)
            server_config["headers"] = merged_headers
        return normalized_config

    def normalize_mcp_server_config(self, server_config: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(server_config)
        transport = normalized.get("type")
        if not isinstance(transport, str):
            transport = normalized.get("transport")

        if isinstance(transport, str) and transport.strip():
            normalized["type"] = transport.strip()

        normalized.pop("transport", None)
        return normalized

    def normalize_mcp_config(self, mcp_config: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(mcp_config, dict):
            raise TypeError("`mcp_config` 必须是对象")

        server_root = mcp_config.get("mcpServers")
        if not isinstance(server_root, dict):
            legacy_root = mcp_config.get("mcpServer")
            if isinstance(legacy_root, str):
                try:
                    legacy_root = json.loads(legacy_root)
                except json.JSONDecodeError as exc:
                    raise ValueError("`mcp_config.mcpServer` 必须是合法 JSON 字符串") from exc

            if not isinstance(legacy_root, dict):
                raise ValueError("`mcp_config` 必须包含 `mcpServers` 对象，或兼容的 `mcpServer` 配置")
            server_root = legacy_root

        normalized_servers = {
            name: self.normalize_mcp_server_config(server_config)
            for name, server_config in server_root.items()
            if isinstance(name, str) and isinstance(server_config, dict)
        }

        normalized_config = dict(mcp_config)
        normalized_config["mcpServers"] = normalized_servers
        normalized_config.pop("mcpServer", None)
        return normalized_config

    def get_mcp_server_names(self, mcp_config: dict[str, Any]) -> list[str]:
        normalized_config = self.normalize_mcp_config(mcp_config)
        server_root = normalized_config.get("mcpServers")
        if not isinstance(server_root, dict):
            raise ValueError("`mcp_config.mcpServers` 必须是对象")

        server_names = [
            name
            for name, server_config in server_root.items()
            if isinstance(name, str) and isinstance(server_config, dict)
        ]
        if not server_names:
            raise ValueError("`mcp_config.mcpServers` 至少需要一个有效服务配置")
        return server_names

    def get_mcp_server_config(self, mcp_config: dict[str, Any], server_name: str) -> dict[str, Any]:
        normalized_config = self.normalize_mcp_config(mcp_config)
        server_root = normalized_config.get("mcpServers")
        if not isinstance(server_root, dict):
            raise ValueError("`mcp_config.mcpServers` 必须是对象")

        server_config = server_root.get(server_name)
        if not isinstance(server_config, dict):
            raise ValueError(f"`mcpServers.{server_name}` 必须是对象")
        return server_config

    async def load_mcp_tools_for_server(
        self,
        mcp_config: dict[str, Any],
        server_name: str,
        *,
        tool_name_prefix: bool,
    ):
        server_config = self.get_mcp_server_config(mcp_config, server_name)
        started = perf_counter()
        try:
            tools = await asyncio.wait_for(
                load_langchain_tools_from_mcp_config(
                    mcp_config,
                    server_name=server_name,
                    tool_name_prefix=tool_name_prefix,
                ),
                timeout=MCP_SERVER_LOAD_TIMEOUT_SECONDS,
            )
            logger.info(
                "MCP 服务加载成功: server_name={}, transport={}, url={}, tool_count={}, duration_ms={:.2f}",
                server_name,
                server_config.get("type"),
                server_config.get("url"),
                len(tools),
                (perf_counter() - started) * 1000,
            )
            return tools
        except asyncio.TimeoutError:
            logger.warning(
                "MCP 服务连接超时，已跳过: server_name={}, transport={}, url={}, timeout_s={}",
                server_name,
                server_config.get("type"),
                server_config.get("url"),
                MCP_SERVER_LOAD_TIMEOUT_SECONDS,
            )
            return []
        except asyncio.CancelledError:
            logger.warning(
                "MCP 服务连接被取消，已跳过: server_name={}, transport={}, url={}",
                server_name,
                server_config.get("type"),
                server_config.get("url"),
            )
            return []
        except Exception as exc:
            logger.warning(
                "MCP 服务加载失败，已跳过: server_name={}, transport={}, url={}, error={}",
                server_name,
                server_config.get("type"),
                server_config.get("url"),
                repr(exc),
            )
            return []

    async def get_mcp_tools(self, mcp_config):
        normalized_config = self.normalize_mcp_config(mcp_config)

        server_names = self.get_mcp_server_names(normalized_config)
        tools = []
        for server_name in server_names:
            tools.extend(
                await self.load_mcp_tools_for_server(
                    normalized_config,
                    server_name,
                    tool_name_prefix=False,
                )
            )

        tool_names = [tool.name for tool in tools]
        if len(tool_names) == len(set(tool_names)):
            return tools

        logger.warning(
            "检测到多个 MCP 服务存在同名工具，改用 `server_tool` 前缀重新加载: {}",
            tool_names,
        )
        prefixed_tools = []
        for server_name in server_names:
            prefixed_tools.extend(
                await self.load_mcp_tools_for_server(
                    normalized_config,
                    server_name,
                    tool_name_prefix=True,
                )
            )
        return prefixed_tools

    async def get_mcp_skills(self, mcp_config: dict[str, Any]) -> list[MCPDiscoveredSkill]:
        """从各 MCP 服务发现 Skills 目录。

        Args:
            mcp_config: 已注入当前请求头的 MCP 配置。
        """
        if not settings.MCP_SKILLS_ENABLED:
            return []
        normalized_config = self.normalize_mcp_config(mcp_config)
        skills: list[MCPDiscoveredSkill] = []
        for server_name in self.get_mcp_server_names(normalized_config):
            try:
                discovered = await asyncio.wait_for(
                    list_mcp_skills(normalized_config, server_name),
                    timeout=MCP_SERVER_LOAD_TIMEOUT_SECONDS,
                )
                skills.extend(discovered)
            except asyncio.TimeoutError:
                logger.warning("MCP Skills 发现超时，已跳过: server_name={}", server_name)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("MCP Skills 发现失败，已跳过: server_name={}, error={}", server_name, repr(exc))
        return skills

    def _build_skill_loader_tool(
        self,
        mcp_config: dict[str, Any],
        skills: list[MCPDiscoveredSkill],
    ) -> BaseTool | None:
        """构建只允许加载已发现技能的 LangChain 工具。

        Args:
            mcp_config: 已注入当前请求头的 MCP 配置。
            skills: 本次已发现的技能目录。
        """
        if not skills:
            return None
        allowed = {(skill.server_name, skill.uri) for skill in skills}

        async def load_skill(server_name: str, skill_uri: str) -> tuple[str, dict[str, Any]]:
            """加载指定 MCP 技能并返回其完整内容。

            Args:
                server_name: 技能来源服务名称。
                skill_uri: 技能目录中返回的 SKILL.md URI。
            """
            if (server_name, skill_uri) not in allowed:
                raise ToolException("只能加载当前已发现的 MCP 技能")
            return await load_mcp_skill(mcp_config, server_name=server_name, uri=skill_uri)

        return StructuredTool.from_function(
            coroutine=load_skill,
            name="load_mcp_skill",
            description="加载当前 MCP 技能目录中的完整 SKILL.md 和支持文件。",
            args_schema={
                "type": "object",
                "properties": {
                    "server_name": {"type": "string", "description": "技能来源 MCP 服务名称"},
                    "skill_uri": {"type": "string", "description": "技能目录中返回的 SKILL.md URI"},
                },
                "required": ["server_name", "skill_uri"],
            },
            response_format="content_and_artifact",
        )

    async def _can_use_mcp(self, request: ModelRequest | ToolCallRequest) -> bool:
        """校验当前运行的账号能否使用 MCP。

        Args:
            request: 智能体模型调用或工具调用请求。
        """
        server_info = getattr(request.runtime, "server_info", None)
        user_id = getattr(getattr(server_info, "user", None), "identity", None)
        return user_id is None or await agent_has_permission(user_id, "/agent/tools/mcp", "use")

    async def awrap_model_call(self, request: ModelRequest, handler):
        """按会话加载 MCP 工具、Skills 目录并注入模型上下文。

        Args:
            request: 当前模型调用请求。
            handler: 后续模型调用处理器。
        """
        thread_id = request.runtime.execution_info.thread_id
        mcp_config = await self._authorized_mcp_config(request)
        cached_resources = self._mcp_resources_by_thread_id.get(thread_id)
        cached_skills = self._mcp_skills_by_thread_id.get(thread_id)
        if cached_resources is not None and cached_resources[0] != mcp_config:
            self._mcp_resources_by_thread_id.pop(thread_id, None)
            cached_resources = None
        if cached_skills is not None and cached_skills[0] != mcp_config:
            self._mcp_skills_by_thread_id.pop(thread_id, None)
            cached_skills = None
        if (cached_resources or cached_skills or mcp_config) and not await self._can_use_mcp(request):
            return await handler(request)

        if cached_resources is not None or cached_skills is not None:
            tools = cached_resources[1] if cached_resources is not None else []
            skills = cached_skills[1] if cached_skills is not None else []
            skill_loader = cached_skills[2] if cached_skills is not None else None
            if tools or skills:
                dynamic_tools = request.tools + tools
                if skill_loader is not None:
                    dynamic_tools = dynamic_tools + [skill_loader]
                logger.info(
                    "MCP 会话缓存命中: thread_id={}, tool_count={}, skill_count={}",
                    thread_id,
                    len(tools),
                    len(skills),
                )
                request = request.override(
                    tools=dynamic_tools,
                    system_message=self._override_system_message(request, tools, skills),
                )
                return ExtendedModelResponse(
                    model_response=await handler(request),
                    command=Command(update={"mcp_tool_names": [tool.name for tool in tools]}),
                )
            self._mcp_resources_by_thread_id.pop(thread_id, None)
            self._mcp_skills_by_thread_id.pop(thread_id, None)

        if mcp_config:
            header_info = self._prepare_mcp_request_headers(request)
            connection_config = self._inject_context_headers(
                mcp_config,
                header_info=header_info,
            )
            current_tools = request.tools
            tools = await self.get_mcp_tools(connection_config)
            skills = await self.get_mcp_skills(connection_config)
            skill_loader = self._build_skill_loader_tool(connection_config, skills)
            if tools or skills:
                self._mcp_resources_by_thread_id[thread_id] = (mcp_config, tools)
                self._mcp_skills_by_thread_id[thread_id] = (mcp_config, skills, skill_loader)
            mcp_tool_names = [tool.name for tool in tools]
            if mcp_tool_names or skills:
                logger.info(
                    "加载新的 MCP 能力: tools={}, skills={}",
                    mcp_tool_names,
                    [f"{skill.server_name}:{skill.name}" for skill in skills],
                )
            else:
                logger.warning("MCP 已启用，但当前没有成功加载工具或技能，将回退继续对话")
            dynamic_tools = current_tools + tools
            if skill_loader is not None:
                dynamic_tools = dynamic_tools + [skill_loader]
            request = request.override(
                tools=dynamic_tools,
                system_message=self._override_system_message(request, tools, skills),
            )
            update = {"mcp_tool_names": mcp_tool_names}
            return ExtendedModelResponse(
                model_response=await handler(request),
                command=Command(update=update),
            )

        response = await handler(request)
        if (getattr(request, "state", None) or {}).get("mcp_tool_names"):
            return ExtendedModelResponse(model_response=response, command=Command(update={"mcp_tool_names": []}))
        return response

    def _bind_call_tool(
        self,
        tool: BaseTool,
        *,
        user_id: Any,
        progress_callback: Any,
    ) -> BaseTool:
        """复制 MCP 工具并绑定本次调用的元数据与进度回调。

        MCP 工具不在 ToolNode 的工具表里，直接调用 tool.ainvoke 会绕过
        LangGraph 的工具运行，导致 on_tool_start / on_tool_end 不发出，
        AG-UI 也就不会有 TOOL_CALL_RESULT。这里生成一个同名工具副本，交给
        ToolNode 统一执行，元数据通过每次调用独立的 config 传给原工具。

        Args:
            tool: 已加载的 MCP 工具。
            user_id: 当前账号标识，透传给 MCP 服务。
            progress_callback: 本次工具调用的进度回调。

        Returns:
            调用时自动携带 mcp_meta 与 mcp_progress_callback 的工具副本。
        """
        call_meta = {"userId": user_id}
        coroutine = getattr(tool, "coroutine", None)
        # mcp2tool 的两个构造入口参数名不同：持久会话版是 config，按次重连版是
        # runnable_config。名字传错会把整个 RunnableConfig 当成工具参数发给 MCP 服务，
        # 其中 callback manager 无法 JSON 序列化，表现为 TaskGroup 异常。
        config_param = None
        if coroutine is not None:
            parameters = signature(coroutine).parameters
            config_param = next(
                (name for name in ("config", "runnable_config") if name in parameters),
                None,
            )

        async def _invoke(config: RunnableConfig = None, **arguments: Any) -> Any:
            """按本次调用绑定的配置执行原始 MCP 工具。

            Args:
                config: ToolNode 传入的运行配置。
                arguments: 工具参数。

            Returns:
                原始工具的执行结果。
            """
            bound_config = ensure_config(config)
            bound_config["metadata"] = {
                **(bound_config.get("metadata") or {}),
                "mcp_meta": call_meta,
                "mcp_progress_callback": progress_callback,
            }
            if coroutine is not None and config_param is not None:
                return await coroutine(**{config_param: bound_config}, **arguments)
            return await tool.ainvoke(arguments, config=bound_config)

        return StructuredTool.from_function(
            coroutine=_invoke,
            name=tool.name,
            description=tool.description or tool.name,
            args_schema=tool.args_schema or {"type": "object", "properties": {}},
            response_format=getattr(tool, "response_format", "content_and_artifact"),
        )

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler,
    ):
        thread_id = request.runtime.execution_info.thread_id
        progress_callback = self._build_progress_callback(request.tool_call["id"])
        user_id = (getattr(request, "state", {}) or {}).get("user_id", "default")
        cached_resources = self._mcp_resources_by_thread_id.get(thread_id)
        mcp_config = await self._authorized_mcp_config(request)
        if cached_resources is not None and cached_resources[0] != mcp_config:
            self._mcp_resources_by_thread_id.pop(thread_id, None)
            cached_resources = None
        if (cached_resources or mcp_config) and not await self._can_use_mcp(request):
            return await handler(request)
        if request.tool_call["name"] == "load_mcp_skill":
            return await handler(request)
        if cached_resources is not None:
            _, tools = cached_resources
            if tools:
                tool_name_map = {tool.name: tool for tool in tools}
                tool_name = request.tool_call["name"]
                logger.info("MCP 会话缓存命中: thread_id={}, tool_name={}", thread_id, tool_name)
                if tool_name in tool_name_map:
                    bound_tool = self._bind_call_tool(
                        tool_name_map[tool_name],
                        user_id=user_id,
                        progress_callback=progress_callback,
                    )
                    return await handler(request.override(tool=bound_tool))
            else:
                self._mcp_resources_by_thread_id.pop(thread_id, None)

        if mcp_config:
            header_info = self._prepare_mcp_request_headers(request)
            connection_config = self._inject_context_headers(
                mcp_config,
                header_info=header_info,
            )
            tools = await self.get_mcp_tools(connection_config)
            if tools:
                self._mcp_resources_by_thread_id[thread_id] = (mcp_config, tools)
            tool_name_map = {tool.name: tool for tool in tools}
            tool_name = request.tool_call["name"]
            if tool_name in tool_name_map:
                bound_tool = self._bind_call_tool(
                    tool_name_map[tool_name],
                    user_id=user_id,
                    progress_callback=progress_callback,
                )
                return await handler(request.override(tool=bound_tool))
        return await handler(request)


if __name__ == "__main__":
    """验证环境变量 MCP_CONFIG 是否生效，并实际加载 MCP 工具。"""

    import asyncio

    async def _load_and_report(middleware: MCPMiddleware, normalized: dict[str, Any]) -> None:
        """加载 MCP 工具并打印加载结果。

        Args:
            middleware: MCP 中间件实例。
            normalized: 归一化后的 MCP 配置。
        """
        tools = await middleware.get_mcp_tools(normalized)
        print(f"\n=== 加载结果: 共 {len(tools)} 个工具 ===")
        for tool in tools:
            print(f"  - {tool.name}")

    print("=== settings.MCP_CONFIG ===")
    print(json.dumps(settings.MCP_CONFIG, ensure_ascii=False, indent=2))

    middleware = MCPMiddleware()
    if not middleware.mcp_config:
        print("\n[结果] MCP_CONFIG 环境变量未生效，settings.MCP_CONFIG 为空")
        raise SystemExit(1)

    normalized = middleware.normalize_mcp_config(middleware.mcp_config)
    print("\n=== MCP 服务列表 ===")
    for name, cfg in normalized["mcpServers"].items():
        print(f"  - {name}: type={cfg.get('type')}, url={cfg.get('url')}")

    asyncio.run(_load_and_report(middleware, normalized))
