from types import SimpleNamespace

from langchain_core.messages.ai import AIMessageChunk

import deepclaw.utils.model_factory  # noqa: F401  导入即安装 Responses 推理增量补丁
from deepclaw.utils.model_factory import (
    DISABLE_THINKING_EXTRA_BODY,
    RUN_CHAT_STRUCTURED_OUTPUT_FORMAT,
    ReasoningChatOpenAI,
    get_chat_model,
    get_chat_structured_output_format,
)


def _convert(model: ReasoningChatOpenAI, chunk: dict) -> AIMessageChunk:
    """将原始 OpenAI 兼容 chunk 转为 AIMessageChunk。

    Args:
        model: 待测试的聊天模型。
        chunk: 原始 OpenAI 兼容流式 chunk。

    Returns:
        转换后的模型消息分片。
    """
    generation_chunk = model._convert_chunk_to_generation_chunk(
        chunk,
        AIMessageChunk,
    )
    assert generation_chunk is not None
    return generation_chunk.message


def test_reasoning_chat_openai_preserves_native_reasoning_content() -> None:
    """验证兼容网关原生 reasoning_content 会被保留。"""
    model = ReasoningChatOpenAI(
        model="gpt-5.5",
        base_url="https://api.openai.com/v1",
        api_key="test",
    )
    message = _convert(
        model,
        {
            "id": "chatcmpl-native",
            "choices": [
                {
                    "delta": {"reasoning_content": "先分析问题"},
                    "finish_reason": None,
                }
            ],
        },
    )

    assert message.content == ""
    assert message.additional_kwargs["reasoning_content"] == "先分析问题"


def test_chat_model_uses_configured_upstream_format():
    """验证旧模型沿用兼容协议，Responses 模型使用原生请求体。"""
    config = {"name": "test-model", "api_base": "http://localhost:7869/v1", "api_key": "test"}

    legacy = get_chat_model(catalog_model=config)
    legacy_payload = legacy._get_request_payload("hello")
    assert "messages" in legacy_payload
    assert legacy_payload["extra_body"]["thinking"] == {"type": "disabled"}
    assert "tool_choice" not in legacy_payload
    assert "tool_choice" not in legacy_payload["extra_body"]

    responses = get_chat_model(catalog_model={**config, "upstream_format": "responses"})
    responses_payload = responses._get_request_payload(
        "hello", extra_body={**DISABLE_THINKING_EXTRA_BODY, "response_format": {"type": "json_object"}},
    )
    assert "input" in responses_payload
    assert "messages" not in responses_payload
    assert "extra_body" not in responses_payload


def test_reasoning_effort_is_forwarded_only_when_configured() -> None:
    """验证未启用的等级会被忽略，两种协议按各自格式发送已启用的等级。"""
    model = {"name": "test-model", "api_base": "http://localhost:7869/v1", "api_key": "test"}
    default = get_chat_model(catalog_model=model, reasoning_effort="high")
    assert "reasoning_effort" not in default._get_request_payload("hello")

    model["reasoning_efforts"] = ["high"]
    legacy = get_chat_model(catalog_model=model, reasoning_effort="high")
    assert legacy._get_request_payload("hello")["reasoning_effort"] == "high"

    model["upstream_format"] = "responses"
    responses = get_chat_model(catalog_model=model, reasoning_effort="high")
    payload = responses._get_request_payload("hello")
    assert payload["reasoning"] == {"effort": "high"}
    assert "reasoning_effort" not in payload


def test_responses_reasoning_text_delta_is_preserved() -> None:
    """验证 Responses 模式下的原生 reasoning_text 增量会转成推理内容。"""
    import langchain_openai.chat_models.base as chat_models_base
    from ag_ui_langgraph.utils import resolve_reasoning_content

    converter = chat_models_base._convert_responses_chunk_to_generation_chunk
    chunk = SimpleNamespace(
        type="response.reasoning_text.delta",
        delta="先分析问题",
        content_index=0,
        output_index=0,
    )
    _, _, _, generation_chunk = converter(chunk, 0, 0, 0)
    assert generation_chunk is not None
    assert resolve_reasoning_content(generation_chunk.message) == {
        "type": "text",
        "text": "先分析问题",
        "index": 0,
    }


def test_responses_payload_strips_in_progress_reasoning_status() -> None:
    """验证历史 reasoning block 的瞬时 in_progress 状态不会随请求回放。"""
    from langchain_core.messages import AIMessage, HumanMessage

    model = get_chat_model(
        catalog_model={
            "name": "test-model",
            "api_base": "http://localhost:7869/v1",
            "api_key": "test",
            "upstream_format": "responses",
        }
    )
    messages = [
        HumanMessage(content="查询天气"),
        AIMessage(
            content=[
                {
                    "type": "reasoning",
                    "id": "rs_in_progress",
                    "summary": [],
                    "content": [],
                    "status": "in_progress",
                    "encrypted_content": "enc-1",
                    "index": 0,
                },
                {
                    "type": "reasoning",
                    "id": "rs_completed",
                    "summary": [],
                    "content": [],
                    "status": "completed",
                    "encrypted_content": "enc-2",
                    "index": 1,
                },
                {"type": "text", "text": "好的"},
            ]
        ),
        HumanMessage(content="继续"),
    ]
    payload = model._get_request_payload(messages)
    reasoning_items = {
        item["id"]: item for item in payload["input"] if item.get("type") == "reasoning"
    }
    assert "status" not in reasoning_items["rs_in_progress"]
    assert reasoning_items["rs_completed"]["status"] == "completed"


def test_chat_structured_output_format_follows_current_model_context() -> None:
    """验证后处理结构化输出方式跟随本轮所选模型。

    Args:
        无。
    """
    token = RUN_CHAT_STRUCTURED_OUTPUT_FORMAT.set("json_object")
    try:
        assert get_chat_structured_output_format() == "json_object"
    finally:
        RUN_CHAT_STRUCTURED_OUTPUT_FORMAT.reset(token)
