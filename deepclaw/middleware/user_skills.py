from __future__ import annotations

import asyncio
import concurrent.futures
from pathlib import Path
from typing import Any

from deepagents.middleware._utils import append_to_system_message
from deepagents.middleware.skills import (
    SkillsMiddleware,
    SkillsStateUpdate,
    _alist_skills_with_errors,
    _list_skills_with_errors,
)

from deepclaw.constant import SKILL_RUNTIME_PATH, skill_user_key


class UserSkillsMiddleware(SkillsMiddleware):
    """按运行用户动态加载其个人与共用技能。

    DeepAgents 默认的 SkillsMiddleware 只接受静态技能源；local_shell 后端下
    多个用户共享同一张 Agent 图，需要在每次运行前按用户身份定位技能目录。
    """

    def __init__(
        self,
        *,
        backend: Any,
        runtime_root: Path = SKILL_RUNTIME_PATH,
    ) -> None:
        """初始化按用户解析的技能中间件。

        Args:
            backend: DeepAgents 后端实例。
            runtime_root: 运行时技能根目录。
        """

        super().__init__(backend=backend, sources=[str(runtime_root)])
        self._runtime_root = runtime_root

    @property
    def name(self) -> str:
        """保持与默认 SkillsMiddleware 相同的名称以替换默认实现。"""

        return "SkillsMiddleware"

    def _sources_for(self, user_id: str) -> list[str]:
        """返回指定用户的有效技能目录。"""

        return [str(self._runtime_root / skill_user_key(user_id) / "skills")]

    @staticmethod
    def _resolve_user_id(state: dict[str, Any], runtime: Any) -> str:
        """从运行时身份或状态中解析当前用户。"""

        server_info = getattr(runtime, "server_info", None)
        user = getattr(server_info, "user", None)
        identity = getattr(user, "identity", None)
        if identity:
            return str(identity)
        state_user_id = state.get("user_id") if isinstance(state, dict) else None
        return str(state_user_id or "default")

    @staticmethod
    async def _materialize(user_id: str) -> None:
        """确保当前用户的有效技能目录已生成。"""

        from deepclaw.web_backend.skills.service import skill_manager

        await skill_manager.materialize_skills(user_id)

    @staticmethod
    def _materialize_sync(user_id: str) -> None:
        """在同步回调中完成技能物化。"""

        coro = UserSkillsMiddleware._materialize(user_id)
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            asyncio.run(coro)
            return
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(asyncio.run, coro).result()

    def _format_locations(self, sources: list[str]) -> str:
        """格式化技能来源位置。"""

        locations = []
        for index, source_path in enumerate(sources):
            suffix = " (higher priority)" if index == len(sources) - 1 else ""
            locations.append(f"**User Skills**: `{source_path}`{suffix}")
        return "\n".join(locations)

    def before_agent(self, state, runtime, config=None):  # noqa: ANN001, ARG002
        """同步加载当前用户的技能元数据。"""

        if state.get("skills_metadata") is not None:
            return None
        user_id = self._resolve_user_id(state, runtime)
        self._materialize_sync(user_id)
        return self._load_skills_sync(user_id)

    async def abefore_agent(self, state, runtime, config=None):  # noqa: ANN001, ARG002
        """异步加载当前用户的技能元数据。"""

        if state.get("skills_metadata") is not None:
            return None
        user_id = self._resolve_user_id(state, runtime)
        await self._materialize(user_id)
        return await self._load_skills_async(user_id)

    def _load_skills_sync(self, user_id: str) -> SkillsStateUpdate:
        all_skills: dict[str, Any] = {}
        errors: list[str] = []
        for source_path in self._sources_for(user_id):
            source_skills, source_error = _list_skills_with_errors(self._backend, source_path)
            if source_error is not None:
                errors.append(source_error)
            for skill in source_skills:
                all_skills[skill["name"]] = skill
        update: SkillsStateUpdate = {"skills_metadata": list(all_skills.values())}
        if errors:
            update["skills_load_errors"] = errors
        return update

    async def _load_skills_async(self, user_id: str) -> SkillsStateUpdate:
        all_skills: dict[str, Any] = {}
        errors: list[str] = []
        for source_path in self._sources_for(user_id):
            source_skills, source_error = await _alist_skills_with_errors(
                self._backend, source_path
            )
            if source_error is not None:
                errors.append(source_error)
            for skill in source_skills:
                all_skills[skill["name"]] = skill
        update: SkillsStateUpdate = {"skills_metadata": list(all_skills.values())}
        if errors:
            update["skills_load_errors"] = errors
        return update

    def modify_request(self, request):  # noqa: ANN001
        """把当前用户的技能列表注入系统提示词。"""

        if self.system_prompt_template is None:
            return request

        skills_metadata = request.state.get("skills_metadata") or []
        skills_load_errors = request.state.get("skills_load_errors", [])
        user_id = str(request.state.get("user_id") or "default")
        sources = self._sources_for(user_id)
        skills_list = self._format_skills_list(skills_metadata)
        if not skills_metadata:
            skills_list = f"(No skills available yet. You can create skills in {' or '.join(sources)})"
        skills_section = self.system_prompt_template.format(
            skills_locations=self._format_locations(sources),
            skills_load_warnings=self._format_skills_load_warnings(skills_load_errors),
            skills_list=skills_list,
        )
        return request.override(
            system_message=append_to_system_message(request.system_message, skills_section)
        )
