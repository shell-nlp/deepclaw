"""后台任务结果转换与父代理通知消息构造。"""

from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, ToolMessage, add_notification_metadata
from langgraph.types import Command

from deepclaw.background_tasks.models import (
    BackgroundTaskRecord,
    BackgroundTaskStatus,
    clip_text,
)
from deepclaw.background_tasks.runtime import BackgroundTaskOutcome


BACKGROUND_TASK_NOTIFICATION_SOURCE = "background_task"


def message_content_to_text(content: Any) -> str:
    """把 LangChain / AG-UI 消息内容统一转换为纯文本。

    Args:
        content: 字符串、内容块数组或任意对象。
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "\n".join(part for part in parts if part)
    if isinstance(content, dict):
        text = content.get("text")
        if isinstance(text, str):
            return text
    if content is None:
        return ""
    try:
        return json.dumps(content, ensure_ascii=False, default=str)
    except TypeError:
        return str(content)


def _extract_message_content(result: Any) -> tuple[str, BackgroundTaskStatus, dict[str, Any]]:
    """从 ToolMessage 或 Command 中提取结果文本和状态。

    Args:
        result: 工具返回的 ToolMessage、Command 或其它值。
    """
    if isinstance(result, ToolMessage):
        text = message_content_to_text(result.content)
        status = (
            BackgroundTaskStatus.ERROR
            if getattr(result, "status", None) == "error"
            else BackgroundTaskStatus.SUCCESS
        )
        metadata: dict[str, Any] = {}
        artifact = getattr(result, "artifact", None)
        if artifact is not None:
            metadata["artifact"] = artifact
        return text, status, metadata

    if isinstance(result, Command):
        update = result.update if isinstance(result.update, dict) else {}
        messages = update.get("messages")
        if isinstance(messages, list) and messages:
            for item in reversed(messages):
                if isinstance(item, BaseMessage):
                    text = message_content_to_text(item.content)
                    status = BackgroundTaskStatus.SUCCESS
                    if isinstance(item, ToolMessage) and getattr(item, "status", None) == "error":
                        status = BackgroundTaskStatus.ERROR
                    return text, status, {"command_update_keys": sorted(str(key) for key in update)}
        fallback = {key: value for key, value in update.items() if key != "messages"}
        return (
            json.dumps(fallback, ensure_ascii=False, default=str) if fallback else "",
            BackgroundTaskStatus.SUCCESS,
            {"command_update_keys": sorted(str(key) for key in update)},
        )

    if isinstance(result, list):
        parts: list[str] = []
        status = BackgroundTaskStatus.SUCCESS
        for item in result:
            text, item_status, _metadata = _extract_message_content(item)
            if text:
                parts.append(text)
            if item_status == BackgroundTaskStatus.ERROR:
                status = BackgroundTaskStatus.ERROR
        return "\n".join(parts), status, {}

    return message_content_to_text(result), BackgroundTaskStatus.SUCCESS, {}


def tool_result_to_outcome(result: Any) -> BackgroundTaskOutcome:
    """把任意工具返回值转换为可持久化的后台任务结果。

    Args:
        result: 工具执行返回值。
    """
    text, status, metadata = _extract_message_content(result)
    return BackgroundTaskOutcome(
        content=text,
        status=status,
        summary=clip_text(text, 240),
        error=clip_text(text, 1000) if status == BackgroundTaskStatus.ERROR else None,
        metadata=metadata,
    )


def _escape_notification_text(value: str) -> str:
    """转义通知标签中的特殊字符，避免结果内容伪造通知边界。

    Args:
        value: 原始文本。
    """
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_background_task_event(task: BackgroundTaskRecord) -> dict[str, Any]:
    """构造可持久化和展示的后台任务通知事件。

    Args:
        task: 后台任务记录。
    """
    event: dict[str, Any] = {
        "task_id": task.task_id,
        "agent_name": task.agent_name,
        "tool_name": task.tool_name,
        "status": task.status.value,
        "title": task.title,
    }
    if task.summary:
        event["summary"] = task.summary
    return event


def build_background_task_notification(task: BackgroundTaskRecord) -> HumanMessage:
    """构造注入父代理消息流的后台任务完成通知。

    Args:
        task: 已进入终态的后台任务记录。
    """
    event = build_background_task_event(task)
    header = (
        "<background-task-notification>\n"
        f"<task-id>{_escape_notification_text(task.task_id)}</task-id>\n"
        f"<tool-name>{_escape_notification_text(task.tool_name)}</tool-name>\n"
        f"<agent-name>{_escape_notification_text(task.agent_name)}</agent-name>\n"
        f"<status>{_escape_notification_text(task.status.value)}</status>\n"
        f"<title>{_escape_notification_text(task.title)}</title>\n"
        "</background-task-notification>"
    )
    blocks: list[dict[str, str]] = [{"type": "text", "text": header}]
    if task.result_text:
        blocks.append(
            {
                "type": "text",
                "text": (
                    "<result>\n"
                    f"{_escape_notification_text(task.result_text)}\n"
                    "</result>"
                ),
            }
        )
    if task.error and task.status != BackgroundTaskStatus.SUCCESS:
        blocks.append(
            {
                "type": "text",
                "text": f"<error>{_escape_notification_text(task.error)}</error>",
            }
        )
    if task.status == BackgroundTaskStatus.SUCCESS:
        next_step = "任务已经完成。请结合结果继续处理，必要时向用户说明。"
    elif (
        task.status == BackgroundTaskStatus.CANCELLED
        and task.metadata.get("cancelled_by") == "user"
    ):
        next_step = (
            "该子智能体任务已被用户手动停止。请尊重用户决定，不要自动重试同一任务；"
            "请向用户说明已停止，并等待用户进一步指示。"
        )
    elif task.status == BackgroundTaskStatus.CANCELLED:
        next_step = "任务已取消。请根据情况决定是否重试或告知用户。"
    else:
        next_step = "任务未成功完成。请根据错误信息决定重试、换方案或告知用户。"
    blocks.append({"type": "text", "text": next_step})
    message = HumanMessage(
        id=f"background_task_{task.task_id}",
        content=blocks,
    )
    return add_notification_metadata(
        message,
        source=BACKGROUND_TASK_NOTIFICATION_SOURCE,
        data=event,
    )