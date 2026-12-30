import asyncio
import json
import warnings
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from deepclaw.agent_registry import AgentRegistry
from deepclaw.web_backend.agui.router import (
    get_agent_runtime_cache,
    get_agui_run_store,
    get_checkpointer,
    get_langgraph_store,
    router as agui_router,
)
from deepclaw.web_backend.agent.run_store import InMemoryRunStore, RunState, ThreadState
from deepclaw.web_backend.auth.dependencies import CurrentActor, get_current_actor
from deepclaw.web_backend.common.agui_schemas import AgUiRunRequest


class FakeRunManager:
    """测试用统一 AG-UI Run 管理器。"""

    def __init__(self):
        self.created = None
        self.resumed = None
        self.input = None

    async def create(self, payload):
        """记录创建请求。

        Args:
            payload: AG-UI 输入。
        """
        self.created = payload
        return {
            "runId": payload.run_id,
            "threadId": payload.thread_id,
            "agentId": payload.agent_id or "agent",
            "status": "queued",
        }

    async def continue_run(self, run_id, payload, user_id=None):
        """记录恢复请求。

        Args:
            run_id: Run ID。
            payload: AG-UI 输入。
            user_id: 当前用户 ID。
        """
        self.resumed = (run_id, payload, user_id)
        return {
            "runId": run_id,
            "threadId": payload.thread_id,
            "agentId": payload.agent_id or "agent",
            "status": "queued",
        }

    async def get_input(self, run_id, user_id=None):
        """返回测试输入。

        Args:
            run_id: Run ID。
            user_id: 当前用户 ID。
        """
        return self.input


class FakeGraph:
    """提供最小 Thread 状态的图替身。"""

    async def aget_state(self, config):
        """返回固定对话消息。

        Args:
            config: LangGraph 运行配置。
        """
        return SimpleNamespace(
            values={
                "messages": [SimpleNamespace(id="message-1", content="你好")],
            }
        )

    async def aget_state_history(self, config):
        """返回空历史快照。

        Args:
            config: LangGraph 运行配置。
        """
        if False:
            yield None


class FakeRuntimeRegistry:
    """测试用智能体运行时注册表。"""

    def __init__(self, manager):
        self.manager = manager

    async def get_graph(self, request, agent, checkpointer, store, runtime_mode="standard", backend_type="local_shell"):
        """返回最小图替身。

        Args:
            request: 当前请求。
            agent: 智能体类。
            checkpointer: 检查点存储。
            store: 长期存储。
            runtime_mode: 当前运行模式。
            backend_type: 当前执行后端。
        """
        return FakeGraph()

    async def get_manager(self, request, agent, graph, run_store, runtime_mode="standard", backend_type="local_shell"):
        """返回测试 Run 管理器。

        Args:
            request: 当前请求。
            agent: 智能体类。
            graph: 图对象。
            run_store: Run 存储。
        """
        self.manager.runtime_mode = runtime_mode
        self.manager.backend_type = backend_type
        return self.manager


def build_client(*, manager=None, store=None):
    """构建统一 AG-UI 测试客户端。

    Args:
        manager: 可选测试 Run 管理器。
        store: 可选 Run 存储。
    """
    app = FastAPI()
    app.include_router(agui_router)
    app.state.agent_registry = AgentRegistry.discover()
    fake_manager = manager or FakeRunManager()
    run_store = store or InMemoryRunStore()
    app.dependency_overrides[get_agent_runtime_cache] = lambda: FakeRuntimeRegistry(
        fake_manager
    )
    app.dependency_overrides[get_agui_run_store] = lambda: run_store
    app.dependency_overrides[get_checkpointer] = lambda: None
    app.dependency_overrides[get_langgraph_store] = lambda: None
    app.dependency_overrides[get_current_actor] = lambda: CurrentActor(
        is_guest=False,
        user_id="test-user",
        email="test@example.com",
        role="user",
    )
    return TestClient(app), fake_manager, run_store


def payload(run_id="run-1", agent_id="rag", runtime_mode=None):
    """构造最小 AgUiRunRequest。

    Args:
        run_id: Run ID。
        agent_id: 智能体 ID。
    """
    body = {
        "agentId": agent_id,
        "threadId": "thread-1",
        "runId": run_id,
        "state": {"deep_thinking": True, "user_id": "spoofed"},
        "messages": [{"id": "message-1", "role": "user", "content": "hello"}],
        "tools": [],
        "context": [],
        "forwardedProps": {},
    }
    if runtime_mode:
        body["runtimeMode"] = runtime_mode
    return body


