import hashlib
from typing import Any

from deepclaw.web_backend.channels.models import ChannelBinding, ChannelMessage, ReplyState, ToolCallState
from deepclaw.web_backend.channels.wecom.client import (
    STREAM_CONTENT_BYTE_LIMIT,
    WeComClient,
)


CHANNEL = "wecom"
PLACEHOLDER = "正在处理..."
REASONING_BYTE_LIMIT = 6000
REPLY_ID_SEPARATOR = "::"


def truncate_utf8_tail(text: str, max_bytes: int) -> str:
    """按字节上限保留文本尾部，避免截断半个 UTF-8 字符。

    Args:
        text: 待截断文本。
        max_bytes: 最大字节数。
    """
    data = text.encode("utf-8")
    if len(data) <= max_bytes:
        return text
    return data[-max_bytes:].decode("utf-8", errors="ignore")


def render_reply_content(
    text: str = "",
    reasoning: str = "",
    tool_calls: list[ToolCallState] | None = None,
) -> str:
    """把正文、思考过程与工具调用渲染为单条企业微信 Markdown 消息。

    Args:
        text: 回复正文。
        reasoning: 思考过程文本。
        tool_calls: 工具调用状态列表。
    """
    sections: list[str] = []
    reasoning_text = reasoning.strip()
    if reasoning_text:
        sections.append(
            "**思考过程**\n\n"
            + truncate_utf8_tail(reasoning_text, REASONING_BYTE_LIMIT)
        )
    if tool_calls:
        lines = ["**工具调用**"]
        for item in tool_calls:
            status = "已完成" if item.status == "completed" else "进行中"
            lines.append(f"- `{item.name}` · {status}")
        sections.append("\n".join(lines))
    body_text = text.strip()
    if body_text:
        sections.append(body_text)
    if not sections:
        return PLACEHOLDER
    content = "\n\n---\n\n".join(sections)
    return truncate_utf8_tail(content, STREAM_CONTENT_BYTE_LIMIT)


