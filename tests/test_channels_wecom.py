import asyncio
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from deepclaw.web_backend.auth.dependencies import CurrentActor, get_current_actor
from deepclaw.web_backend.channels.models import ChannelBinding
from deepclaw.web_backend.channels.store import ChannelStore


class FakeWeComClient:
    def __init__(self):
        self.calls: list[dict] = []

    async def reply_stream(self, *, req_id: str, stream_id: str, content: str, finish: bool = False):
        self.calls.append(
            {
                "req_id": req_id,
                "stream_id": stream_id,
                "content": content,
                "finish": finish,
            }
        )


class FakeWebSocket:
    """内存 WebSocket，按企业微信协议自动回复认证与回执帧。"""

    def __init__(self, *, auth_errcode: int = 0):
        self.sent: list[dict] = []
        self.incoming: asyncio.Queue[str | None] = asyncio.Queue()
        self.closed = False
        self.auth_errcode = auth_errcode

    async def send(self, raw: str) -> None:
        frame = json.loads(raw)
        self.sent.append(frame)
        if frame["cmd"] == "aibot_subscribe":
            self.request_id = frame["headers"]["req_id"]
            self.incoming.put_nowait(
                json.dumps(
                    {
                        "headers": {"req_id": frame["headers"]["req_id"]},
                        "errcode": self.auth_errcode,
                        "errmsg": "ok" if self.auth_errcode == 0 else "invalid",
                    }
                )
            )
        elif frame["cmd"] in {"aibot_respond_msg", "ping"}:
            self.incoming.put_nowait(
                json.dumps(
                    {
                        "headers": {"req_id": frame["headers"]["req_id"]},
                        "errcode": 0,
                        "errmsg": "ok",
                    }
                )
            )

    async def recv(self) -> str:
        item = await self.incoming.get()
        if item is None:
            raise ConnectionError("socket closed")
        return item

    async def close(self) -> None:
        self.closed = True
        self.incoming.put_nowait(None)


def build_wecom_binding(**overrides) -> ChannelBinding:
    payload = {
        "id": 3,
        "channel": "wecom",
        "owner_user_id": "user_1",
        "manager_user_id": "user_1",
        "credentials": {"bot_id": "bot_1", "secret": "secret_1"},
        "config": {"streaming": True},
    }
    payload.update(overrides)
    return ChannelBinding(**payload)


def wecom_callback_frame(**body_overrides) -> dict:
    body = {
        "msgid": "msg_1",
        "aibotid": "bot_1",
        "chattype": "single",
        "from": {"userid": "zhangsan"},
        "msgtype": "text",
        "text": {"content": "你好"},
    }
    body.update(body_overrides)
    return {
        "cmd": "aibot_msg_callback",
        "headers": {"req_id": "req_1"},
        "body": body,
    }


def test_wecom_adapter_parses_text_and_group_frames():
    """企业微信回调帧会解析出用户、会话与文本并继承流式配置。"""
    from deepclaw.web_backend.channels.wecom.adapter import WeComAdapter

    adapter = WeComAdapter(binding=build_wecom_binding())
    direct = asyncio.run(adapter.parse_event(wecom_callback_frame()))

    assert direct.channel == "wecom"
    assert direct.message_id == "msg_1"
    assert direct.channel_user_id == "zhangsan"
    assert direct.channel_conversation_id == "zhangsan"
    assert direct.text == "你好"
    assert direct.reply_mode == "streaming"
    assert direct.binding_id == 3
    assert direct.raw == {"req_id": "req_1", "chatid": "", "from_userid": "zhangsan"}

    group = asyncio.run(
        adapter.parse_event(
            wecom_callback_frame(chattype="group", chatid="chat_group_1")
        )
    )
    assert group.channel_conversation_id == "chat_group_1"


