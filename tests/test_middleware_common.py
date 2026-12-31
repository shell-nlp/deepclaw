"""通用中间件测试。"""

from __future__ import annotations

import asyncio

from langchain_core.messages import ToolMessage


class FakeToolCallRequest:
    """最小化的工具调用请求替身。"""

    def __init__(self, name: str = "query_ontology_graph") -> None:
        """初始化工具调用标识。

        Args:
            name: 被调用的工具名称。
        """
        self.tool_call = {"id": "call_ontology", "name": name}


def test_business_middleware_returns_tool_error_message() -> None:
    """验证工具参数错误不会中断 Agent 任务。

    Args:
        无。
    """
    from deepclaw.middleware.common import BusinessMiddleware

    async def handler(request):
        """模拟工具执行抛出参数校验异常。

        Args:
            request: 当前工具调用请求。
        """
        _ = request
        raise ValueError("不要在 Cypher 中写 LIMIT；请使用工具的 limit 参数。")

    result = asyncio.run(
        BusinessMiddleware().awrap_tool_call(FakeToolCallRequest(), handler)
    )

    assert isinstance(result, ToolMessage)
    assert result.tool_call_id == "call_ontology"
    assert result.status == "error"
    assert "query_ontology_graph" in result.content
    assert "请使用工具的 limit 参数" in result.content


def test_business_middleware_keeps_successful_tool_result() -> None:
    """验证正常工具结果仍由原处理器返回。

    Args:
        无。
    """
    from deepclaw.middleware.common import BusinessMiddleware

    expected = ToolMessage(content="正常结果", tool_call_id="call_ontology")

    async def handler(request):
        """模拟工具执行成功。

        Args:
            request: 当前工具调用请求。

        Returns:
            正常工具消息。
        """
        _ = request
        return expected

    result = asyncio.run(
        BusinessMiddleware().awrap_tool_call(FakeToolCallRequest(), handler)
    )

    assert result is expected


class FakeTool:
    """仅包含名称的工具替身。"""

    def __init__(self, name: str) -> None:
        """记录工具名称。

        Args:
            name: 工具名称。
        """
        self.name = name


class FakeModelRequest:
    """支持 override 的最小模型请求替身。"""

    def __init__(self, *, tools: list[FakeTool], state: dict) -> None:
        """初始化工具列表与图状态。

        Args:
            tools: 可用工具列表。
            state: 当前图状态。
        """
        from langchain_core.messages import SystemMessage

        self.tools = list(tools)
        self.state = state
        self.model = None
        self.model_settings: dict = {}
        self.system_message = SystemMessage(content="基础提示词")

    def override(self, **kwargs):
        """返回包含覆盖字段的新请求。

        Args:
            kwargs: 需要覆盖的请求字段。
        """
        updated = FakeModelRequest(tools=self.tools, state=self.state)
        updated.model = self.model
        updated.model_settings = dict(self.model_settings)
        updated.system_message = self.system_message
        for key, value in kwargs.items():
            setattr(updated, key, value)
        return updated


def test_business_middleware_hides_retrieve_context_when_knowledge_disabled() -> None:
    """关闭知识库检索时模型不应看到 retrieve_context。

    Args:
        无。
    """
    from deepclaw.middleware.common import BusinessMiddleware

    captured: dict[str, list[str]] = {}

    def handler(request):
        """记录传给后续中间件的工具列表。

        Args:
            request: 当前模型请求。
        """
        captured["tools"] = [tool.name for tool in request.tools]
        return "ok"

    middleware = BusinessMiddleware()
    tools = [FakeTool("get_weather"), FakeTool("ask_user"), FakeTool("retrieve_context")]
    cases = [
        ({"knowledge_enabled": False, "index_names": ["kb_a_passages"]}, ["get_weather", "ask_user"]),
        ({"knowledge_enabled": True, "index_names": ["kb_a_passages"]}, ["get_weather", "ask_user", "retrieve_context"]),
        ({"knowledge_enabled": True, "index_names": []}, ["get_weather", "ask_user"]),
        ({"index_names": ["kb_a_passages"]}, ["get_weather", "ask_user", "retrieve_context"]),
    ]
    for state, expected in cases:
        assert middleware.wrap_model_call(FakeModelRequest(tools=tools, state=state), handler) == "ok"
        assert captured["tools"] == expected


def test_business_middleware_requires_generated_file_links() -> None:
    """验证生成文件后必须在最终回答中展示下载链接。

    Args:
        无。
    """
    from langchain_core.messages import SystemMessage
    from deepclaw.middleware.common import BusinessMiddleware

    class FakePromptRequest:
        """仅提供系统消息的模型请求替身。"""

        def __init__(self) -> None:
            """初始化基础系统消息。

            Args:
                无。
            """
            self.system_message = SystemMessage(content="基础提示词")

    message = BusinessMiddleware()._override_system_message(FakePromptRequest())
    content = "\n".join(str(block) for block in message.content_blocks)
    assert "最终回答正文必须展示全部生成文件" in content
    assert "[返回的 name](返回的 download_url)" in content
    assert "不得只提供 file_id" in content
    assert "保留完整的 `/api/files/` 前缀" in content


def test_business_middleware_emits_tool_lifecycle_events(monkeypatch) -> None:
    """验证工具成功和失败都发送对应的生命周期自定义事件。

    Args:
        monkeypatch: pytest 提供的事件捕获补丁工具。
    """
    from deepclaw.middleware import common

    captured: list[tuple[str, dict]] = []

    async def capture_event(name: str, payload: dict) -> None:
        """记录中间件发出的自定义事件。

        Args:
            name: 自定义事件名称。
            payload: 自定义事件载荷。
        """
        captured.append((name, payload))

    monkeypatch.setattr(common, "adispatch_custom_event", capture_event)

    async def success_handler(request):
        """返回成功的工具消息。

        Args:
            request: 当前工具调用请求。
        """
        _ = request
        return ToolMessage(content="成功结果", tool_call_id="call_ontology")

    asyncio.run(
        common.BusinessMiddleware().awrap_tool_call(
            FakeToolCallRequest(), success_handler
        )
    )
    assert captured == [
        ("deepclaw_tool_execution_started", {"tool_call_id": "call_ontology"}),
        (
            "deepclaw_tool_execution_finished",
            {"tool_call_id": "call_ontology", "status": "success"},
        ),
    ]

    captured.clear()

    async def failure_handler(request):
        """抛出工具执行异常。

        Args:
            request: 当前工具调用请求。
        """
        _ = request
        raise RuntimeError("工具执行失败")

    result = asyncio.run(
        common.BusinessMiddleware().awrap_tool_call(
            FakeToolCallRequest(), failure_handler
        )
    )
    assert result.status == "error"
    assert captured == [
        ("deepclaw_tool_execution_started", {"tool_call_id": "call_ontology"}),
        (
            "deepclaw_tool_execution_finished",
            {"tool_call_id": "call_ontology", "status": "error"},
        ),
    ]