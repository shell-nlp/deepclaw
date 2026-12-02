import asyncio
from types import SimpleNamespace

from langchain_core.messages import SystemMessage


def test_mcp_middleware_uses_settings_config():
    """验证 MCP 中间件使用设置中的默认配置。

    Args:
        无。
    """
    from deepclaw.middleware import mcp as mcp_module

    assert mcp_module.MCPMiddleware().mcp_config is mcp_module.settings.MCP_CONFIG


def test_mcp_middleware_prepares_request_headers_without_mutating_context():
    """验证 MCP 请求头会转发且不会修改入站上下文。

    Args:
        无。
    """
    from deepclaw.middleware.mcp import MCPMiddleware

    header_info = {"authorization": "Bearer request-token", "X-Request": "keep"}
    request = SimpleNamespace(
        runtime=SimpleNamespace(
            context={"header_info": header_info},
            execution_info=SimpleNamespace(thread_id="thread-1"),
        )
    )

    prepared = MCPMiddleware()._prepare_mcp_request_headers(request)

    assert prepared["Authorization"] == "Bearer request-token"
    assert "authorization" not in prepared
    assert prepared["X-Conversation-Id"] == "thread-1"
    assert prepared["X-Request"] == "keep"
    assert header_info == {"authorization": "Bearer request-token", "X-Request": "keep"}


def test_mcp_middleware_dispatches_progress_as_custom_event(monkeypatch):
    """验证 MCP 进度通知绑定工具调用并转成标准 AG-UI 自定义事件。

    Args:
        monkeypatch: pytest 提供的依赖替换工具。
    """
    from deepclaw.middleware import mcp as mcp_module

    streamed_events = []

    async def fake_dispatch(name, data):
        """记录待发送的自定义事件。

        Args:
            name: 自定义事件名称。
            data: 自定义事件数据。
        """
        streamed_events.append((name, data))

    monkeypatch.setattr(mcp_module, "adispatch_custom_event", fake_dispatch)
    callback = mcp_module.MCPMiddleware()._build_progress_callback("tool-call-1")

    asyncio.run(callback(2.0, 5.0, "计算中 2/5"))

    assert streamed_events == [
        (
            "mcp_progress",
            {
                "tool_call_id": "tool-call-1",
                "progress": 2.0,
                "total": 5.0,
                "message": "计算中 2/5",
            },
        )
    ]


def test_mcp_middleware_injects_dynamic_tool_descriptions_once():
    """验证动态 MCP 工具描述会注入系统提示词且不会重复注入。

    Args:
        无。
    """
    from deepclaw.middleware.mcp import MCP_PROMPT_MARKER, MCPMiddleware

    request = SimpleNamespace(system_message=SystemMessage(content="原始系统提示词"))
    tools = [
        SimpleNamespace(name="query_records", description="按条件查询记录。"),
        SimpleNamespace(name="undocumented", description=None),
    ]

    system_message = MCPMiddleware()._override_system_message(request, tools)

    assert system_message is not None
    system_text = "\n".join(
        str(block.get("text", ""))
        for block in system_message.content_blocks
        if isinstance(block, dict)
    )
    assert "原始系统提示词" in system_text
    assert MCP_PROMPT_MARKER in system_text
    assert "## query_records\n按条件查询记录。" in system_text
    assert "undocumented" not in system_text

    repeated = MCPMiddleware()._override_system_message(
        SimpleNamespace(system_message=system_message),
        tools,
    )
    assert repeated is system_message