def test_wecom_adapter_extracts_mixed_text_and_defaults_to_final_mode():
    """图文混排只拼接文本项，未开启流式配置时使用最终回复模式。"""
    from deepclaw.web_backend.channels.wecom.adapter import WeComAdapter

    adapter = WeComAdapter(binding=build_wecom_binding(config={"streaming": False}))
    frame = wecom_callback_frame(
        msgtype="mixed",
        mixed={
            "msg_item": [
                {"msgtype": "text", "text": {"content": "第一段"}},
                {"msgtype": "image", "image": {"url": "https://example.test/a.png"}},
                {"msgtype": "text", "text": {"content": "第二段"}},
            ]
        },
    )

    message = asyncio.run(adapter.parse_event(frame))

    assert message.text == "第一段第二段"
    assert message.message_type == "mixed"
    assert message.reply_mode == "final"


def test_wecom_adapter_streams_reasoning_and_tool_calls_in_one_stream():
    """流式回复在同一 stream_id 中依次渲染思考、工具与正文。"""
    from deepclaw.web_backend.channels.models import ChannelMessage, ReplyState, ToolCallState
    from deepclaw.web_backend.channels.wecom.adapter import WeComAdapter

    client = FakeWeComClient()
    adapter = WeComAdapter(binding=build_wecom_binding(), client=client)
    message = ChannelMessage(
        channel="wecom",
        message_id="msg_1",
        channel_user_id="zhangsan",
        channel_conversation_id="zhangsan",
        binding_id=3,
        text="你好",
        raw={"req_id": "req_1"},
    )

    async def run():
        reply_id = await adapter.start_state(message, ReplyState(text="正在处理..."))
        await adapter.update_state(
            reply_id,
            ReplyState(
                text="答案",
                reasoning="先想一想",
                tool_calls=[ToolCallState(name="search", status="completed")],
            ),
        )
        await adapter.finish_message(reply_id, "最终答案")

    asyncio.run(run())

    assert [call["finish"] for call in client.calls] == [False, False, True]
    assert all(call["req_id"] == "req_1" for call in client.calls)
    assert len({call["stream_id"] for call in client.calls}) == 1
    assert client.calls[0]["content"] == "正在处理..."
    assert "**思考过程**\n\n先想一想" in client.calls[1]["content"]
    assert "**工具调用**\n- `search` · 已完成" in client.calls[1]["content"]
    assert client.calls[1]["content"].endswith("答案")
    assert "**思考过程**" in client.calls[2]["content"]
    assert client.calls[2]["content"].endswith("最终答案")


def test_wecom_adapter_sends_final_reply_once_and_keeps_stable_stream_id():
    """非流式回复一次结束，并且补发复用同一个 stream_id。"""
    from deepclaw.web_backend.channels.models import ChannelMessage
    from deepclaw.web_backend.channels.wecom.adapter import WeComAdapter

    client = FakeWeComClient()
    adapter = WeComAdapter(binding=build_wecom_binding(), client=client)
    message = ChannelMessage(
        channel="wecom",
        message_id="msg_9",
        channel_user_id="zhangsan",
        channel_conversation_id="zhangsan",
        text="你好",
        raw={"req_id": "req_9"},
    )

    first_id = asyncio.run(adapter.send_message(message, "第一次"))
    second_id = asyncio.run(adapter.send_message_once(message, "补发", "delivery_1"))

    assert first_id == second_id
    assert [call["finish"] for call in client.calls] == [True, True]
    assert [call["content"] for call in client.calls] == ["第一次", "补发"]
    assert client.calls[0]["stream_id"] == client.calls[1]["stream_id"]


def test_wecom_render_truncates_oversized_markdown_by_bytes():
    """超长回复按字节截断，且不产生非法字符。"""
    from deepclaw.web_backend.channels.wecom.adapter import render_reply_content

    content = render_reply_content("答案" * 5000)

    assert len(content.encode("utf-8")) <= 20000
    assert "答案" in content


