"""模型工厂相关工具。"""

from __future__ import annotations

import socket
from contextvars import ContextVar
from typing import Any

from langchain_core.messages.ai import AIMessageChunk
from langchain_core.language_models import LanguageModelInput
from langchain_core.outputs import ChatGenerationChunk
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from deepclaw.model_config import DEFAULT_STRUCTURED_OUTPUT_FORMAT, StructuredOutputFormat
from deepclaw.settings import settings

# 兼容网关关闭思考的统一参数：只传 enable_thinking 不足以关闭，必须同时给 thinking。
DISABLE_THINKING_EXTRA_BODY: dict[str, Any] = {
    "chat_template_kwargs": {"enable_thinking": False},
    "thinking": {"type": "disabled"},
}
ENABLE_THINKING_EXTRA_BODY: dict[str, Any] = {
    "chat_template_kwargs": {"enable_thinking": True},
    "thinking": {"type": "enabled"},
}
RUN_CHAT_MODEL: ContextVar[ChatOpenAI | None] = ContextVar("run_chat_model", default=None)
RUN_CHAT_STRUCTURED_OUTPUT_FORMAT: ContextVar[StructuredOutputFormat | None] = ContextVar(
    "run_chat_structured_output_format", default=None
)


def _strip_in_progress_reasoning_status(payload: dict[str, Any]) -> None:
    """剥掉历史 reasoning block 上流式残留的 in_progress 状态。

    部分兼容网关在 output_item.added 阶段给出 status=in_progress，LangChain
    会把它原样留在回放输入里；严格校验的 Responses 接口会以 400 拒绝。
    仅清理瞬时状态，保留 completed 等终态。

    Args:
        payload: 待发送的 Responses 请求体，原地修改。
    """
    items = payload.get("input")
    if not isinstance(items, list):
        return
    for item in items:
        if (
            isinstance(item, dict)
            and item.get("type") == "reasoning"
            and item.get("status") == "in_progress"
        ):
            item.pop("status", None)


class ReasoningChatOpenAI(ChatOpenAI):
    """在 ChatOpenAI 上补抓兼容接口的流式 reasoning_content。

    Args:
        与 ChatOpenAI 一致。
    """

    def _get_request_payload(
        self, input_: LanguageModelInput, *, stop: list[str] | None = None, **kwargs: Any,
    ) -> dict[str, Any]:
        """构造请求并移除原生 Responses 接口不支持的兼容网关参数。

        Args:
            input_: 本轮模型输入。
            stop: 停止词列表。
            kwargs: 本轮绑定的模型参数。
        """
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        if self.use_responses_api:
            _strip_in_progress_reasoning_status(payload)
            if extra := payload.pop("extra_body", None):
                responses_extra = {
                    key: value for key, value in extra.items()
                    if key not in {"chat_template_kwargs", "thinking", "response_format", "tool_choice"}
                }
                if responses_extra:
                    payload["extra_body"] = responses_extra
        return payload

    def _convert_chunk_to_generation_chunk(
        self,
        chunk: dict[str, Any],
        default_chunk_class: type,
        base_generation_info: dict[str, Any] | None = None,
    ):
        """转换流式 chunk，并保留兼容接口的思考内容。

        Args:
            chunk: 原始 OpenAI 兼容流式 chunk。
            default_chunk_class: LangChain 默认生成块类型。
            base_generation_info: 基础生成信息。

        Returns:
            转换后的生成块；无有效生成块时返回 None。
        """
        generation_chunk = super()._convert_chunk_to_generation_chunk(
            chunk,
            default_chunk_class,
            base_generation_info,
        )
        if generation_chunk is None:
            return None
        delta = _delta_of(chunk)
        if delta:
            piece = delta.get("reasoning_content")
            if piece is None:
                piece = delta.get("reasoning")
            if piece is not None:
                message = generation_chunk.message
                if isinstance(message, AIMessageChunk):
                    text = str(piece or "")
                    if text:
                        message.additional_kwargs["reasoning_content"] = text
        return generation_chunk