class WeComAdapter:
    """企业微信智能机器人消息适配器。"""

    channel = CHANNEL
    supports_message_stream = True
    supports_reply_state = True

    def __init__(
        self,
        *,
        binding: ChannelBinding | None = None,
        client: WeComClient | None = None,
    ):
        self.binding = binding
        self._client = client
        self._last_states: dict[str, ReplyState] = {}

    @property
    def client(self) -> WeComClient:
        """返回当前适配器使用的长连接客户端，未注入时按绑定凭据惰性创建。"""
        if self._client is None:
            credentials = dict((self.binding.credentials if self.binding else {}) or {})
            self._client = WeComClient(
                bot_id=str(credentials.get("bot_id") or ""),
                secret=str(credentials.get("secret") or ""),
            )
        return self._client

    @client.setter
    def client(self, value: WeComClient | None) -> None:
        """替换底层客户端，便于运行时复用自己的长连接。"""
        self._client = value

    async def parse_event(self, payload: dict) -> ChannelMessage:
        """把企业微信回调帧转换为统一渠道消息。

        Args:
            payload: 完整 WebSocket 回调帧或扁平消息载荷。
        """
        body = payload.get("body") if isinstance(payload.get("body"), dict) else None
        headers = payload.get("headers") if isinstance(payload.get("headers"), dict) else {}
        if body is not None:
            sender = body.get("from") if isinstance(body.get("from"), dict) else {}
            user_id = str(sender.get("userid") or "")
            chat_id = str(body.get("chatid") or user_id)
            req_id = str(headers.get("req_id") or payload.get("req_id") or "")
            message_id = str(body.get("msgid") or req_id)
            text = self._extract_text(body)
            message_type = str(body.get("msgtype") or "text")
            raw = {
                "req_id": req_id,
                "chatid": str(body.get("chatid") or ""),
                "from_userid": user_id,
            }
        else:
            req_id = str(payload.get("req_id") or headers.get("req_id") or "")
            user_id = str(payload.get("channel_user_id") or payload.get("from_userid") or "")
            chat_id = str(payload.get("channel_conversation_id") or payload.get("chatid") or user_id)
            message_id = str(payload.get("message_id") or req_id)
            text = str(payload.get("text") or "")
            message_type = str(payload.get("message_type") or "text")
            raw = {"req_id": req_id, "chatid": chat_id, "from_userid": user_id}
        return ChannelMessage(
            channel=self.channel,
            message_id=message_id,
            channel_user_id=user_id,
            channel_conversation_id=chat_id,
            text=text,
            reply_mode=self._reply_mode(),
            message_type=message_type,
            binding_id=self.binding.id if self.binding is not None else None,
            raw=raw,
        )

    async def start_state(self, message: ChannelMessage, state: ReplyState) -> str:
        """发送首条流式回复并返回绑定 req_id 与 stream_id 的回复标识。

        Args:
            message: 入站消息。
            state: 首次渲染的回复状态。
        """
        req_id = self._require_req_id(message)
        stream_id = self._stream_id(message)
        reply_id = self._build_reply_id(req_id=req_id, stream_id=stream_id)
        self._last_states[reply_id] = state.model_copy(deep=True)
        await self.client.reply_stream(
            req_id=req_id,
            stream_id=stream_id,
            content=render_reply_content(
                text=state.text,
                reasoning=state.reasoning,
                tool_calls=state.tool_calls,
            ),
            finish=False,
        )
        return reply_id

    async def update_state(self, reply_message_id: str, state: ReplyState) -> None:
        """更新同一流式消息的思考过程、工具状态与正文。

        Args:
            reply_message_id: 回复标识。
            state: 最新回复状态。
        """
        req_id, stream_id = self._split_reply_id(reply_message_id)
        self._last_states[reply_message_id] = state.model_copy(deep=True)
        await self.client.reply_stream(
            req_id=req_id,
            stream_id=stream_id,
            content=render_reply_content(
                text=state.text,
                reasoning=state.reasoning,
                tool_calls=state.tool_calls,
            ),
            finish=False,
        )

    async def finish_message(self, reply_message_id: str, text: str) -> None:
        """以完整正文结束流式消息，并保留最近一次渲染的思考与工具信息。

        Args:
            reply_message_id: 回复标识。
            text: 最终正文。
        """
        req_id, stream_id = self._split_reply_id(reply_message_id)
        state = self._last_states.pop(reply_message_id, None) or ReplyState()
        final_state = state.model_copy(deep=True)
        if text:
            final_state.text = text
        await self.client.reply_stream(
            req_id=req_id,
            stream_id=stream_id,
            content=render_reply_content(
                text=final_state.text,
                reasoning=final_state.reasoning,
                tool_calls=final_state.tool_calls,
            ),
            finish=True,
        )

    async def send_message(self, message: ChannelMessage, text: str) -> str:
        """一次性发送最终回复。

        Args:
            message: 入站消息。
            text: 回复正文。
        """
        return await self.send_message_once(message, text, message.message_id)

    async def send_message_once(self, message: ChannelMessage, text: str, delivery_id: str) -> str:
        """使用稳定 stream_id 发送最终回复，补发时复用同一流式消息。

        Args:
            message: 入站消息。
            text: 回复正文。
            delivery_id: 持久化投递标识。
        """
        req_id = self._require_req_id(message)
        stream_id = self._stream_id(message)
        reply_id = self._build_reply_id(req_id=req_id, stream_id=stream_id)
        await self.client.reply_stream(
            req_id=req_id,
            stream_id=stream_id,
            content=render_reply_content(text=text),
            finish=True,
        )
        return reply_id

    async def edit_message(self, reply_message_id: str, text: str) -> None:
        """更新既有回复；最终投递补发时复用该流式消息并结束。

        Args:
            reply_message_id: 回复标识。
            text: 最新正文。
        """
        req_id, stream_id = self._split_reply_id(reply_message_id)
        await self.client.reply_stream(
            req_id=req_id,
            stream_id=stream_id,
            content=render_reply_content(text=text),
            finish=True,
        )

    def _reply_mode(self) -> str:
        """读取当前绑定配置的默认回复模式。"""
        if self.binding is not None and self.binding.config.get("streaming") is True:
            return "streaming"
        return "final"

    def _extract_text(self, body: dict[str, Any]) -> str:
        """从企业微信消息体中提取文本内容。

        Args:
            body: 回调帧 body。
        """
        message_type = body.get("msgtype")
        if message_type == "text":
            text = body.get("text")
            return str(text.get("content") or "") if isinstance(text, dict) else ""
        if message_type == "voice":
            voice = body.get("voice")
            return str(voice.get("content") or "") if isinstance(voice, dict) else ""
        if message_type == "mixed":
            mixed = body.get("mixed")
            items = mixed.get("msg_item") if isinstance(mixed, dict) else None
            parts: list[str] = []
            for item in items or []:
                if not isinstance(item, dict) or item.get("msgtype") != "text":
                    continue
                text = item.get("text")
                if isinstance(text, dict) and text.get("content"):
                    parts.append(str(text["content"]))
            return "".join(parts)
        return ""

    def _require_req_id(self, message: ChannelMessage) -> str:
        """读取入站消息的原始回调 req_id。

        Args:
            message: 入站消息。
        """
        req_id = str((message.raw or {}).get("req_id") or "")
        if not req_id:
            raise ValueError("企业微信消息缺少 req_id，无法回复")
        return req_id

    def _stream_id(self, message: ChannelMessage) -> str:
        """为同一条入站消息生成稳定的流式消息 ID。

        Args:
            message: 入站消息。
        """
        digest = hashlib.sha1(message.message_id.encode("utf-8")).hexdigest()
        return f"stream_{digest}"

    def _build_reply_id(self, *, req_id: str, stream_id: str) -> str:
        """组合回复标识，使恢复任务无需依赖进程内上下文。

        Args:
            req_id: 回调请求标识。
            stream_id: 流式消息 ID。
        """
        return f"{req_id}{REPLY_ID_SEPARATOR}{stream_id}"

    def _split_reply_id(self, reply_message_id: str) -> tuple[str, str]:
        """拆解回复标识。

        Args:
            reply_message_id: 回复标识。
        """
        if REPLY_ID_SEPARATOR not in reply_message_id:
            raise ValueError("无效的企业微信回复标识")
        req_id, stream_id = reply_message_id.split(REPLY_ID_SEPARATOR, 1)
        return req_id, stream_id
