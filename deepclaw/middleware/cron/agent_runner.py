from __future__ import annotations

import time
from typing import Any, Protocol

from fastapi import FastAPI
from langchain_core.messages import HumanMessage
from loguru import logger

from deepclaw.agents.general.utils import sync_skills_store
from deepclaw.middleware.cron.schedule_store import ScheduledRun
from deepclaw.middleware.cron.schemas import ScheduleRequest
from deepclaw.settings import settings
from deepclaw.utils.model_factory import (
    RUN_CHAT_MODEL,
    RUN_CHAT_STRUCTURED_OUTPUT_FORMAT,
    get_chat_model,
)
from deepclaw.web_backend.agent.run_manager import AgentAuthUser, LANGGRAPH_AUTH_USER_KEY
from deepclaw.web_backend.agent_config_store import get_agent_config_store
from deepclaw.web_backend.model_store import find_chat_model


class ScheduledAgentRunner(Protocol):
    """定时任务使用的完整智能体运行接口。"""

    async def generate(self, run: ScheduledRun, task: ScheduleRequest) -> str:
        """执行一次完整智能体运行并返回最终正文。

        Args:
            run: 当前定时任务执行记录。
            task: 本次执行保存的任务配置快照。

        Returns:
            智能体最终回答正文。
        """

        ...


def _content_to_text(content: Any) -> str:
    """把 LangChain 消息内容转换为可交付文本。

    Args:
        content: 字符串或内容块列表形式的模型消息正文。

    Returns:
        去除首尾空白后的文本。
    """

    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""

    fragments: list[str] = []
    for block in content:
        if isinstance(block, str):
            fragments.append(block)
            continue
        if not isinstance(block, dict):
            continue
        block_type = str(block.get("type") or "")
        text = block.get("text")
        if block_type in {"text", "output_text"} and isinstance(text, str):
            fragments.append(text)
    return "".join(fragments).strip()


def extract_final_agent_text(state: Any) -> str:
    """从完整智能体最终状态中提取最后一条有效回答。

    Args:
        state: LangGraph 图执行后返回的状态。

    Returns:
        最后一条带正文的 AI 消息。

    Raises:
        ValueError: 智能体只调用了工具或等待人工交互，没有可交付正文。
    """

    values = state if isinstance(state, dict) else getattr(state, "values", None)
    messages = values.get("messages") if isinstance(values, dict) else None
    for message in reversed(messages or []):
        if getattr(message, "type", None) != "ai":
            continue
        text = _content_to_text(getattr(message, "content", None))
        if text:
            return text
    if isinstance(values, dict) and values.get("__interrupt__"):
        raise ValueError("定时任务需要人工交互，无法在无人值守模式下继续执行。")
    raise ValueError("智能体未返回可交付正文。")


def build_schedule_prompt(task: ScheduleRequest, run: ScheduledRun) -> str:
    """构建定时任务进入完整智能体时使用的用户消息。

    Args:
        task: 任务配置快照。
        run: 当前执行记录。

    Returns:
        带计划执行时间和任务要求的用户提示词。
    """

    scheduled_at = run.response().scheduled_at.isoformat()
    return (
        "这是由定时任务自动触发的一次执行。请使用当前账号可用的系统提示词、工具和知识能力完成任务。"
        f"本次计划执行时间（UTC）：{scheduled_at}。"
        "最终回答必须包含可直接交付的结果，生成文件时还必须展示可下载的文件链接。\n\n"
        f"任务要求：\n{task.content}"
    )


class AppScheduleAgentRunner:
    """通过应用内同一智能体图执行定时任务。

    Args:
        app: 已完成智能体运行时预热的 FastAPI 应用。
    """

    def __init__(self, app: FastAPI) -> None:
        """保存定时任务执行所需的 FastAPI 应用。

        Args:
            app: 当前应用实例。
        """

        self.app = app

    async def _prepare_user_store(self, user_id: str) -> None:
        """按账号物化技能，并在 Store 后端下同步到当前账号命名空间。

        Args:
            user_id: 定时任务所属账号。
        """

        from deepclaw.web_backend.skills.service import skill_manager

        effective_skills = await skill_manager.materialize_skills(user_id)
        backend_type, _ = await get_agent_config_store().load_runtime()
        langgraph_store = getattr(self.app.state, "store", None)
        if backend_type != "store" or langgraph_store is None:
            return
        await sync_skills_store(effective_skills, langgraph_store, user_id)

    async def generate(self, run: ScheduledRun, task: ScheduleRequest) -> str:
        """进入完整智能体流程并返回最终可交付正文。

        Args:
            run: 当前定时任务执行记录。
            task: 本次执行保存的任务配置快照。

        Returns:
            智能体最终回答正文。
        """

        started = time.monotonic()
        registry = self.app.state.agent_registry
        runtime_cache = self.app.state.agent_runtime_cache
        agent = registry.resolve(None)
        backend_type, configured_runtime_mode = await get_agent_config_store().load_runtime()
        supported_runtime_modes = getattr(agent, "runtime_modes", frozenset({"standard"}))
        runtime_mode = (
            configured_runtime_mode
            if configured_runtime_mode in supported_runtime_modes
            else "standard"
        )
        graph = await runtime_cache.get_graph(
            self.app,
            agent,
            self.app.state.checkpointer,
            self.app.state.store,
            runtime_mode=runtime_mode,
            backend_type=backend_type,
        )
        await self._prepare_user_store(run.owner)
        thread_id = f"scheduled-task-{run.id}"
        config = {
            "recursion_limit": settings.AGUI_RUN_RECURSION_LIMIT,
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": "scheduled-task",
                LANGGRAPH_AUTH_USER_KEY: AgentAuthUser(identity=run.owner),
            },
        }
        state = {
            "messages": [HumanMessage(content=build_schedule_prompt(task, run))],
            "user_id": run.owner,
            "internet_search": True,
            "deep_thinking": False,
            "mcp_config": None,
            "index_names": [],
            "device_id": None,
            "header_info": {},
        }
        # 与问答一致：显式选用模型目录中的当前默认聊天模型，复用同一个通用智能体图。
        selected_model = await find_chat_model(None)
        model_token = None
        structured_output_token = None
        if selected_model is not None:
            model_token = RUN_CHAT_MODEL.set(get_chat_model(catalog_model=selected_model))
            structured_output_token = RUN_CHAT_STRUCTURED_OUTPUT_FORMAT.set(
                selected_model.get("structured_output_format", "json_schema")
            )
        logger.info(
            "定时任务智能体开始 run_id={} job_id={} owner={} agent_id={} model_id={} thread_id={}",
            run.id,
            run.job_id,
            run.owner,
            agent.agent_id,
            selected_model.get("id") if selected_model else "default",
            thread_id,
        )
        try:
            result = await graph.ainvoke(state, config=config)
            content = extract_final_agent_text(result)
        except Exception:
            logger.exception(
                "定时任务智能体失败 run_id={} job_id={} owner={} thread_id={} duration_ms={:.2f}",
                run.id,
                run.job_id,
                run.owner,
                thread_id,
                (time.monotonic() - started) * 1000,
            )
            raise
        finally:
            if model_token is not None:
                RUN_CHAT_MODEL.reset(model_token)
            if structured_output_token is not None:
                RUN_CHAT_STRUCTURED_OUTPUT_FORMAT.reset(structured_output_token)
        logger.info(
            "定时任务智能体完成 run_id={} job_id={} owner={} duration_ms={:.2f} content_chars={}",
            run.id,
            run.job_id,
            run.owner,
            (time.monotonic() - started) * 1000,
            len(content),
        )
        return content
