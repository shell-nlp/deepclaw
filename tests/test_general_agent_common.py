"""通用 Agent 公共能力测试。"""

from __future__ import annotations

from deepclaw.agents.general.agent import GeneralAgent


def test_general_agent_exposes_common_middleware() -> None:
    """验证通用中间件包含运行时所需的基础能力。

    HumanInTheLoopMiddleware 属于公共中间件：南阳天气与 ask_user 需要走标准
    HITL 中断，由 RUN_FINISHED.outcome 暴露给前端审批。

    Args:
        无。
    """
    common_names = [
        type(middleware).__name__
        for middleware in GeneralAgent.get_common_middleware()
    ]

    assert {
        "RecommendedQuestionsMiddleware",
        "BusinessMiddleware",
        "CronMiddleware",
        "MCPMiddleware",
        "DeviceToolsMiddleware",
        "HumanInTheLoopMiddleware",
        "ChartMiddleware",
    } == set(common_names)


def test_general_agent_exposes_common_tools() -> None:
    """验证通用工具集合覆盖天气、提问与知识库检索。

    Args:
        无。
    """
    common_tool_names = {
        getattr(tool, "name", "") for tool in GeneralAgent.get_common_tools()
    }

    assert {"get_weather", "ask_user", "retrieve_context"} == common_tool_names


def test_general_agent_build_agent_uses_class_level_tools() -> None:
    """验证 build_agent 只接收运行期存储，工具由类方法统一提供。

    Args:
        无。
    """
    signature = __import__("inspect").signature(GeneralAgent.build_agent)

    assert set(signature.parameters) == {"checkpointer", "store", "runtime_mode", "backend_type"}
    assert signature.parameters["checkpointer"].default is None
    assert signature.parameters["store"].default is None
    assert signature.parameters["runtime_mode"].default is None
    assert signature.parameters["backend_type"].default is None
    assert not hasattr(GeneralAgent, "get_agent_tools")


def test_general_agent_exposes_knowledge_retrieval_tool() -> None:
    """通用 Agent 以工具方式支持知识库检索。

    Args:
        无。
    """
    common_tool_names = {
        getattr(tool, "name", "") for tool in GeneralAgent.get_common_tools()
    }

    assert "retrieve_context" in common_tool_names


def test_general_agent_accepts_index_names_state() -> None:
    """通用 Agent 需要接收知识库开关与 index_names，retrieve_context 才能按库检索。

    Args:
        无。
    """
    assert "knowledge_enabled" in GeneralAgent.allowed_state_keys
    assert "index_names" in GeneralAgent.allowed_state_keys


def test_general_agent_attaches_skill_selection_only_in_deep_mode(monkeypatch) -> None:
    """验证技能选择中间件只在深度模式装配。

    Args:
        monkeypatch: pytest 环境替换工具。
    """
    import deepclaw.agents.general.agent as agent_module
    import deepclaw.middleware.context_compression as compression_module
    from deepclaw.middleware import SkillSelectionMiddleware
    from deepclaw.middleware.background_tasks import BackgroundTaskMiddleware

    captured = {}

    class DummyModel:
        tags = []

    class DummyCompressionMiddleware:
        def __init__(self, **kwargs):
            """忽略上下文压缩中间件构造参数。

            Args:
                **kwargs: 中间件构造参数。
            """

    def fake_create_agent(**kwargs):
        """记录轻量模式装配的中间件。

        Args:
            **kwargs: 创建 React Agent 的参数。
        """
        captured["middleware"] = kwargs["middleware"]
        return object()

    def fake_create_deep_agent(**kwargs):
        """记录深度模式装配的中间件。

        Args:
            **kwargs: 创建 DeepAgent 的参数。
        """
        captured["middleware"] = kwargs["middleware"]
        return object()

    monkeypatch.setattr("langchain.agents.create_agent", fake_create_agent)
    monkeypatch.setattr("deepagents.create_deep_agent", fake_create_deep_agent)
    monkeypatch.setattr(
        compression_module,
        "ContextCompressionMiddleware",
        DummyCompressionMiddleware,
    )
    monkeypatch.setattr(agent_module, "get_chat_model", lambda: DummyModel())
    monkeypatch.setattr(agent_module.settings, "USE_COPILOTKIT", False)
    monkeypatch.setattr(agent_module.settings, "USE_TOOL_SEARCH", False)
    monkeypatch.setattr(agent_module.settings, "BACKEND_TYPE", "local_shell")

    agent_module.GeneralAgent.build_agent(
        runtime_mode="deep",
        backend_type="local_shell",
    )
    assert any(
        isinstance(middleware, SkillSelectionMiddleware)
        for middleware in captured["middleware"]
    )
    assert any(
        isinstance(middleware, BackgroundTaskMiddleware)
        for middleware in captured["middleware"]
    )

    agent_module.GeneralAgent.build_agent(
        runtime_mode="standard",
        backend_type="local_shell",
    )
    assert not any(
        isinstance(middleware, SkillSelectionMiddleware)
        for middleware in captured["middleware"]
    )
    assert not any(
        isinstance(middleware, BackgroundTaskMiddleware)
        for middleware in captured["middleware"]
    )


def test_rag_agent_does_not_attach_skill_selection(monkeypatch) -> None:
    """验证 RAG Agent 不装配技能选择中间件且不接收 selected_skills。

    Args:
        monkeypatch: pytest 环境替换工具。
    """
    import deepclaw.utils as utils_module
    from deepclaw.agents.rag.agent import RagAgent
    from deepclaw.middleware import SkillSelectionMiddleware

    captured = {}

    class DummyModel:
        tags = []

    def fake_create_agent(**kwargs):
        """记录 RAG Agent 装配的中间件。

        Args:
            **kwargs: 创建 Agent 的参数。
        """
        captured["middleware"] = kwargs["middleware"]
        return object()

    monkeypatch.setattr("langchain.agents.create_agent", fake_create_agent)
    monkeypatch.setattr(
        utils_module,
        "get_chat_model",
        lambda *args, **kwargs: DummyModel(),
    )

    RagAgent.build_agent()

    assert not any(
        isinstance(middleware, SkillSelectionMiddleware)
        for middleware in captured["middleware"]
    )
    assert "selected_skills" not in RagAgent.allowed_state_keys