def create_run_state(*, agent_id="rag", status="finished"):
    """创建测试 Run 状态。

    Args:
        agent_id: 智能体 ID。
        status: Run 状态。
    """
    request = AgUiRunRequest.model_validate(payload(agent_id=agent_id))
    return RunState(
        run_id=request.run_id,
        thread_id=request.thread_id,
        input=request,
        owner_user_id="test-user",
        agent_id=agent_id,
        status=status,
    )


def test_list_agents_returns_agent_summaries():
    """验证智能体列表接口。"""
    client, _, _ = build_client()

    response = client.get("/api/agui/agents")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert body["items"][0]["id"] == "agent"
    assert body["items"][0]["default"] is True
    assert {item["id"] for item in body["items"]} == {"agent", "rag"}


def test_create_run_uses_top_level_agent_id_and_trusted_actor():
    """验证创建 Run 时使用顶层 agentId 并覆盖客户端 user_id。"""
    client, manager, _ = build_client()

    response = client.post("/api/agui/runs", json=payload(agent_id="rag"))

    assert response.status_code == 202
    assert response.json()["agentId"] == "rag"
    assert manager.created.agent_id == "rag"
    assert manager.created.state["user_id"] == "test-user"
    assert manager.created.state["deep_thinking"] is True


def test_create_run_binds_requested_runtime_mode():
    """验证新 Thread 使用请求中的运行模式。

    Args:
        无。
    """
    client, manager, _ = build_client()

    response = client.post(
        "/api/agui/runs",
        json=payload(agent_id="agent", runtime_mode="deep"),
    )

    assert response.status_code == 202
    assert manager.runtime_mode == "deep"


def test_rag_run_rejects_deep_runtime_mode():
    """验证 RAG Agent 不接受 deep 运行模式。

    Args:
        无。
    """
    client, _, _ = build_client()

    response = client.post(
        "/api/agui/runs",
        json=payload(agent_id="rag", runtime_mode="deep"),
    )

    assert response.status_code == 422


def test_create_run_keeps_index_names_and_drops_legacy_index_name():
    """RAG Run 只透传 index_names，历史字段 index_name 不再进入 state。"""
    client, manager, _ = build_client()
    body = payload(agent_id="rag")
    body["state"] = {
        "index_names": ["kb_a_passages", "kb_b_passages"],
        "index_name": "kb_a_passages",
    }

    response = client.post("/api/agui/runs", json=body)

    assert response.status_code == 202
    assert manager.created.state["index_names"] == [
        "kb_a_passages",
        "kb_b_passages",
    ]
    assert "index_name" not in manager.created.state


def test_create_run_keeps_knowledge_toggle_for_general_agent():
    """通用 Agent Run 显式保留知识库关闭状态，便于覆盖线程历史状态。"""
    client, manager, _ = build_client()
    body = payload(agent_id="agent")
    body["state"] = {"knowledge_enabled": False, "index_names": []}

    response = client.post("/api/agui/runs", json=body)

    assert response.status_code == 202
    assert manager.created.state["knowledge_enabled"] is False
    assert manager.created.state["index_names"] == []