def test_wecom_client_authenticates_replies_and_yields_callbacks():
    """客户端完成认证后按协议回复流式帧，并把消息回调交给消费方。"""

    async def run():
        from deepclaw.web_backend.channels.wecom.client import WeComClient

        ws = FakeWebSocket()
        client = WeComClient(
            bot_id="bot_1",
            secret="secret_1",
            connector=lambda url: asyncio.sleep(0, result=ws),
            heartbeat_interval_seconds=60,
        )
        await client.connect()

        assert client.is_connected is True
        assert ws.sent[0]["cmd"] == "aibot_subscribe"
        assert ws.sent[0]["body"] == {"bot_id": "bot_1", "secret": "secret_1"}

        await client.reply_stream(
            req_id="req_1",
            stream_id="stream_1",
            content="你好",
            finish=False,
        )
        assert ws.sent[1] == {
            "cmd": "aibot_respond_msg",
            "headers": {"req_id": "req_1"},
            "body": {
                "msgtype": "stream",
                "stream": {"id": "stream_1", "finish": False, "content": "你好"},
            },
        }

        ws.incoming.put_nowait(json.dumps(wecom_callback_frame()))
        received = None
        async for frame in client.messages():
            received = frame
            break
        assert received is not None
        assert received["body"]["msgid"] == "msg_1"
        await client.close()

    asyncio.run(run())


def test_wecom_client_raises_auth_error_on_rejected_subscribe():
    """认证帧返回非零错误码时连接失败并抛出认证异常。"""
    from deepclaw.web_backend.channels.wecom.client import WeComAuthError, WeComClient

    ws = FakeWebSocket(auth_errcode=40014)
    client = WeComClient(
        bot_id="bot_1",
        secret="bad",
        connector=lambda url: asyncio.sleep(0, result=ws),
        heartbeat_interval_seconds=60,
    )

    with pytest.raises(WeComAuthError):
        asyncio.run(client.connect())


def test_wecom_runtime_processes_message_frame_with_binding_scope():
    """运行期把消息归属写入绑定用户与管理人。"""
    from deepclaw.web_backend.channels.wecom.runtime import WeComRuntime

    class FakeService:
        def __init__(self):
            self.messages = []

        async def process_message(self, message, adapter):
            self.messages.append((message, adapter))

    service = FakeService()
    binding = build_wecom_binding()
    runtime = WeComRuntime(binding=binding, service=service)

    asyncio.run(runtime.handle_frame(wecom_callback_frame()))

    message, adapter = service.messages[0]
    assert message.text == "你好"
    assert message.user_id == "user_1"
    assert message.manager_user_id == "user_1"
    assert message.binding_id == 3
    assert adapter is runtime.adapter


def test_wecom_runtime_skips_messages_without_text():
    """图片等无文本消息不会触发 Agent 执行。"""
    from deepclaw.web_backend.channels.wecom.runtime import WeComRuntime

    class FakeService:
        def __init__(self):
            self.messages = []

        async def process_message(self, message, adapter):
            self.messages.append(message)

    service = FakeService()
    runtime = WeComRuntime(binding=build_wecom_binding(), service=service)

    asyncio.run(
        runtime.handle_frame(
            wecom_callback_frame(msgtype="image", text=None, image={"url": "https://example.test/a.png"})
        )
    )

    assert service.messages == []


def test_wecom_runtime_syncs_binding_state_on_start_and_stop(tmp_path):
    """长连接建立后写入 connected，停止后写入 stopped。"""
    from deepclaw.web_backend.channels.wecom.runtime import WeComRuntime

    class FakeClient:
        def __init__(self):
            self.closed = False

        async def connect(self):
            return None

        async def messages(self):
            await asyncio.Event().wait()
            yield {}

        async def close(self):
            self.closed = True

    store = ChannelStore(f"sqlite:///{tmp_path / 'channels.db'}")
    binding = asyncio.run(
        store.create_binding(
            channel="wecom",
            owner_user_id="user_1",
            manager_user_id="user_1",
            credentials={"bot_id": "bot_1", "secret": "secret_1"},
            config={"streaming": True},
        )
    )
    client = FakeClient()
    runtime = WeComRuntime(binding=binding, store=store, client_factory=lambda current: client)

    async def run():
        task = asyncio.create_task(runtime.run_forever())
        try:
            for _ in range(100):
                updated = await store.get_binding(binding.id)
                if updated is not None and updated.runtime_state.get("status") == "connected":
                    break
                await asyncio.sleep(0.02)
            updated = await store.get_binding(binding.id)
            assert updated.runtime_state["status"] == "connected"
        finally:
            await runtime.stop()
            await asyncio.wait_for(task, timeout=3)

    asyncio.run(run())

    refreshed = asyncio.run(store.get_binding(binding.id))
    assert refreshed.runtime_state["status"] == "stopped"
    assert client.closed is True


