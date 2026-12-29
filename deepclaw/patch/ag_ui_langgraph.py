"""AG-UI LangGraph 适配层补丁。

运行配置独立传递给 LangGraph，避免 AG-UI 将服务端身份和会话标识复制到工具上下文。

`ag_ui_langgraph` 在处理 `on_chat_model_stream` 事件时，只要分片携带推理内容
（`additional_kwargs.reasoning_content`）就只发送推理事件并提前返回。部分模型
会把「最后一段推理」和「第一段正文」放进同一个分片，此时正文会被静默丢弃：
短回答会整段丢失，长回答会丢掉开头几个字。这里在图的流式事件上做一次拆分，
把这种分片拆成「纯推理」和「纯正文」两个事件，保证推理与正文都不丢。
"""

import functools
from collections.abc import AsyncIterator
from typing import Any, Literal

import ag_ui_langgraph.agent as ag_ui_langgraph_agent_module
from ag_ui_langgraph import LangGraphAgent
from ag_ui_langgraph.utils import resolve_message_content, resolve_reasoning_content
from langchain_core.messages import BaseMessage, get_notification_metadata
from langchain_core.runnables import RunnableConfig


_WRAPPER_MARK = "__deepclaw_reasoning_split__"
_METADATA_PATCH_MARK = "_deepclaw_async_subagent_notification_metadata"
_REASONING_BLOCK_TYPES = {"thinking", "reasoning", "reasoning_content"}


class DeepClawLangGraphAgent(LangGraphAgent):
    """为 AG-UI 运行保留独立的 LangGraph 配置和工具上下文。"""

    def get_stream_kwargs(
        self,
        input: Any,
        subgraphs: bool = False,
        version: Literal["v1", "v2"] = "v2",
        config: RunnableConfig | None = None,
        context: dict[str, Any] | None = None,
        fork: Any = None,
    ) -> dict[str, Any]:
        """构造流式调用参数，只将显式传入的应用上下文交给工具。

        Args:
            input: LangGraph 输入。
            subgraphs: 是否订阅子图事件。
            version: 流式事件版本。
            config: 包含可信身份和会话 ID 的运行配置。
            context: 显式传入的应用上下文。
            fork: 时间旅行调用的附加参数。
        """
        kwargs = super().get_stream_kwargs(
            input=input, subgraphs=subgraphs, version=version, context=context,
        )
        if config:
            kwargs["config"] = config
        if fork:
            kwargs.update(fork)
        return kwargs


def _message_text(chunk: Any) -> str:
    """读取模型分片中的正文文本。

    Args:
        chunk: LangChain 模型分片。

    Returns:
        分片中的正文文本；不存在时返回空串。
    """
    content = getattr(chunk, "content", None)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return resolve_message_content(content) or ""
    return ""


def _has_reasoning(chunk: Any) -> bool:
    """判断模型分片是否携带推理内容。

    Args:
        chunk: LangChain 模型分片。

    Returns:
        分片包含推理内容时返回 True。
    """
    try:
        return resolve_reasoning_content(chunk) is not None
    except Exception:
        return False


def _drop_message_text(chunk: Any) -> Any:
    """复制分片并清空正文。

    Args:
        chunk: 原始模型分片。

    Returns:
        仅保留推理内容的模型分片。
    """
    content = getattr(chunk, "content", None)
    if isinstance(content, list):
        kept = [
            block
            for block in content
            if not (isinstance(block, dict) and block.get("type") == "text")
        ]
        return chunk.model_copy(update={"content": kept})
    return chunk.model_copy(update={"content": ""})


def _drop_reasoning_text(chunk: Any) -> Any:
    """复制分片并移除推理内容。

    Args:
        chunk: 原始模型分片。

    Returns:
        仅保留正文内容的模型分片。
    """
    additional = dict(getattr(chunk, "additional_kwargs", None) or {})
    additional.pop("reasoning_content", None)
    additional.pop("reasoning", None)
    update: dict[str, Any] = {"additional_kwargs": additional}
    content = getattr(chunk, "content", None)
    if isinstance(content, list):
        update["content"] = [
            block
            for block in content
            if not (
                isinstance(block, dict)
                and block.get("type") in _REASONING_BLOCK_TYPES
            )
        ]
    return chunk.model_copy(update=update)


def _replace_chunk(event: dict[str, Any], chunk: Any) -> dict[str, Any]:
    """替换事件中的模型分片。

    Args:
        event: 原始 LangGraph 流式事件。
        chunk: 替换后的模型分片。

    Returns:
        携带新分片的事件副本。
    """
    data = dict(event.get("data") or {})
    data["chunk"] = chunk
    return {**event, "data": data}


