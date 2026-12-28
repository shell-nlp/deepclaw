from __future__ import annotations

import asyncio
import inspect
from typing import Any, Iterable

from fastapi import FastAPI

from deepclaw.agent_registry import Agent
from deepclaw.settings import settings
from deepclaw.web_backend.agent.run_manager import AgentRunManager
from deepclaw.web_backend.agent.run_store import RunStore


class AgentRuntimeCache:
    """按应用、智能体和运行模式缓存图与 Run 管理器。"""

    def __init__(self) -> None:
        """初始化运行时注册表。

        Args:
            无。
        """
        self._graphs: dict[tuple[int, str, str, str, int, int], Any] = {}
        self._managers: dict[tuple[int, str, str, str, int, int], AgentRunManager] = {}
        self._locks: dict[tuple[int, str, str, str], asyncio.Lock] = {}

    def _lock_for(self, app_id: int, agent_id: str, runtime_mode: str, backend_type: str) -> asyncio.Lock:
        """获取指定应用、智能体和运行模式的运行时锁。

        Args:
            app_id: FastAPI 应用 ID。
            agent_id: 智能体 ID。
            runtime_mode: 当前 Thread 的运行模式。
            backend_type: 当前智能体使用的执行后端。

        Returns:
            对应运行时锁。
        """
        key = (app_id, agent_id, runtime_mode, backend_type)
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock

    async def get_graph(
        self,
        app: FastAPI,
        agent: type[Agent],
        checkpointer: Any | None,
        store: Any | None,
        runtime_mode: str = "standard",
        backend_type: str | None = None,
    ) -> Any:
        """获取并缓存指定智能体和运行模式的图。

        Args:
            app: 当前 FastAPI 应用。
            agent: 智能体类。
            checkpointer: LangGraph 检查点存储。
            store: LangGraph 长期存储。
            runtime_mode: 当前 Thread 的运行模式。
            backend_type: 当前智能体使用的执行后端。

        Returns:
            已装配的 LangGraph 图。
        """
        app_id = id(app)
        resolved_backend_type = backend_type or settings.BACKEND_TYPE
        cache_key = (
            app_id,
            agent.agent_id,
            runtime_mode,
            resolved_backend_type,
            id(checkpointer),
            id(store),
        )
        cached = self._graphs.get(cache_key)
        if cached is not None:
            return cached

        async with self._lock_for(app_id, agent.agent_id, runtime_mode, resolved_backend_type):
            cached = self._graphs.get(cache_key)
            if cached is None:
                build_kwargs = {
                    "checkpointer": checkpointer,
                    "store": store,
                    "runtime_mode": runtime_mode,
                }
                if "backend_type" in inspect.signature(agent.build_agent).parameters:
                    build_kwargs["backend_type"] = resolved_backend_type
                cached = agent.build_agent(**build_kwargs)
                self._graphs[cache_key] = cached
        return cached

    async def get_manager(
        self,
        app: FastAPI,
        agent: type[Agent],
        graph: Any,
        run_store: RunStore,
        runtime_mode: str = "standard",
        backend_type: str | None = None,
    ) -> AgentRunManager:
        """获取并缓存指定智能体和运行模式的 Run 管理器。

        Args:
            app: 当前 FastAPI 应用。
            agent: 智能体类。
            graph: 已装配的 LangGraph 图。
            run_store: AG-UI Run 存储。
            runtime_mode: 当前 Thread 的运行模式。
            backend_type: 当前智能体使用的执行后端。

        Returns:
            指定智能体和运行模式的 Run 管理器。
        """
        app_id = id(app)
        resolved_backend_type = backend_type or settings.BACKEND_TYPE
        cache_key = (
            app_id,
            agent.agent_id,
            runtime_mode,
            resolved_backend_type,
            id(graph),
            id(run_store),
        )
        cached = self._managers.get(cache_key)
        if cached is not None:
            return cached

        async with self._lock_for(app_id, agent.agent_id, runtime_mode, resolved_backend_type):
            cached = self._managers.get(cache_key)
            if cached is None:
                manager_kwargs = {
                    "store": run_store,
                    "agent_id": agent.agent_id,
                    "runtime_mode": runtime_mode,
                    "langgraph_store": getattr(app.state, "store", None),
                }
                if "backend_type" in inspect.signature(AgentRunManager).parameters:
                    manager_kwargs["backend_type"] = resolved_backend_type
                cached = AgentRunManager(graph, **manager_kwargs)
                self._managers[cache_key] = cached
        return cached

    async def preload(
        self,
        *,
        app: FastAPI,
        agents: Iterable[type[Agent]],
        checkpointer: Any | None,
        store: Any | None,
        run_store: RunStore,
        backend_type: str | None = None,
    ) -> None:
        """预热全部智能体支持的全部运行模式。

        Args:
            app: 当前 FastAPI 应用。
            agents: 待预热的智能体类。
            checkpointer: LangGraph 检查点存储。
            store: LangGraph 长期存储。
            run_store: AG-UI Run 存储。
            backend_type: 当前智能体使用的执行后端。
        """
        for agent in agents:
            for runtime_mode in sorted(agent.runtime_modes):
                graph = await self.get_graph(
                    app,
                    agent,
                    checkpointer,
                    store,
                    runtime_mode=runtime_mode,
                    backend_type=backend_type,
                )
                await self.get_manager(
                    app,
                    agent,
                    graph,
                    run_store,
                    runtime_mode=runtime_mode,
                    backend_type=backend_type,
                )

    async def close(self) -> None:
        """取消全部 Run 管理器后台任务并清理缓存。

        Args:
            无。
        """
        managers = list(self._managers.values())
        if managers:
            await asyncio.gather(
                *(manager.shutdown() for manager in managers),
                return_exceptions=True,
            )
        self._managers.clear()
        self._graphs.clear()
        self._locks.clear()