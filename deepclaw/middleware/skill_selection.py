from __future__ import annotations

import asyncio
import concurrent.futures
import html
import re
from pathlib import Path
from typing import Any

from langchain.agents.middleware import AgentMiddleware, ExtendedModelResponse, ModelResponse
from langchain_core.messages import HumanMessage
from langgraph.types import Command, Overwrite

from deepclaw.constant import SKILL_RUNTIME_PATH, skill_user_key

_FRONTMATTER_PATTERN = re.compile(
    r"^\ufeff?---[ \t]*\r?\n.*?\r?\n---[ \t]*(?:\r?\n|$)",
    re.DOTALL,
)
_MAX_SKILL_FILE_BYTES = 1024 * 1024


class SkillSelectionMiddleware(AgentMiddleware):
    """把用户本轮选中的技能正文注入下一次模型调用。"""

    def __init__(self, *, runtime_root: Path = SKILL_RUNTIME_PATH) -> None:
        """初始化技能选择中间件。

        Args:
            runtime_root: 按用户物化技能时使用的运行时根目录。
        """
        super().__init__()
        self._runtime_root = runtime_root

    @staticmethod
    def _resolve_user_id(state: dict[str, Any], runtime: Any) -> str:
        """从运行时身份或状态中解析当前用户。

        Args:
            state: 当前图状态。
            runtime: LangGraph 运行时对象，可为空。

        Returns:
            当前用户标识。
        """
        server_info = getattr(runtime, "server_info", None)
        user = getattr(server_info, "user", None)
        identity = getattr(user, "identity", None)
        if identity:
            return str(identity)
        state_user_id = state.get("user_id") if isinstance(state, dict) else None
        return str(state_user_id or "default")

    @staticmethod
    async def _materialize(user_id: str) -> None:
        """异步物化当前用户已启用的技能目录。

        Args:
            user_id: 当前用户标识。
        """
        from deepclaw.web_backend.skills.service import skill_manager

        await skill_manager.materialize_skills(user_id)

    @staticmethod
    def _materialize_sync(user_id: str) -> None:
        """在同步回调中物化当前用户已启用的技能目录。

        Args:
            user_id: 当前用户标识。
        """
        coro = SkillSelectionMiddleware._materialize(user_id)
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            asyncio.run(coro)
            return
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(asyncio.run, coro).result()

    @staticmethod
    def _selected_names(state: dict[str, Any] | None) -> list[str]:
        """提取当前状态中的技能名称并保持顺序去重。

        Args:
            state: 当前图状态。

        Returns:
            去重后的技能名称列表。
        """
        raw_names = state.get("selected_skills") if isinstance(state, dict) else None
        if not isinstance(raw_names, list):
            return []
        return list(dict.fromkeys(name for name in raw_names if isinstance(name, str) and name))

    @staticmethod
    def _response_has_tool_calls(response: Any) -> bool:
        """判断模型响应是否仍需要继续调用工具。

        Args:
            response: 模型调用处理器返回的响应。

        Returns:
            响应中包含工具调用时返回 True。
        """
        messages = response.result if isinstance(response, ModelResponse) else [response]
        return any(getattr(message, "tool_calls", None) for message in messages)

    def _build_messages(
        self,
        *,
        user_id: str,
        names: list[str],
    ) -> list[HumanMessage]:
        """读取选中技能正文并构造临时注入消息。

        Args:
            user_id: 当前用户标识。
            names: 去重且已排序的技能名称列表。

        Returns:
            包含技能正文的临时消息列表。
        """
        skills_dir = self._runtime_root / skill_user_key(user_id) / "skills"
        messages: list[HumanMessage] = []
        for name in names:
            skill_file = (skills_dir / name / "SKILL.md").resolve()
            try:
                skill_file.relative_to(skills_dir.resolve())
            except ValueError:
                continue
            try:
                if skill_file.stat().st_size > _MAX_SKILL_FILE_BYTES:
                    continue
                content = skill_file.read_text(encoding="utf-8")
            except OSError:
                continue
            match = _FRONTMATTER_PATTERN.match(content)
            body = (content[match.end() :] if match else content).rstrip()
            escaped_name = html.escape(name, quote=True)
            escaped_path = html.escape(str(skill_file), quote=True)
            messages.append(
                HumanMessage(
                    content=(
                        f'<skill name="{escaped_name}" path="{escaped_path}">\n'
                        f"{body}\n</skill>"
                    ),
                    additional_kwargs={
                        "lc_source": "selected_skill",
                        "skill": {"name": name, "path": str(skill_file)},
                    },
                )
            )
        return messages

    def wrap_model_call(self, request, handler):  # noqa: ANN001
        """在同步模型调用请求中临时注入选中技能正文。

        Args:
            request: 当前模型请求。
            handler: 模型调用处理器。

        Returns:
            模型响应；最终回答完成后清空技能选择。
        """
        state = request.state if isinstance(request.state, dict) else {}
        names = self._selected_names(state)
        if not names:
            return handler(request)
        user_id = self._resolve_user_id(state, getattr(request, "runtime", None))
        self._materialize_sync(user_id)
        messages = self._build_messages(user_id=user_id, names=names)
        skill_request = (
            request.override(messages=[*request.messages, *messages]) if messages else request
        )
        response = handler(skill_request)
        if self._response_has_tool_calls(response):
            return response
        return ExtendedModelResponse(
            model_response=response,
            command=Command(update={"selected_skills": Overwrite([])}),
        )

    async def awrap_model_call(self, request, handler):  # noqa: ANN001
        """在异步模型调用请求中临时注入选中技能正文。

        Args:
            request: 当前模型请求。
            handler: 模型调用处理器。

        Returns:
            模型响应；最终回答完成后清空技能选择。
        """
        state = request.state if isinstance(request.state, dict) else {}
        names = self._selected_names(state)
        if not names:
            return await handler(request)
        user_id = self._resolve_user_id(state, getattr(request, "runtime", None))
        await self._materialize(user_id)
        messages = self._build_messages(user_id=user_id, names=names)
        skill_request = (
            request.override(messages=[*request.messages, *messages]) if messages else request
        )
        response = await handler(skill_request)
        if self._response_has_tool_calls(response):
            return response
        return ExtendedModelResponse(
            model_response=response,
            command=Command(update={"selected_skills": Overwrite([])}),
        )