async def split_reasoning_text_events(
    stream: AsyncIterator[dict[str, Any]],
) -> AsyncIterator[dict[str, Any]]:
    """拆分同时携带推理与正文的模型分片事件。

    Args:
        stream: LangGraph 原始流式事件。

    Yields:
        拆分后的流式事件。
    """
    async for event in stream:
        if event.get("event") != "on_chat_model_stream":
            yield event
            continue
        chunk = (event.get("data") or {}).get("chunk")
        if chunk is None:
            yield event
            continue
        if not _message_text(chunk) or not _has_reasoning(chunk):
            yield event
            continue
        yield _replace_chunk(event, _drop_message_text(chunk))
        yield _replace_chunk(event, _drop_reasoning_text(chunk))


def install_reasoning_text_split(graph: Any) -> Any:
    """为编译图安装推理与正文分片拆分包装。

    Args:
        graph: 原始 LangGraph 编译图。

    Returns:
        同一个图对象；重复调用不会重复包装。
    """
    if graph is None or not hasattr(graph, "astream_events"):
        return graph
    original = graph.astream_events
    if getattr(original, _WRAPPER_MARK, False):
        return graph

    @functools.wraps(original)
    def astream_events(*args: Any, **kwargs: Any) -> AsyncIterator[dict[str, Any]]:
        return split_reasoning_text_events(original(*args, **kwargs))

    setattr(astream_events, _WRAPPER_MARK, True)
    graph.astream_events = astream_events
    return graph


def _notification_metadata_for_message(message: BaseMessage) -> dict[str, Any] | None:
    """提取异步子代理通知 metadata，兼容新旧两种附加字段。

    Args:
        message: 待转换的 LangChain 消息。

    Returns:
        通知 metadata 字典；普通消息返回 None。
    """
    metadata = get_notification_metadata(message)
    if metadata is not None:
        return dict(metadata)
    additional = getattr(message, "additional_kwargs", None) or {}
    legacy = additional.get("deepagents_notification")
    if isinstance(legacy, dict):
        return {"source": "async_subagent", "data": dict(legacy)}
    return None


def install_notification_metadata_patch() -> None:
    """包装 ag_ui_langgraph 的消息转换，保留异步子代理通知 metadata。

    Args:
        无。
    """
    current = getattr(ag_ui_langgraph_agent_module, "langchain_messages_to_agui", None)
    if current is None or getattr(current, _METADATA_PATCH_MARK, False):
        return
    base_converter = current

    def convert_with_notification_metadata(messages: list[BaseMessage]) -> list[Any]:
        """在原始转换结果上补充异步子代理通知 metadata。

        Args:
            messages: 待转换的 LangChain 消息列表。

        Returns:
            转换后的 AG-UI 消息列表。
        """
        converted = base_converter(messages)
        metadata_entries: list[tuple[str | None, str, dict[str, Any]]] = []
        for message in messages:
            metadata = _notification_metadata_for_message(message)
            if metadata is None:
                continue
            content = getattr(message, "content", "")
            text = resolve_message_content(content) if isinstance(content, list) else str(content)
            metadata_entries.append(
                (str(message.id) if getattr(message, "id", None) else None, text, metadata)
            )
        if not metadata_entries:
            return converted

        remaining = list(metadata_entries)
        result: list[Any] = []
        for item in converted:
            item_id = str(getattr(item, "id", "") or "")
            matched: dict[str, Any] | None = None
            if getattr(item, "role", None) in {"user", "human"}:
                for index, (entry_id, _text, metadata) in enumerate(remaining):
                    if entry_id is not None and entry_id == item_id:
                        matched = metadata
                        remaining.pop(index)
                        break
                if matched is None:
                    item_text = str(getattr(item, "content", ""))
                    for index, (_entry_id, text, metadata) in enumerate(remaining):
                        if text and text == item_text:
                            matched = metadata
                            remaining.pop(index)
                            break
            if matched is not None:
                try:
                    item = item.model_copy(update={"metadata": matched})
                except AttributeError:
                    setattr(item, "metadata", matched)
            result.append(item)
        return result

    setattr(convert_with_notification_metadata, _METADATA_PATCH_MARK, True)
    ag_ui_langgraph_agent_module.langchain_messages_to_agui = convert_with_notification_metadata


install_notification_metadata_patch()