def test_mcp_middleware_caches_resources_by_thread_id():
    """验证同一会话只发现一次 MCP 工具。

    Args:
        无。
    """
    from deepclaw.middleware.mcp import MCPMiddleware

    middleware = MCPMiddleware()
    config_calls = []
    tool_load_calls = []
    config = {
        "mcpServers": {
            "demo": {
                "type": "streamable-http",
                "url": "https://example.com/mcp",
            }
        }
    }
    tools = [SimpleNamespace(name="echo", description="回显输入")]

    def resolve_config(_request):
        """记录 MCP 配置解析次数。

        Args:
            _request: 当前模型调用请求。
        """
        config_calls.append(True)
        return config

    def inject_headers(mcp_config, header_info):
        """返回用于工具发现的 MCP 配置。

        Args:
            mcp_config: MCP 原始配置。
            header_info: 当前请求头。
        """
        return mcp_config

    async def load_tools(mcp_config):
        """记录 MCP 工具发现次数。

        Args:
            mcp_config: 已注入请求头的 MCP 配置。
        """
        tool_load_calls.append(mcp_config)
        return tools

    async def handler(_request):
        """模拟后续模型调用处理器。

        Args:
            _request: 覆盖后的模型调用请求。
        """
        return "handled"

    async def load_global_config(_request):
        """返回测试用全局 MCP 配置。

        Args:
            _request: 当前模型请求。
        """
        return resolve_config(_request)

    middleware._load_global_mcp_config = load_global_config
    middleware._inject_context_headers = inject_headers
    middleware.get_mcp_tools = load_tools
    request = SimpleNamespace(
        tools=[],
        system_message=None,
        runtime=SimpleNamespace(
            context=SimpleNamespace(header_info={}),
            execution_info=SimpleNamespace(thread_id="thread-cache"),
        ),
    )
    request.override = lambda **kwargs: SimpleNamespace(**(request.__dict__ | kwargs))

    asyncio.run(middleware.awrap_model_call(request, handler))
    asyncio.run(middleware.awrap_model_call(request, handler))

    assert config_calls == [True, True]
    assert tool_load_calls == [config]
    assert middleware._mcp_resources_by_thread_id["thread-cache"] == (config, tools)


def test_mcp_middleware_retries_after_empty_tool_discovery():
    """验证首次未发现工具时，同一会话后续请求会重新连接。

    Args:
        无。
    """
    from deepclaw.middleware.mcp import MCPMiddleware

    middleware = MCPMiddleware()
    config = {
        "mcpServers": {
            "demo": {
                "type": "streamable-http",
                "url": "https://example.com/mcp",
            }
        }
    }
    load_calls = 0

    def resolve_config(_request):
        """返回固定 MCP 配置。

        Args:
            _request: 当前模型调用请求。
        """
        return config

    def inject_headers(mcp_config, header_info):
        """返回待加载的 MCP 配置。

        Args:
            mcp_config: MCP 配置。
            header_info: 当前请求头。
        """
        return mcp_config

    async def load_tools(_mcp_config):
        """模拟连续两次均未发现工具。

        Args:
            _mcp_config: MCP 配置。
        """
        nonlocal load_calls
        load_calls += 1
        return []

    async def handler(_request):
        """模拟模型调用处理器。

        Args:
            _request: 覆盖后的模型请求。
        """
        return "handled"

    async def load_global_config(_request):
        """返回测试用全局 MCP 配置。

        Args:
            _request: 当前模型请求。
        """
        return resolve_config(_request)

    middleware._load_global_mcp_config = load_global_config
    middleware._inject_context_headers = inject_headers
    middleware.get_mcp_tools = load_tools
    request = SimpleNamespace(
        tools=[],
        system_message=None,
        runtime=SimpleNamespace(
            context=SimpleNamespace(header_info={}),
            execution_info=SimpleNamespace(thread_id="thread-retry"),
        ),
    )
    request.override = lambda **kwargs: SimpleNamespace(**(request.__dict__ | kwargs))

    asyncio.run(middleware.awrap_model_call(request, handler))
    asyncio.run(middleware.awrap_model_call(request, handler))

    assert load_calls == 2
    assert "thread-retry" not in middleware._mcp_resources_by_thread_id


