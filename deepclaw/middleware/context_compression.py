from typing import Any

from langchain.agents.middleware import SummarizationMiddleware
from langchain_core.callbacks import adispatch_custom_event, dispatch_custom_event
from langchain_core.messages import BaseMessage, RemoveMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langgraph.config import get_config
from loguru import logger


class ContextCompressionMiddleware(SummarizationMiddleware):
    """在自动摘要压缩前后发送前端可展示的上下文压缩事件。"""

    async def abefore_model(self, state: dict[str, Any], runtime: Any):
        """异步执行压缩并发送开始、完成或失败事件。

        Args:
            state: 当前 LangGraph 状态。
            runtime: 当前运行时对象。
        """
        messages = state.get("messages") or []
        before_tokens = self.token_counter(messages)
        if not self._should_summarize(messages, before_tokens):
            return None

        cutoff_index = self._determine_cutoff_index(messages)
        if cutoff_index <= 0:
            return None

        await self._emit_context_compression("running", before_tokens=before_tokens)
        try:
            update = await super().abefore_model(state, runtime)
        except Exception as exc:
            await self._emit_context_compression(
                "failed",
                before_tokens=before_tokens,
                detail=str(exc)[:300],
            )
            raise

        after_tokens = self._count_messages_after_update(update)
        if after_tokens is None:
            await self._emit_context_compression(
                "failed",
                before_tokens=before_tokens,
                detail="压缩结果缺少有效消息",
            )
            return update

        await self._emit_context_compression(
            "completed",
            before_tokens=before_tokens,
            after_tokens=after_tokens,
        )
        return update

    def before_model(self, state: dict[str, Any], runtime: Any):
        """同步执行压缩并发送开始、完成或失败事件。

        Args:
            state: 当前 LangGraph 状态。
            runtime: 当前运行时对象。
        """
        messages = state.get("messages") or []
        before_tokens = self.token_counter(messages)
        if not self._should_summarize(messages, before_tokens):
            return None

        cutoff_index = self._determine_cutoff_index(messages)
        if cutoff_index <= 0:
            return None

        self._emit_context_compression_sync("running", before_tokens=before_tokens)
        try:
            update = super().before_model(state, runtime)
        except Exception as exc:
            self._emit_context_compression_sync(
                "failed",
                before_tokens=before_tokens,
                detail=str(exc)[:300],
            )
            raise

        after_tokens = self._count_messages_after_update(update)
        if after_tokens is None:
            self._emit_context_compression_sync(
                "failed",
                before_tokens=before_tokens,
                detail="压缩结果缺少有效消息",
            )
            return update

        self._emit_context_compression_sync(
            "completed",
            before_tokens=before_tokens,
            after_tokens=after_tokens,
        )
        return update

    async def acompact_messages(
        self,
        messages: list[BaseMessage],
    ) -> tuple[dict[str, Any], int, int] | None:
        """强制压缩指定消息并返回可写回 Thread 的状态更新。

        Args:
            messages: 当前 Thread 的完整消息列表。
        """
        if not messages:
            return None
        self._ensure_message_ids(messages)
        before_tokens = self.token_counter(messages)
        cutoff_index = self._determine_cutoff_index(messages)
        if cutoff_index <= 0:
            return None

        messages_to_summarize, preserved_messages = self._partition_messages(
            messages,
            cutoff_index,
        )
        summary = await self._acreate_summary(messages_to_summarize)
        new_messages = self._build_new_messages(summary)
        update = {
            "messages": [
                RemoveMessage(id=REMOVE_ALL_MESSAGES),
                *new_messages,
                *preserved_messages,
            ]
        }
        after_tokens = self._count_messages_after_update(update)
        return update, before_tokens, after_tokens if after_tokens is not None else before_tokens

    def _count_messages_after_update(self, update: Any) -> int | None:
        """统计压缩更新中的有效消息 Token 数。

        Args:
            update: SummarizationMiddleware 返回的状态更新。
        """
        if not isinstance(update, dict):
            return None
        messages = update.get("messages")
        if not isinstance(messages, list):
            return None
        effective_messages = [
            message
            for message in messages
            if isinstance(message, BaseMessage) and not isinstance(message, RemoveMessage)
        ]
        if not effective_messages:
            return 0
        return self.token_counter(effective_messages)

    async def _emit_context_compression(
        self,
        status: str,
        *,
        before_tokens: int,
        after_tokens: int | None = None,
        detail: str | None = None,
    ) -> None:
        """异步发送上下文压缩事件。

        Args:
            status: 压缩状态，取值为 running、completed 或 failed。
            before_tokens: 压缩前 Token 数。
            after_tokens: 压缩后 Token 数。
            detail: 失败时的简短原因。
        """
        payload = self._build_event_payload(status, before_tokens, after_tokens, detail)
        try:
            await adispatch_custom_event(
                "context_compression",
                payload,
                config=get_config(),
            )
        except Exception:
            logger.exception("发送上下文压缩事件失败")

    def _emit_context_compression_sync(
        self,
        status: str,
        *,
        before_tokens: int,
        after_tokens: int | None = None,
        detail: str | None = None,
    ) -> None:
        """同步发送上下文压缩事件。

        Args:
            status: 压缩状态，取值为 running、completed 或 failed。
            before_tokens: 压缩前 Token 数。
            after_tokens: 压缩后 Token 数。
            detail: 失败时的简短原因。
        """
        payload = self._build_event_payload(status, before_tokens, after_tokens, detail)
        try:
            dispatch_custom_event(
                "context_compression",
                payload,
                config=get_config(),
            )
        except Exception:
            logger.exception("发送上下文压缩事件失败")

    @staticmethod
    def _build_event_payload(
        status: str,
        before_tokens: int,
        after_tokens: int | None,
        detail: str | None,
    ) -> dict[str, Any]:
        """构造前端消费的上下文压缩事件数据。

        Args:
            status: 压缩状态，取值为 running、completed 或 failed。
            before_tokens: 压缩前 Token 数。
            after_tokens: 压缩后 Token 数。
            detail: 失败时的简短原因。
        """
        payload: dict[str, Any] = {
            "status": status,
            "before_tokens": before_tokens,
        }
        if after_tokens is not None:
            payload["after_tokens"] = after_tokens
        if detail:
            payload["detail"] = detail
        return payload