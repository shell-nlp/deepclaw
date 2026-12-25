import asyncio

import pytest

from deepclaw.web_backend.channels.models import AgentEvent, ChannelMessage


class FakeAdapter:
    def __init__(self):
        self.sent: list[tuple[ChannelMessage, str]] = []
        self.edits: list[tuple[str, str]] = []

    async def send_message(self, message: ChannelMessage, text: str) -> str:
        self.sent.append((message, text))
        return f"reply_{len(self.sent)}"

    async def edit_message(self, reply_message_id: str, text: str) -> None:
        self.edits.append((reply_message_id, text))


class FakeTypingAdapter(FakeAdapter):
    supports_message_stream = False

    def __init__(self):
        super().__init__()
        self.typing_events: list[tuple[ChannelMessage, bool]] = []

    async def start_typing(self, message: ChannelMessage) -> None:
        self.typing_events.append((message, True))

    async def stop_typing(self, message: ChannelMessage) -> None:
        self.typing_events.append((message, False))


class FakeRichAdapter(FakeAdapter):
    supports_reply_state = True

    def __init__(self):
        super().__init__()
        self.states: list[dict] = []

    async def start_state(self, message: ChannelMessage, state) -> str:
        self.sent.append((message, state.text))
        self.states.append(state.model_dump())
        return f"reply_{len(self.sent)}"

    async def update_state(self, reply_message_id: str, state) -> None:
        self.states.append(state.model_dump())


async def events(*items: AgentEvent):
    for item in items:
        yield item


@pytest.fixture
def message():
    return ChannelMessage(
        channel="feishu",
        message_id="msg_1",
        channel_user_id="ou_1",
        channel_conversation_id="chat_a",
        text="hello",
    )


def test_final_mode_sends_one_complete_reply(message):
    from deepclaw.web_backend.channels.dispatcher import ResponseDispatcher

    adapter = FakeAdapter()
    dispatcher = ResponseDispatcher()

    async def run():
        await dispatcher.dispatch(
            adapter=adapter,
            message=message,
            reply_mode="final",
            events=events(
                AgentEvent(event="token", data={"token": "hello"}),
                AgentEvent(event="tool_calls", data={"tool_calls": [{"name": "x"}]}),
                AgentEvent(event="token", data={"token": " world"}),
            ),
        )

    asyncio.run(run())

    assert adapter.sent == [(message, "hello world")]
    assert adapter.edits == []


def test_final_mode_falls_back_to_messages_snapshot(message):
    """没有文本增量时用消息快照兜底发送助手文本。"""
    from deepclaw.web_backend.channels.dispatcher import ResponseDispatcher

    adapter = FakeAdapter()
    dispatcher = ResponseDispatcher()

    async def run():
        await dispatcher.dispatch(
            adapter=adapter,
            message=message,
            reply_mode="final",
            events=events(
                AgentEvent(
                    event="messages_snapshot",
                    data={
                        "messages": [
                            {"id": "m1", "role": "user", "content": "hello"},
                            {"id": "m2", "role": "assistant", "content": "快照回复"},
                        ]
                    },
                ),
            ),
        )

    asyncio.run(run())

    assert adapter.sent[-1][1] == "快照回复"


def test_streaming_mode_edits_a_single_channel_message(message):
    from deepclaw.web_backend.channels.dispatcher import ResponseDispatcher

    adapter = FakeAdapter()
    dispatcher = ResponseDispatcher(min_interval_seconds=999, min_chars=5)

    async def run():
        await dispatcher.dispatch(
            adapter=adapter,
            message=message,
            reply_mode="streaming",
            events=events(
                AgentEvent(event="token", data={"token": "hi"}),
                AgentEvent(event="token", data={"token": " there"}),
            ),
        )

    asyncio.run(run())

    assert len(adapter.sent) == 1
    assert adapter.sent[0] == (message, "正在处理...")
    assert adapter.edits[-1] == ("reply_1", "hi there")


def test_streaming_mode_renders_reasoning_and_tool_calls_in_one_message(message):
    """支持回复状态的渠道在同一条消息内展示思考、工具与正文。"""
    from deepclaw.web_backend.channels.dispatcher import ResponseDispatcher

    adapter = FakeRichAdapter()
    dispatcher = ResponseDispatcher(min_interval_seconds=0, min_chars=1)

    async def run():
        await dispatcher.dispatch(
            adapter=adapter,
            message=message,
            reply_mode="streaming",
            events=events(
                AgentEvent(event="reasoning", data={"token": "先想一想"}),
                AgentEvent(event="tool_calls", data={"tool_calls": [{"id": "1", "name": "search"}]}),
                AgentEvent(event="tool_output", data={"tool_output": [{"content": "secret"}]}),
                AgentEvent(event="token", data={"token": "答案"}),
            ),
        )

    asyncio.run(run())

    assert len(adapter.sent) == 1
    assert adapter.sent[0] == (message, "正在处理...")
    final = adapter.states[-1]
    assert final["text"] == "答案"
    assert final["reasoning"] == "先想一想"
    assert final["tool_calls"] == [{"name": "search", "status": "completed"}]


def test_streaming_mode_displays_tool_progress_without_tool_output(message):
    """流式回复仅显示工具状态，不泄露工具原始输出。"""
    from deepclaw.web_backend.channels.dispatcher import ResponseDispatcher

    adapter = FakeAdapter()
    dispatcher = ResponseDispatcher(min_interval_seconds=999, min_chars=999)

    async def run():
        await dispatcher.dispatch(
            adapter=adapter,
            message=message,
            reply_mode="streaming",
            events=events(
                AgentEvent(event="tool_calls", data={"tool_calls": [{"name": "search"}]}),
                AgentEvent(event="tool_output", data={"tool_output": ["secret result"]}),
                AgentEvent(event="token", data={"token": "answer"}),
            ),
        )

    asyncio.run(run())

    assert adapter.edits == [
        ("reply_1", "正在调用工具：search"),
        ("reply_1", "工具已完成，正在整理结果..."),
        ("reply_1", "answer"),
    ]


def test_interrupt_sends_manual_confirmation_fallback(message):
    from deepclaw.web_backend.channels.dispatcher import ResponseDispatcher

    adapter = FakeAdapter()
    dispatcher = ResponseDispatcher()

    async def run():
        await dispatcher.dispatch(
            adapter=adapter,
            message=message,
            reply_mode="final",
            events=events(AgentEvent(event="__interrupt__", data={"__interrupt__": {}})),
        )

    asyncio.run(run())

    assert len(adapter.sent) == 1
    assert "需要人工确认" in adapter.sent[0][1]

