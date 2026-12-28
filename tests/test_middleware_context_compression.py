import asyncio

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