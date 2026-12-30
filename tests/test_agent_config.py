"""全局智能体配置的存储与运行模式解析测试。"""

import asyncio
from types import SimpleNamespace

import pytest

from deepclaw.agents.general.agent import GeneralAgent
from deepclaw.agent_registry import Agent
from deepclaw.settings import settings
from deepclaw.web_backend.agent.run_store import InMemoryRunStore, ThreadState
from deepclaw.web_backend.agent_config_store import (
    AgentGlobalConfigChangedError,
    AgentGlobalConfigStore,
)
from deepclaw.web_backend.agui.router import _resolve_payload_runtime_mode
from deepclaw.web_backend.common.agui_runs import get_runtime_api_config


def test_agent_config_store_uses_environment_defaults_and_optimistic_lock(
    tmp_path,
    monkeypatch,
) -> None:
    """验证首次读取使用部署默认值，保存时按版本防止覆盖。

    Args:
        tmp_path: pytest 临时目录。
        monkeypatch: pytest 环境替换工具。
    """
    monkeypatch.setattr(settings, "BACKEND_TYPE", "store")
    monkeypatch.setattr(settings, "AGENT_RUNTIME_MODE", "deep")
    store = AgentGlobalConfigStore(
        f"sqlite:///{(tmp_path / 'agent-config.db').as_posix()}"
    )

    async def scenario():
        """执行配置存储读写。

        Args:
            无。
        """
        try:
            initial = await store.load()
            assert initial == {
                "backend_type": "store",
                "runtime_mode": "deep",
                "revision": 1,
            }
            saved = await store.save(
                backend_type="opensandbox",
                runtime_mode="standard",
                expected_revision=1,
            )
            assert saved == {
                "backend_type": "opensandbox",
                "runtime_mode": "standard",
                "revision": 2,
            }
            with pytest.raises(AgentGlobalConfigChangedError):
                await store.save(
                    backend_type="local_shell",
                    runtime_mode="deep",
                    expected_revision=1,
                )
        finally:
            await store.engine.dispose()

    asyncio.run(scenario())


def test_configured_runtime_mode_applies_only_to_new_threads() -> None:
    """验证全局模式决定新会话，已有会话仍保持原模式。

    Args:
        无。
    """
    async def scenario():
        """执行新会话和已有会话分支。

        Args:
            无。
        """
        store = InMemoryRunStore()
        new_mode = await _resolve_payload_runtime_mode(
            store,
            SimpleNamespace(thread_id="new-thread", runtime_mode=None),
            GeneralAgent,
            "user-1",
            "deep",
        )
        assert new_mode == "deep"

        assert await store.create_thread(
            ThreadState(
                thread_id="existing-thread",
                owner_user_id="user-1",
                agent_id="agent",
                runtime_mode="standard",
            )
        )
        existing_mode = await _resolve_payload_runtime_mode(
            store,
            SimpleNamespace(thread_id="existing-thread", runtime_mode=None),
            GeneralAgent,
            "user-1",
            "deep",
        )
        assert existing_mode == "standard"

    asyncio.run(scenario())


def test_standard_only_agent_falls_back_to_standard_for_global_deep_mode() -> None:
    """验证全局深度模式不会让仅支持轻量的智能体失败。

    Args:
        无。
    """
    class StandardOnlyAgent(Agent):
        """仅支持 standard 运行模式的测试智能体。"""

        agent_id = "standard-only"
        name = "轻量智能体"
        description = "仅支持 standard 运行模式"
        runtime_modes = frozenset({"standard"})

        @classmethod
        def build_agent(
            cls,
            *,
            checkpointer=None,
            store=None,
            runtime_mode=None,
            backend_type=None,
        ):
            """返回测试占位对象。

            Args:
                checkpointer: 检查点存储。
                store: 长期存储。
                runtime_mode: 运行模式。
                backend_type: 执行后端。
            """
            return object()

    async def scenario():
        """解析仅支持 standard 的新会话默认模式。

        Args:
            无。
        """
        mode = await _resolve_payload_runtime_mode(
            InMemoryRunStore(),
            SimpleNamespace(thread_id="standard-thread", runtime_mode=None),
            StandardOnlyAgent,
            "user-1",
            "deep",
        )
        assert mode == "standard"

    asyncio.run(scenario())


def test_runtime_config_exposes_agent_defaults() -> None:
    """验证聊天启动配置包含全局智能体默认值。

    Args:
        无。
    """
    config = get_runtime_api_config(
        {
            "backend_type": "store",
            "runtime_mode": "deep",
            "revision": 3,
        }
    )

    assert config["agent_config"] == {
        "backend_type": "store",
        "runtime_mode": "deep",
        "revision": 3,
    }