def test_create_run_validates_selected_skills(monkeypatch):
    """验证创建 Run 时对选中技能进行规范化与启用范围校验。"""
    from deepclaw.web_backend.skills.service import skill_manager

    async def fake_list_skills(*, user_id, search=None):
        """返回测试用技能清单。

        Args:
            user_id: 当前用户 ID。
            search: 可选搜索词。
        """
        assert user_id == "test-user"
        return SimpleNamespace(
            items=[
                SimpleNamespace(skill_name="shared", enabled=True),
                SimpleNamespace(skill_name="personal", enabled=True),
                SimpleNamespace(skill_name="disabled", enabled=False),
            ]
        )

    monkeypatch.setattr(skill_manager, "list_skills", fake_list_skills)
    client, manager, _ = build_client()
    body = payload(agent_id="agent", runtime_mode="deep")
    body["state"] = {"selected_skills": ["personal", " shared ", "personal"]}

    response = client.post("/api/agui/runs", json=body)

    assert response.status_code == 202
    assert manager.created.state["selected_skills"] == ["personal", "shared"]

    empty = client.post(
        "/api/agui/runs",
        json=payload(agent_id="agent", runtime_mode="deep"),
    )
    assert empty.status_code == 202
    assert manager.created.state["selected_skills"] == []

    for invalid in (["disabled"], ["missing"], ["unknown", "personal"]):
        body["state"] = {"selected_skills": invalid}
        rejected = client.post("/api/agui/runs", json=body)
        assert rejected.status_code == 422
        assert "技能不存在、已停用或无权使用" in rejected.json()["detail"]

    body["state"] = {"selected_skills": "personal"}
    assert client.post("/api/agui/runs", json=body).status_code == 422

    standard = payload(agent_id="agent")
    standard["state"] = {"selected_skills": ["personal"]}
    standard_response = client.post("/api/agui/runs", json=standard)
    assert standard_response.status_code == 202
    assert "selected_skills" not in manager.created.state

    rag = payload(agent_id="rag")
    rag["state"] = {"selected_skills": ["personal"]}
    rag_response = client.post("/api/agui/runs", json=rag)
    assert rag_response.status_code == 202
    assert "selected_skills" not in manager.created.state


def test_create_run_rejects_unknown_agent():
    """验证未知 agentId 返回 422。"""
    client, _, _ = build_client()

    response = client.post("/api/agui/runs", json=payload(agent_id="missing"))

    assert response.status_code == 422


