import asyncio
from types import SimpleNamespace

from langchain.agents.middleware import SummarizationMiddleware
from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage

import deepclaw.middleware.context_compression as compression_module


def test_context_compression_emits_running_and_completed(monkeypatch):
    """验证上下文压缩会发送前端可消费的开始和完成事件。

    Args:
        monkeypatch: pytest 提供的运行时替换工具。
    """
    events = []

    async def fake_dispatch(name, payload, *, config):
        events.append((name, payload, config))

    async def fake_parent(self, state, runtime):
        return {
            "messages": [
                RemoveMessage(id="__remove_all__"),
                HumanMessage(content="压缩后的摘要", id="summary"),
                state["messages"][-1],
            ]
        }

    token_counts = iter([900, 300])
    middleware = object.__new__(compression_module.ContextCompressionMiddleware)
    middleware.token_counter = lambda messages: next(token_counts)

    monkeypatch.setattr(compression_module, "adispatch_custom_event", fake_dispatch)
    monkeypatch.setattr(compression_module, "get_config", lambda: {"metadata": {"test": True}})
    monkeypatch.setattr(
        compression_module.ContextCompressionMiddleware,
        "_should_summarize",
        lambda self, messages, total_tokens: True,
    )
    monkeypatch.setattr(
        compression_module.ContextCompressionMiddleware,
        "_determine_cutoff_index",
        lambda self, messages: 1,
    )
    monkeypatch.setattr(SummarizationMiddleware, "abefore_model", fake_parent)

    state = {
        "messages": [
            HumanMessage(content="旧问题", id="old-user"),
            AIMessage(content="旧回答", id="old-ai"),
        ]
    }
    asyncio.run(middleware.abefore_model(state, None))

    assert [event[0] for event in events] == [
        "context_compression",
        "context_compression",
    ]
    assert events[0][1]["status"] == "running"
    assert events[0][1]["before_tokens"] == 900
    assert events[1][1]["status"] == "completed"
    assert events[1][1]["before_tokens"] == 900
    assert events[1][1]["after_tokens"] == 300

def test_manual_compaction_builds_replacement_state(monkeypatch):
    """验证手动压缩会保留最近消息并生成可写回状态的替换结果。

    Args:
        monkeypatch: pytest 提供的运行时替换工具。
    """
    token_counts = iter([900, 300])
    middleware = object.__new__(compression_module.ContextCompressionMiddleware)
    middleware.token_counter = lambda messages: next(token_counts)

    monkeypatch.setattr(middleware, "_ensure_message_ids", lambda messages: None)
    monkeypatch.setattr(middleware, "_determine_cutoff_index", lambda messages: 1)

    async def fake_summary(messages):
        return "summary"

    monkeypatch.setattr(middleware, "_acreate_summary", fake_summary)
    messages = [
        HumanMessage(content="old", id="old"),
        AIMessage(content="recent", id="recent"),
    ]
    result = asyncio.run(middleware.acompact_messages(messages))

    assert result is not None
    update, before_tokens, after_tokens = result
    assert before_tokens == 900
    assert after_tokens == 300
    assert isinstance(update["messages"][0], RemoveMessage)
    assert getattr(update["messages"][1], "content", "") != ""
    assert update["messages"][-1].id == "recent"


def test_compact_agui_thread_writes_checkpoint(monkeypatch):
    """验证手动压缩接口会把压缩结果写回 Thread 检查点。

    Args:
        monkeypatch: pytest 提供的运行时替换工具。
    """
    import deepclaw.web_backend.common.agui_runs as runs_module

    captured = {}

    class FakeMiddleware:
        def __init__(self, **kwargs):
            captured["middleware_kwargs"] = kwargs

        async def acompact_messages(self, messages):
            return {"messages": [HumanMessage(content="summary", id="summary")]}, 500, 120

    class FakeGraph:
        async def aget_state(self, config):
            return SimpleNamespace(values={"messages": [HumanMessage(content="old", id="old")]})

        async def aupdate_state(self, config, update):
            captured["config"] = config
            captured["update"] = update

    async def fake_get_thread(store, thread_id, user_id):
        return SimpleNamespace(agent_id="agent")

    monkeypatch.setattr(runs_module, "ContextCompressionMiddleware", FakeMiddleware)
    monkeypatch.setattr(runs_module, "get_or_backfill_thread", fake_get_thread)
    monkeypatch.setattr(runs_module, "_actor_user_id", lambda actor: "user-1")

    result = asyncio.run(runs_module.compact_agui_thread(
        object(),
        FakeGraph(),
        "thread-1",
        object(),
        object(),
    ))

    assert result == {"compacted": True, "before_tokens": 500, "after_tokens": 120}
    assert captured["config"] == {"configurable": {"thread_id": "thread-1"}}
    assert captured["update"]["messages"][0].id == "summary"