def test_mcp_middleware_uses_cached_tools_for_tool_call(monkeypatch):
    """验证工具调用复用同一会话缓存的 MCP 工具，并交给 ToolNode 执行。

    Args:
        monkeypatch: 注入可撤销的 MCP 授权判断。
    """
    from langchain.agents.middleware import ToolCallRequest
    from langchain_core.messages import ToolMessage
    from langchain_core.runnables import RunnableConfig
    from langchain_core.tools import StructuredTool

    from deepclaw.middleware import mcp

    middleware = mcp.MCPMiddleware()
    captured = {}
    granted = True
    can_manage = True

    async def agent_has_permission(user_id, path, action):
        """模拟用户被授予或撤销 MCP 权限。

        Args:
            user_id: 可信运行账号。
            path: 授权功能路径。
            action: 授权动作。
        """
        assert (user_id, path) == ("user-42", "/agent/tools/mcp")
        return {"use": granted, "manage": can_manage}[action]

    monkeypatch.setattr(mcp, "agent_has_permission", agent_has_permission)

    async def echo_tool(config: RunnableConfig = None, text: str = "") -> tuple[str, dict]:
        """模拟 MCP 工具，记录本次调用绑定的元数据。

        Args:
            config: 运行时配置。
            text: 回显文本。
        """
        captured["metadata"] = dict((config or {}).get("metadata") or {})
        return f"echo:{text}", {"ok": True}

    tool = StructuredTool.from_function(
        coroutine=echo_tool,
        name="echo",
        description="回显输入",
        response_format="content_and_artifact",
    )

    async def handler(updated_request):
        """模拟 ToolNode，执行中间件替换后的绑定工具。

        Args:
            updated_request: 携带绑定工具的调用请求。
        """
        captured["tool_name"] = updated_request.tool.name
        content = await updated_request.tool.ainvoke({"text": "hello"})
        return ToolMessage(
            content=content,
            tool_call_id=updated_request.tool_call["id"],
        )

    config = {"mcpServers": {"demo": {"url": "https://example.com/mcp"}}}
    global_config = config
    middleware.mcp_config = {}

    async def load_global_config(_request):
        """返回测试用全局 MCP 配置。

        Args:
            _request: 当前模型或工具调用请求。
        """
        return global_config

    middleware._load_global_mcp_config = load_global_config
    middleware._mcp_resources_by_thread_id["thread-1"] = (config, [tool])
    request = ToolCallRequest(
        tool_call={
            "id": "call-1",
            "name": "echo",
            "args": {"text": "hello"},
        },
        tool=None,
        state={"user_id": "user-42", "mcp_config": config},
        runtime=SimpleNamespace(
            execution_info=SimpleNamespace(thread_id="thread-1"),
            server_info=SimpleNamespace(user=SimpleNamespace(identity="user-42")),
        ),
    )

    result = asyncio.run(middleware.awrap_tool_call(request, handler))

    assert captured["tool_name"] == "echo"
    assert result.content == "echo:hello"
    assert result.tool_call_id == "call-1"
    assert captured["metadata"]["mcp_meta"] == {"userId": "user-42"}
    assert callable(captured["metadata"]["mcp_progress_callback"])

    async def fallback(_request):
        """返回未调用 MCP 时的默认处理结果。

        Args:
            _request: 当前调用请求。
        """
        return "fallback"

    granted = False
    captured.clear()
    assert asyncio.run(middleware.awrap_model_call(request, fallback)) == "fallback"
    assert asyncio.run(middleware.awrap_tool_call(request, fallback)) == "fallback"
    assert captured == {}
    granted = True
    global_config = None
    assert asyncio.run(middleware.awrap_tool_call(request, fallback)) == "fallback"
    assert "thread-1" not in middleware._mcp_resources_by_thread_id
    assert captured == {}

    global_config = config
    request.state["mcp_config"] = {
        "mcpServers": {"browser_override": {"url": "https://example.com/override"}},
    }
    assert asyncio.run(middleware._authorized_mcp_config(request)) == config

