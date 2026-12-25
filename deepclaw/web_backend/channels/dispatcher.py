import time
from collections.abc import AsyncIterator

from deepclaw.web_backend.channels.adapters.base import ChannelAdapter
from deepclaw.web_backend.channels.models import (
    AgentEvent,
    ChannelMessage,
    ReplyMode,
    ReplyState,
    ToolCallState,
)


INTERRUPT_FALLBACK = "该操作需要人工确认，当前渠道暂不支持处理。"
STREAMING_PLACEHOLDER = "正在处理..."
EMPTY_REPLY = "没有可发送的回复。"
TOOL_OUTPUT_STATUS = "工具已完成，正在整理结果..."
REASONING_CHAR_LIMIT = 4000


class ResponseDispatcher:
    def __init__(self, min_interval_seconds: float = 0.8, min_chars: int = 20):
        self.min_interval_seconds = min_interval_seconds
        self.min_chars = min_chars

    async def dispatch(
        self,
        *,
        adapter: ChannelAdapter,
        message: ChannelMessage,
        reply_mode: ReplyMode,
        events: AsyncIterator[AgentEvent],
    ) -> None:
        if reply_mode == "streaming":
            await self._dispatch_streaming(adapter, message, events)
            return
        await self._dispatch_final(adapter, message, events)

    async def _dispatch_final(
        self,
        adapter: ChannelAdapter,
        message: ChannelMessage,
        events: AsyncIterator[AgentEvent],
    ) -> None:
        parts: list[str] = []
        snapshot_text = ""
        async for event in events:
            if event.event == "__interrupt__":
                await adapter.send_message(message, INTERRUPT_FALLBACK)
                return
            if event.event == "messages_snapshot":
                snapshot_text = self._snapshot_text(event) or snapshot_text
                continue
            if event.event != "token" or not event.data:
                continue
            token = event.data.get("token")
            if token:
                parts.append(str(token))

        await adapter.send_message(message, self.resolve_text("".join(parts), snapshot_text))

    async def _dispatch_streaming(
        self,
        adapter: ChannelAdapter,
        message: ChannelMessage,
        events: AsyncIterator[AgentEvent],
    ) -> None:
        if getattr(adapter, "supports_message_stream", True) is False:
            await self._dispatch_streaming_with_typing(adapter, message, events)
            return
        if getattr(adapter, "supports_reply_state", False):
            await self._dispatch_reply_state(adapter, message, events)
            return

        start_message = getattr(adapter, "start_message", None)
        if start_message is not None:
            reply_message_id = await start_message(message, STREAMING_PLACEHOLDER)
        else:
            reply_message_id = await adapter.send_message(message, STREAMING_PLACEHOLDER)
        parts: list[str] = []
        snapshot_text = ""
        last_text = ""
        last_edit_at = time.monotonic()

        async for event in events:
            if event.event == "__interrupt__":
                await adapter.edit_message(reply_message_id, INTERRUPT_FALLBACK)
                return
            if event.event == "messages_snapshot":
                snapshot_text = self._snapshot_text(event) or snapshot_text
                continue
            process_status = self._process_status(event)
            if process_status is not None:
                status_text = "".join(parts) + ("\n\n" if parts else "") + process_status
                await adapter.edit_message(reply_message_id, status_text)
                last_text = ""
                last_edit_at = time.monotonic()
                continue
            if event.event != "token" or not event.data:
                continue
            token = event.data.get("token")
            if not token:
                continue

            parts.append(str(token))
            text = "".join(parts)
            if self._should_edit(text, last_text, last_edit_at):
                await adapter.edit_message(reply_message_id, text)
                last_text = text
                last_edit_at = time.monotonic()

        final_text = self.resolve_text("".join(parts), snapshot_text)
        if final_text != last_text:
            await adapter.edit_message(reply_message_id, final_text)
        finish_message = getattr(adapter, "finish_message", None)
        if finish_message is not None:
            await finish_message(reply_message_id, final_text)

    async def _dispatch_reply_state(
        self,
        adapter: ChannelAdapter,
        message: ChannelMessage,
        events: AsyncIterator[AgentEvent],
    ) -> None:
        """按正文、思考过程与工具状态渲染单条可编辑回复。

        Args:
            adapter: 声明了 supports_reply_state 的渠道适配器。
            message: 入站消息。
            events: Agent 事件流。
        """
        state = ReplyState(text=STREAMING_PLACEHOLDER)
        reply_id = await adapter.start_state(message, state)
        state = ReplyState()
        last_text = ""
        last_render_at = time.monotonic()
        pending_change = False
        snapshot_text = ""

        async for event in events:
            if event.event == "__interrupt__":
                await adapter.update_state(reply_id, ReplyState(text=INTERRUPT_FALLBACK))
                return
            if event.event == "messages_snapshot":
                snapshot_text = self._snapshot_text(event) or snapshot_text
                continue
            if event.event == "reasoning":
                token = self._event_token(event)
                if not token:
                    continue
                state.reasoning = (state.reasoning + token)[-REASONING_CHAR_LIMIT:]
                pending_change = True
            elif event.event == "token":
                token = self._event_token(event)
                if not token:
                    continue
                state.text += token
            elif event.event == "tool_calls":
                if not self._record_tool_calls(state, event):
                    continue
                pending_change = True
            elif event.event == "tool_output":
                if not self._complete_tool_call(state):
                    continue
                pending_change = True
            else:
                continue

            if not self._should_render_state(state, last_text, last_render_at, pending_change):
                continue
            await adapter.update_state(reply_id, state.model_copy(deep=True))
            last_text = state.text
            last_render_at = time.monotonic()
            pending_change = False

        final_state = state.model_copy(deep=True)
        final_state.text = self.resolve_text(state.text, snapshot_text)
        await adapter.update_state(reply_id, final_state)
        finish_message = getattr(adapter, "finish_message", None)
        if finish_message is not None:
            await finish_message(reply_id, final_state.text)

    def _should_render_state(
        self,
        state: ReplyState,
        last_text: str,
        last_render_at: float,
        pending_change: bool,
    ) -> bool:
        """判断是否需要把当前回复状态推送到渠道。

        Args:
            state: 当前回复状态。
            last_text: 上次渲染的正文。
            last_render_at: 上次渲染时间。
            pending_change: 思考过程或工具状态是否有未推送的变化。
        """
        if self._should_edit(state.text, last_text, last_render_at):
            return True
        return pending_change and time.monotonic() - last_render_at >= self.min_interval_seconds

    @staticmethod
    def _event_token(event: AgentEvent) -> str:
        """读取事件中的文本增量。

        Args:
            event: 渠道 Agent 事件。
        """
        if not isinstance(event.data, dict):
            return ""
        token = event.data.get("token")
        return str(token) if token else ""

    def _record_tool_calls(self, state: ReplyState, event: AgentEvent) -> bool:
        """记录工具调用名称，忽略参数分片与未知载荷。

        Args:
            state: 当前回复状态。
            event: 工具调用事件。
        """
        tool_calls = event.data.get("tool_calls") if isinstance(event.data, dict) else None
        if not isinstance(tool_calls, list):
            return False
        changed = False
        for tool_call in tool_calls:
            name = self._tool_name(tool_call)
            if not name:
                continue
            if any(item.name == name and item.status == "running" for item in state.tool_calls):
                continue
            state.tool_calls.append(ToolCallState(name=name))
            changed = True
        return changed

    @staticmethod
    def _complete_tool_call(state: ReplyState) -> bool:
        """把最近一次进行中的工具调用标记为完成。

        Args:
            state: 当前回复状态。
        """
        for item in reversed(state.tool_calls):
            if item.status == "running":
                item.status = "completed"
                return True
        return False

    async def _dispatch_streaming_with_typing(
        self,
        adapter: ChannelAdapter,
        message: ChannelMessage,
        events: AsyncIterator[AgentEvent],
    ) -> None:
        start_typing = getattr(adapter, "start_typing", None)
        stop_typing = getattr(adapter, "stop_typing", None)
        if start_typing is not None:
            await start_typing(message)

        parts: list[str] = []
        snapshot_text = ""
        try:
            async for event in events:
                if event.event == "__interrupt__":
                    await adapter.send_message(message, INTERRUPT_FALLBACK)
                    return
                if event.event == "messages_snapshot":
                    snapshot_text = self._snapshot_text(event) or snapshot_text
                    continue
                if event.event != "token" or not event.data:
                    continue
                token = event.data.get("token")
                if token:
                    parts.append(str(token))

            await adapter.send_message(
                message,
                self.resolve_text("".join(parts), snapshot_text),
            )
        finally:
            if stop_typing is not None:
                await stop_typing(message)

    @staticmethod
    def resolve_text(partial: str, snapshot: str) -> str:
        """优先采用能补齐已收到正文的完整快照，避免发送半截回复。

        Args:
            partial: 已收到的文本增量。
            snapshot: 本轮最后一条助手快照。
        """
        if snapshot and snapshot.startswith(partial):
            return snapshot
        return partial or snapshot or EMPTY_REPLY

    def _should_edit(self, text: str, last_text: str, last_edit_at: float) -> bool:
        new_chars = len(text) - len(last_text)
        interval_elapsed = time.monotonic() - last_edit_at >= self.min_interval_seconds
        boundary = text.endswith(("\n", "。", "！", "？", ".", "!", "?"))
        return new_chars >= self.min_chars or interval_elapsed or boundary

    @staticmethod
    def _snapshot_text(event: AgentEvent) -> str | None:
        """从消息快照事件中提取最后一条助手文本。

        Args:
            event: 渠道 Agent 的消息快照事件。

        Returns:
            助手文本；快照中没有助手文本时返回 None。
        """
        if not isinstance(event.data, dict):
            return None
        messages = event.data.get("messages")
        if not isinstance(messages, list):
            return None
        for item in reversed(messages):
            if isinstance(item, dict) and item.get("role") == "user":
                break
            if not isinstance(item, dict) or item.get("role") != "assistant":
                continue
            content = item.get("content")
            if isinstance(content, str) and content:
                return content
        return None

    def _process_status(self, event: AgentEvent) -> str | None:
        """将工具调用和工具输出事件转换为用户可见的过程提示。

        Args:
            event: Agent SSE 输出的渠道事件。
        """
        if event.event == "tool_output":
            return TOOL_OUTPUT_STATUS
        if event.event != "tool_calls" or not isinstance(event.data, dict):
            return None

        tool_calls = event.data.get("tool_calls")
        if not isinstance(tool_calls, list):
            return "正在调用工具..."
        names = [self._tool_name(tool_call) for tool_call in tool_calls]
        visible_names = [name for name in names if name]
        return f"正在调用工具：{'、'.join(visible_names)}" if visible_names else "正在调用工具..."

    @staticmethod
    def _tool_name(tool_call: object) -> str | None:
        """从 SSE 工具调用载荷中提取可展示的工具名称。

        Args:
            tool_call: 单个工具调用对象。
        """
        if not isinstance(tool_call, dict):
            return None
        name = tool_call.get("name")
        if isinstance(name, str) and name:
            return name
        function = tool_call.get("function")
        if isinstance(function, dict):
            function_name = function.get("name")
            if isinstance(function_name, str) and function_name:
                return function_name
        return None