def _install_responses_reasoning_text_patch() -> None:
    """修补 LangChain Responses 流解析，保留兼容网关的 reasoning_text 增量。

    LangChain 只把 ``response.reasoning_summary_text.delta`` 转成 reasoning 块，
    对 ``response.reasoning_text.delta`` 直接忽略；部分兼容网关只发后者，
    导致 Responses 模式下前端收不到思考内容。
    """
    import langchain_openai.chat_models.base as chat_models_base

    original = getattr(
        chat_models_base, "_convert_responses_chunk_to_generation_chunk", None
    )
    if original is None or getattr(original, "_deepclaw_reasoning_text_patch", False):
        return

    def convert_responses_chunk(
        chunk: Any,
        current_index: int,
        current_output_index: int,
        current_sub_index: int,
        **kwargs: Any,
    ):
        """在原始转换前补抓 Responses 原生 reasoning 文本增量。

        Args:
            chunk: OpenAI Responses 原始流事件。
            current_index: 当前内容块索引。
            current_output_index: 当前输出项索引。
            current_sub_index: 当前子内容索引。
            kwargs: 透传给原始转换函数的其余参数。

        Returns:
            与原始转换函数相同结构的 (索引状态, 生成块) 元组。
        """
        if getattr(chunk, "type", None) == "response.reasoning_text.delta":
            delta = getattr(chunk, "delta", None)
            if delta:
                message = AIMessageChunk(
                    content=[
                        {
                            "index": current_index,
                            "type": "reasoning",
                            "summary": [
                                {"index": 0, "type": "summary_text", "text": str(delta)}
                            ],
                        }
                    ]
                )
                return (
                    current_index,
                    current_output_index,
                    current_sub_index,
                    ChatGenerationChunk(message=message),
                )
        return original(
            chunk,
            current_index,
            current_output_index,
            current_sub_index,
            **kwargs,
        )

    setattr(convert_responses_chunk, "_deepclaw_reasoning_text_patch", True)
    chat_models_base._convert_responses_chunk_to_generation_chunk = convert_responses_chunk


_install_responses_reasoning_text_patch()


def _delta_of(chunk: dict[str, Any]) -> dict[str, Any] | None:
    """提取 OpenAI 兼容流式 chunk 的 delta。

    Args:
        chunk: 原始 OpenAI 兼容流式 chunk。

    Returns:
        首个 choice 的 delta；不存在时返回 None。
    """
    choices = chunk.get("choices") or []
    if choices:
        delta = (choices[0] or {}).get("delta")
        return delta if isinstance(delta, dict) else None
    inner = (chunk.get("chunk") or {}).get("choices") or []
    if inner:
        delta = (inner[0] or {}).get("delta")
        return delta if isinstance(delta, dict) else None
    return None


def chat_gateway_options(headers: dict[str, str]) -> dict[str, Any]:
    """为使用自定义 Host 路由的聊天网关显式启用直连传输。

    Args:
        headers: 模型配置中的自定义请求头。
    """
    if any(name.lower() == "host" for name in headers):
        # 显式传入套接字选项使 LangChain 创建直连传输，避免自动代理按 URL 重写 Host。
        return {"http_socket_options": [(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)]}
    return {}


def get_chat_model(
    tags: list[str] | None = None,
    *,
    catalog_model: dict[str, Any] | None = None,
    reasoning_effort: str | None = None,
) -> ChatOpenAI:
    """创建聊天模型实例。

    Args:
        tags: 模型调用标签，未传时默认为 agent。
        catalog_model: 本轮选择的模型记录，未传时使用系统默认模型。
        reasoning_effort: 本轮推理等级，仅目录为该模型启用的值会被传给上游。

    Returns:
        配置当前 OpenAI 兼容接口的聊天模型。
    """
    from deepclaw import model_config

    selected = catalog_model or {}
    upstream_format = (
        selected.get("upstream_format") if selected else model_config.active_chat_upstream_format
    )
    headers = selected.get("request_headers", {}) if selected else model_config.active_chat_headers
    return ReasoningChatOpenAI(
        model=selected.get("name", settings.CHAT_MODEL_NAME),
        base_url=selected.get("api_base", settings.OPENAI_API_BASE),
        api_key=selected.get("api_key", settings.OPENAI_API_KEY) or model_config.KEYLESS_API_KEY,
        default_headers=headers,
        **chat_gateway_options(headers),
        use_responses_api=upstream_format == "responses",
        reasoning_effort=reasoning_effort if reasoning_effort in selected.get("reasoning_efforts", []) else None,
        streaming=True,
        stream_usage=True,
        tags=tags or ["agent"],
        profile={"max_input_tokens": selected.get("context_window") or settings.MODEL_CONTEXT_WINDOW},
        extra_body=DISABLE_THINKING_EXTRA_BODY.copy(),
    )


def get_chat_structured_output_format() -> StructuredOutputFormat:
    """返回当前聊天模型声明的结构化输出方式。

    Args:
        无。
    """
    from deepclaw import model_config

    selected = RUN_CHAT_STRUCTURED_OUTPUT_FORMAT.get()
    if selected in {"json_schema", "json_object", "none"}:
        return selected
    return model_config.active_chat_structured_output_format or DEFAULT_STRUCTURED_OUTPUT_FORMAT



def get_embedding_model() -> OpenAIEmbeddings:
    """创建向量模型实例。

    Args:
        无额外参数。
    """

    from deepclaw import model_config

    return OpenAIEmbeddings(
        model=settings.EMBEDDING_MODEL_NAME,
        **model_config.active_embedding_options,
    )