def test_run_snapshot_events_resume_and_cancel():
    """验证 Run Snapshot、事件、恢复和取消端点。"""
    store = InMemoryRunStore()

    async def seed():
        state = create_run_state(agent_id="rag", status="finished")
        assert await store.create_run(state)
        await store.append_event(
            "run-1",
            'data: {"type":"RUN_STARTED"}\n\n',
        )

    asyncio.run(seed())
    client, manager, _ = build_client(store=store)

    snapshot = client.get("/api/agui/runs/run-1")
    assert snapshot.status_code == 200
    assert snapshot.json()["status"] == "finished"
    assert snapshot.json()["agentId"] == "rag"

    events = client.get("/api/agui/runs/run-1/events")
    assert events.status_code == 200
    assert "RUN_STARTED" in events.text

    resumed = client.post(
        "/api/agui/runs/run-1/resume",
        json=payload(agent_id="rag"),
    )
    assert resumed.status_code == 202
    assert manager.resumed[0] == "run-1"

    cancelled = client.post("/api/agui/runs/run-1/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["runId"] == "run-1"


def test_resume_accepts_standard_agui_resume_entry():
    """验证 /resume 接受顶层 resume[] 和 interruptId。"""
    store = InMemoryRunStore()
    state = create_run_state(agent_id="rag")
    asyncio.run(store.create_run(state))
    client, manager, _ = build_client(store=store)
    body = payload(agent_id="rag")
    body["resume"] = [
        {
            "interruptId": "interrupt-1",
            "status": "resolved",
            "payload": {"decisions": [{"type": "approve"}]},
        }
    ]

    response = client.post("/api/agui/runs/run-1/resume", json=body)

    assert response.status_code == 202
    _, payload_value, _ = manager.resumed
    assert payload_value.resume[0].interrupt_id == "interrupt-1"
    assert payload_value.resume[0].payload == {
        "decisions": [{"type": "approve"}]
    }


def test_resume_rejects_agent_switch():
    """验证 resume 不允许切换 Run 的 agentId。"""
    store = InMemoryRunStore()

    async def seed():
        assert await store.create_run(create_run_state(agent_id="rag"))

    asyncio.run(seed())
    client, _, _ = build_client(store=store)

    response = client.post(
        "/api/agui/runs/run-1/resume",
        json=payload(agent_id="agent"),
    )

    assert response.status_code == 409


def test_run_manager_injects_auth_user_and_syncs_skills(monkeypatch, tmp_path):
    """验证 Run 启动前注入认证用户，并在 store 后端下把技能同步进该用户命名空间。"""
    from langgraph.store.memory import InMemoryStore

    from deepclaw.agents.general import utils as general_utils
    from deepclaw.settings import settings
    from deepclaw.web_backend.agent.run_manager import (
        LANGGRAPH_AUTH_USER_KEY,
        AgentRunManager,
    )

    from deepclaw.web_backend.skills.service import skill_manager
    from deepclaw.web_backend.skills.store import SkillPreferenceStore

    skills_dir = tmp_path / "shared_skills"
    (skills_dir / "demo").mkdir(parents=True)
    (skills_dir / "demo" / "SKILL.md").write_text("# demo", encoding="utf-8")
    preference_store = SkillPreferenceStore(
        f"sqlite:///{(tmp_path / 'skill_preferences.db').as_posix()}"
    )
    monkeypatch.setattr(skill_manager, "SKILLS_ROOT", skills_dir)
    monkeypatch.setattr(skill_manager, "USER_SKILLS_ROOT", tmp_path / "user_skills")
    monkeypatch.setattr(skill_manager, "RUNTIME_ROOT", tmp_path / "skill_runtime")
    monkeypatch.setattr(skill_manager, "_preference_store", preference_store)
    monkeypatch.setattr(settings, "BACKEND_TYPE", "store")

    langgraph_store = InMemoryStore()

    async def scenario():
        manager = AgentRunManager(
            graph=None,
            store=InMemoryRunStore(),
            agent_id="agent",
            langgraph_store=langgraph_store,
        )
        try:
            config = manager._run_config("alice")
            await manager._prepare_langgraph_store("alice")
            return config
        finally:
            await manager.close()
            await preference_store.close()

    config = asyncio.run(scenario())

    assert config["configurable"][LANGGRAPH_AUTH_USER_KEY].identity == "alice"
    keys = sorted(
        item.key
        for item in langgraph_store.search(general_utils.user_namespace("alice"))
    )
    assert keys == [f"{general_utils.SKILLS_VIRTUAL_ROOT}/demo/SKILL.md"]


def test_run_tool_keeps_server_identity_without_injecting_runtime_context():
    """验证实际工具调用保留用户身份，并且运行上下文符合工具声明。"""
    from langchain.agents import create_agent
    from langchain.tools import ToolRuntime
    from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
    from langchain_core.messages import AIMessage
    from langgraph.checkpoint.memory import InMemorySaver

    from deepclaw.web_backend.agent.run_manager import AgentRunManager

    observed = []

    def inspect_runtime(runtime: ToolRuntime[None]) -> str:
        """记录工具收到的运行上下文和服务端身份。

        Args:
            runtime: LangGraph 提供的工具运行环境。
        """
        observed.append((runtime.context, runtime.server_info.user.identity))
        return "ok"

    class ToolModel(FakeMessagesListChatModel):
        """发出一次工具调用后生成最终回答。"""

        def bind_tools(self, tools, **kwargs):
            """为测试返回支持工具调用的模型。

            Args:
                tools: 智能体提供的工具。
                **kwargs: 绑定参数。
            """
            return self

    async def scenario():
        """使用正常 Run 入口执行一轮带工具的对话。"""
        graph = create_agent(
            ToolModel(responses=[
                AIMessage(content="", tool_calls=[{"name": "inspect_runtime", "id": "call-1", "args": {}}]),
                AIMessage(content="done"),
            ]),
            tools=[inspect_runtime],
            checkpointer=InMemorySaver(),
        )
        store = InMemoryRunStore()
        manager = AgentRunManager(graph, store=store)
        run_input = AgUiRunRequest.model_validate(payload()).model_copy(update={"state": {"user_id": "alice"}})
        try:
            await manager.create(run_input)
            frames = [frame async for frame in manager.events(run_input.run_id, user_id="alice")]
            assert any("TOOL_CALL_RESULT" in frame for frame in frames)
            assert any("RUN_FINISHED" in frame for frame in frames)
        finally:
            await manager.close()

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        asyncio.run(scenario())
    assert observed == [(None, "alice")]
    assert not any("PydanticSerializationUnexpectedValue" in str(w.message) for w in caught)


@pytest.mark.parametrize("step_limit", [None, 25])
def test_agui_tool_loop_respects_execution_step_limit(step_limit):
    """验证长工具链可完成，达到显式上限时流和快照都标记失败。

    Args:
        step_limit: 可选的 LangGraph 执行步数上限。
    """
    from langchain.agents import create_agent
    from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
    from langchain_core.messages import AIMessage
    from langgraph.checkpoint.memory import InMemorySaver

    from deepclaw.web_backend.agent.run_manager import AgentRunManager

    def check_step() -> str:
        """返回测试工具结果。"""
        return "ok"

    class ToolModel(FakeMessagesListChatModel):
        """逐次发出预设的工具调用。"""

        def bind_tools(self, tools, **kwargs):
            """模拟绑定工具后的模型。

            Args:
                tools: 智能体提供的工具。
                **kwargs: 工具绑定配置。
            """
            return self

    async def scenario():
        """通过 Run 管理器执行同一条多轮工具链。"""
        responses = [
            AIMessage(content="", tool_calls=[{"name": "check_step", "id": f"call-{i}", "args": {}}])
            for i in range(15)
        ]
        graph = create_agent(
            ToolModel(responses=[*responses, AIMessage(content="done")]),
            tools=[check_step],
            checkpointer=InMemorySaver(),
        )
        store = InMemoryRunStore()
        config = {"recursion_limit": step_limit} if step_limit is not None else None
        manager = AgentRunManager(graph, config=config, store=store)
        run_input = AgUiRunRequest.model_validate(payload())
        try:
            await manager.create(run_input)
            frames = [json.loads(frame.removeprefix("data: ")) async for _, frame in store.subscribe(run_input.run_id)]
            snapshot = await manager.get_snapshot(run_input.run_id)
            if step_limit is None:
                assert sum(frame["type"] == "TOOL_CALL_RESULT" for frame in frames) == 15
                assert frames[-1]["type"] == "RUN_FINISHED"
                assert snapshot["status"] == "finished"
            else:
                assert frames[-1]["type"] == "RUN_ERROR"
                assert frames[-1]["code"] == "GRAPH_RECURSION_LIMIT"
                assert snapshot["status"] == "error"
        finally:
            await manager.close()

    asyncio.run(scenario())

def test_thread_state_repairs_legacy_rag_runtime_mode():
    """验证历史 rag/deep Thread 打开时自动修复为 standard。

    Args:
        无。
    """
    store = InMemoryRunStore()

    async def seed():
        """写入旧版本遗留的 Thread 记录。

        Args:
            无。
        """
        await store.create_thread(
            ThreadState(
                thread_id="thread-1",
                owner_user_id="test-user",
                agent_id="rag",
                runtime_mode="deep",
                title="你好",
            )
        )

    asyncio.run(seed())
    client, _, _ = build_client(store=store)

    response = client.get("/api/agui/threads/thread-1/state")

    assert response.status_code == 200
    assert response.json()["runtime_mode"] == "standard"
    thread = asyncio.run(store.get_thread("thread-1", user_id="test-user"))
    assert thread is not None
    assert thread.runtime_mode == "standard"


def test_list_threads_repairs_legacy_rag_runtime_mode():
    """验证历史列表返回前会修复不兼容的运行模式。

    Args:
        无。
    """
    store = InMemoryRunStore()

    async def seed():
        """写入旧版本遗留的 Thread 记录。

        Args:
            无。
        """
        await store.create_thread(
            ThreadState(
                thread_id="thread-1",
                owner_user_id="test-user",
                agent_id="rag",
                runtime_mode="deep",
                title="你好",
            )
        )

    asyncio.run(seed())
    client, _, _ = build_client(store=store)

    response = client.get("/api/agui/threads")

    assert response.status_code == 200
    items = response.json()["items"]
    assert items[0]["runtimeMode"] == "standard"
    thread = asyncio.run(store.get_thread("thread-1", user_id="test-user"))
    assert thread is not None
    assert thread.runtime_mode == "standard"


def test_create_run_repairs_legacy_rag_runtime_mode():
    """验证旧 rag/deep Thread 再次发送消息时回退为 standard。

    Args:
        无。
    """
    store = InMemoryRunStore()

    async def seed():
        """写入旧版本遗留的 Thread 记录。

        Args:
            无。
        """
        await store.create_thread(
            ThreadState(
                thread_id="thread-1",
                owner_user_id="test-user",
                agent_id="rag",
                runtime_mode="deep",
                title="你好",
            )
        )

    asyncio.run(seed())
    client, manager, _ = build_client(store=store)

    response = client.post("/api/agui/runs", json=payload(agent_id="rag"))

    assert response.status_code == 202
    assert manager.runtime_mode == "standard"
    thread = asyncio.run(store.get_thread("thread-1", user_id="test-user"))
    assert thread is not None
    assert thread.runtime_mode == "standard"