def test_wecom_recovery_rebuilds_adapter_from_binding(tmp_path):
    """任务恢复按绑定重建适配器，不依赖进程内客户端。"""
    from deepclaw.web_backend.channels.models import ChannelMessage
    from deepclaw.web_backend.channels.recovery import adapter_for_message
    from deepclaw.web_backend.channels.wecom.adapter import WeComAdapter

    store = ChannelStore(f"sqlite:///{tmp_path / 'channels.db'}")
    binding = asyncio.run(
        store.create_binding(
            channel="wecom",
            owner_user_id="user_1",
            manager_user_id="user_1",
            credentials={"bot_id": "bot_1", "secret": "secret_1"},
            config={"streaming": True},
        )
    )
    message = ChannelMessage(
        channel="wecom",
        message_id="msg_1",
        channel_user_id="zhangsan",
        channel_conversation_id="zhangsan",
        binding_id=binding.id,
        text="你好",
        raw={"req_id": "req_1"},
    )

    adapter = asyncio.run(adapter_for_message(store, message))

    assert isinstance(adapter, WeComAdapter)
    assert adapter.binding.id == binding.id


def build_channels_client(*, store: ChannelStore, actor: CurrentActor | None = None) -> TestClient:
    from deepclaw.web_backend.channels.router import router as channels_router
    from deepclaw.web_backend.channels.store import get_channel_store

    app = FastAPI()
    app.include_router(channels_router)
    app.dependency_overrides[get_channel_store] = lambda: store
    if actor is not None:
        app.dependency_overrides[get_current_actor] = lambda: actor
    return TestClient(app)


def test_wecom_binding_routes_create_and_delete(monkeypatch):
    """企业微信绑定创建与删除走独立路由并启停 runtime。"""
    store = ChannelStore("sqlite:///:memory:")
    started = []
    stopped = {}

    async def fake_start_runtime(*, binding_id, store):
        started.append(binding_id)

    async def fake_stop_runtime(binding_id):
        stopped["binding_id"] = binding_id

    monkeypatch.setattr(
        "deepclaw.web_backend.channels.wecom.service.start_wecom_runtime",
        fake_start_runtime,
    )
    monkeypatch.setattr(
        "deepclaw.web_backend.channels.wecom.service.stop_wecom_runtime",
        fake_stop_runtime,
    )

    client = build_channels_client(
        store=store,
        actor=CurrentActor(
            is_guest=False,
            user_id="user_1",
            email="user_1@example.com",
            role="user",
        ),
    )

    create_response = client.post(
        "/api/channels/wecom/bindings",
        json={
            "owner_user_id": "user_1",
            "display_name": "客服机器人",
            "bot_id": " bot_1 ",
            "secret": " secret_1 ",
            "streaming": True,
        },
    )
    binding_id = create_response.json()["id"]
    delete_response = client.delete(f"/api/channels/wecom/bindings/{binding_id}")

    assert create_response.status_code == 200
    assert create_response.json()["channel"] == "wecom"
    assert create_response.json()["credentials"] == {"bot_id": "bot_1", "secret": "secret_1"}
    assert create_response.json()["config"] == {"streaming": True}
    assert started == [binding_id]
    assert delete_response.status_code == 200
    assert delete_response.json() == {"binding_id": binding_id, "deleted": True}
    assert stopped["binding_id"] == binding_id
    assert asyncio.run(store.get_binding(binding_id)) is None