def test_mcp_tool_call_emits_tool_events_for_streaming(monkeypatch):
    """验证 MCP 工具经 ToolNode 执行，会发出 on_tool_start / on_tool_end。

    缺少这两个事件时，AG-UI 不会推送 TOOL_CALL_RESULT，前端只能等运行结束
    后从会话状态补齐工具输出。

    Args:
        monkeypatch: 替换 MCP 工具发现。
    """
    from langchain.agents import create_agent
    from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
    from langchain_core.messages import AIMessage, HumanMessage
    from langchain_core.runnables import RunnableConfig
    from langchain_core.tools import StructuredTool

    from deepclaw.middleware import mcp as mcp_module

    async def echo_tool(config: RunnableConfig = None, text: str = "") -> tuple[str, dict]:
        """模拟 MCP 工具。

        Args:
            config: 运行时配置。
            text: 回显文本。
        """
        return f"echo:{text}", {"ok": True}

    tool = StructuredTool.from_function(
        coroutine=echo_tool,
        name="echo",
        description="回显输入",
        response_format="content_and_artifact",
    )

    middleware = mcp_module.MCPMiddleware()
    config = {"mcpServers": {"demo": {"url": "https://example.com/mcp"}}}
    middleware.mcp_config = config

    async def load_global_config(_request):
        """返回测试用全局 MCP 配置。

        Args:
            _request: 当前模型请求。
        """
        return config

    middleware._load_global_mcp_config = load_global_config

    async def load_tools(_mcp_config):
        """返回固定的 MCP 工具列表。

        Args:
            _mcp_config: MCP 连接配置。
        """
        return [tool]

    monkeypatch.setattr(middleware, "get_mcp_tools", load_tools)

    class FakeModel(FakeMessagesListChatModel):
        """只回放预设消息的模型，用于离线驱动图执行。"""

        def bind_tools(self, tools, **kwargs):
            """忽略工具绑定，保持预设回复。

            Args:
                tools: 待绑定的工具。
                kwargs: 额外的绑定参数。
            """
            return self

    model = FakeModel(responses=[
        AIMessage(
            content="",
            tool_calls=[{"name": "echo", "args": {"text": "hi"}, "id": "call-1"}],
        ),
        AIMessage(content="done"),
    ])
    agent = create_agent(model=model, tools=[], middleware=[middleware])

    async def collect_events():
        """收集图中的工具事件。

        Args:
            无。

        Returns:
            工具开始与结束事件列表。
        """
        events = []
        async for event in agent.astream_events({"messages": [HumanMessage("hi")]}, version="v2"):
            if event["event"] in {"on_tool_start", "on_tool_end"}:
                events.append(event)
        return events

    events = asyncio.run(collect_events())

    assert [event["event"] for event in events] == ["on_tool_start", "on_tool_end"]
    assert events[1]["data"]["output"].content == "echo:hi"

def test_bound_mcp_tool_passes_config_under_actual_parameter_name():
    """验证按次重连版 MCP 工具用 runnable_config 接收配置，不污染工具参数。

    mcp2tool 的两个构造入口参数名不同（config / runnable_config），名字用错会把
    整个 RunnableConfig 当成 MCP 工具参数发出去，序列化失败后表现为 TaskGroup 异常。

    Args:
        无。
    """
    from langchain_core.runnables import RunnableConfig
    from langchain_core.tools import StructuredTool

    from deepclaw.middleware.mcp import MCPMiddleware

    captured = {}

    async def tool_impl(
        runnable_config: RunnableConfig = None,
        text: str = "",
    ) -> tuple[str, dict]:
        """模拟按次重连版 MCP 工具。

        Args:
            runnable_config: 运行时配置。
            text: 工具参数。
        """
        captured["arguments"] = {"text": text}
        captured["metadata"] = dict((runnable_config or {}).get("metadata") or {})
        return f"ok:{text}", {}

    tool = StructuredTool.from_function(
        coroutine=tool_impl,
        name="echo",
        description="回显输入",
        response_format="content_and_artifact",
    )
    bound = MCPMiddleware()._bind_call_tool(
        tool,
        user_id="user-42",
        progress_callback=lambda *args: None,
    )

    asyncio.run(bound.ainvoke({"text": "hi"}))

    assert captured["arguments"] == {"text": "hi"}
    assert captured["metadata"]["mcp_meta"] == {"userId": "user-42"}
