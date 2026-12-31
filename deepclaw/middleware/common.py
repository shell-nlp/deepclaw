import os
from typing import cast

from langchain.agents.middleware import AgentMiddleware, ToolCallRequest
from langchain_core.callbacks import adispatch_custom_event
from langchain_core.messages import SystemMessage, ToolMessage
from loguru import logger

from deepclaw.agents.general.state import StateSchema
from deepclaw.utils import get_current_time
from deepclaw.utils.model_factory import RUN_CHAT_MODEL


def get_request_header_info(request) -> dict:
    """从运行时上下文读取请求头字典。

    Args:
        request: LangChain 当前模型调用请求。

    Returns:
        请求头字典；上下文不存在或类型不符时返回空字典。
    """
    runtime = getattr(request, "runtime", None)
    runtime_context = getattr(runtime, "context", None)
    context = runtime_context.model_dump() if hasattr(runtime_context, "model_dump") else runtime_context
    raw_header_info = context.get("header_info") if isinstance(context, dict) else None
    return dict(raw_header_info) if isinstance(raw_header_info, dict) else {}

# https://github.com/CopilotKit/CopilotKit/issues/2646
async def _emit_tool_execution_finished(tool_call_id: str, status: str) -> None:
    """发送工具执行结束自定义事件，供前端同步工具生命周期状态。

    Args:
        tool_call_id: 当前工具调用标识。
        status: 工具执行状态，success 或 error。
    """
    try:
        await adispatch_custom_event(
            "deepclaw_tool_execution_finished",
            {"tool_call_id": tool_call_id, "status": status},
        )
    except RuntimeError:
        # 独立调用中间件时可能没有 LangChain 回调上下文。
        pass

class BusinessMiddleware(AgentMiddleware):
    """业务中间件，用于处理业务相关的逻辑"""

    state_schema = StateSchema

    def __init__(self) -> None:
        self.tools = []
        if os.getenv("TAVILY_API_KEY"):
            logger.info("TAVILY_API_KEY 已配置，将添加 TavilySearch 工具")
            from langchain_tavily.tavily_search import TavilySearch

            self.tools.append(TavilySearch())

    def _override_system_message(self, request):
        current_time = get_current_time()
        prompt_suffix = f"""## 系统时间{current_time}

## 文件输出展示（强制）
- 当 write_chat_file 或导出的文件工具调用成功并返回 name、download_url 时，最终回答正文必须展示全部生成文件。
- 每个文件都必须使用 Markdown 链接格式：[返回的 name](返回的 download_url)。
- 链接目标必须逐字复制工具返回的 download_url，保留完整的 `/api/files/` 前缀，不得改写为 localhost 绝对地址、省略前缀的相对地址或其他路径。
- 不得只回复“已生成”，不得只提供 file_id、纯文本 URL 或让用户自行去文件列表查找。
- 即使用户要求的内容已经直接写在正文中，也必须在回答中单独展示生成文件。
"""
        if request.system_message is not None:
            new_system_content = [
                *request.system_message.content_blocks,
                {"type": "text", "text": f"\n\n{prompt_suffix}"},
            ]
        else:
            new_system_content = [{"type": "text", "text": prompt_suffix}]

        new_system_message = SystemMessage(content=cast("list[str | dict[str, str]]", new_system_content))
        return new_system_message

    def wrap_model_call(self, request, handler):
        selected_model = RUN_CHAT_MODEL.get()
        if selected_model is not None:
            request = request.override(model=selected_model)
        state = request.state or {}
        internet_search = bool(state.get("internet_search", False))
        knowledge_enabled = state.get("knowledge_enabled")
        if knowledge_enabled is None:
            knowledge_enabled = bool(state.get("index_names"))
        knowledge_available = bool(knowledge_enabled) and bool(state.get("index_names"))
        deep_thinking = bool(state.get("deep_thinking", False) or getattr(selected_model, "reasoning_effort", None))
        filtered_tools = list(request.tools)
        if not internet_search:
            # 禁用互联网搜索相关的工具调用
            filtered_tools = [tool for tool in filtered_tools if tool.name != "tavily_search"]
        if not knowledge_available:
            # 关闭知识库检索时不向模型暴露 retrieve_context。
            filtered_tools = [tool for tool in filtered_tools if tool.name != "retrieve_context"]
        if len(filtered_tools) != len(request.tools):
            request = request.override(tools=filtered_tools)

        if hasattr(request, "model_settings"):
            model_settings = request.model_settings.copy()
        else:
            model_settings = {}
        if deep_thinking:
            # 为模型调用添加深度思考参数
            model_settings["extra_body"] = model_settings.get("extra_body", {})
            model_settings["extra_body"]["chat_template_kwargs"] = {"enable_thinking": True}
            model_settings["extra_body"]["thinking"] = {"type": "enabled"}
            request = request.override(model_settings=model_settings)
        else:
            # 移除深度思考参数
            model_settings["extra_body"] = model_settings.get("extra_body", {})
            model_settings["extra_body"]["chat_template_kwargs"] = {"enable_thinking": False}
            model_settings["extra_body"]["thinking"] = {"type": "disabled"}
            request = request.override(model_settings=model_settings)
        return handler(request.override(system_message=self._override_system_message(request)))

    async def awrap_model_call(self, request, handler):
        return await self.wrap_model_call(request, handler)

    async def awrap_tool_call(self, request: ToolCallRequest, handler):
        """将工具执行异常转换为可供模型修正参数的错误消息。

        Args:
            request: 当前工具调用请求。
            handler: 执行实际工具调用的异步处理器。

        Returns:
            正常工具结果，或携带原工具调用标识的错误 ToolMessage。
        """
        tool_call_id = request.tool_call.get("id")
        if tool_call_id:
            try:
                await adispatch_custom_event("deepclaw_tool_execution_started", {"tool_call_id": tool_call_id})
            except RuntimeError:
                # 独立调用中间件时可能没有 LangChain 回调上下文。
                pass
        try:
            result = await handler(request)
            if tool_call_id:
                finished_status = "error" if getattr(result, "status", None) == "error" else "success"
                await _emit_tool_execution_finished(tool_call_id, finished_status)
            return result
        except Exception as exc:
            tool_call = request.tool_call
            tool_name = tool_call.get("name", "未知工具")
            logger.warning("工具执行失败，已返回给模型修正: {}: {}", tool_name, exc)
            if tool_call_id:
                await _emit_tool_execution_finished(tool_call_id, "error")
            return ToolMessage(
                content=f"工具 {tool_name} 执行失败：{exc}",
                tool_call_id=tool_call["id"],
                status="error",
            )
