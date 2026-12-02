"""全局 MCP 配置存储的持久化与并发控制测试。"""

import asyncio

import pytest

from deepclaw.web_backend import mcp_store as store_module
from deepclaw.web_backend.mcp_store import McpGlobalConfigChangedError, McpGlobalConfigStore


def test_global_mcp_store_seeds_saves_and_rejects_stale_revision(tmp_path, monkeypatch):
    """验证首次播种、全局读取和并发版本保护。

    Args:
        tmp_path: 测试使用的临时数据库目录。
        monkeypatch: pytest 提供的设置替换工具。
    """

    async def run():
        """执行异步存储断言。"""
        monkeypatch.setattr(store_module.settings, "MCP_CONFIG", {
            "mcpServers": {"demo": {"type": "streamable-http", "url": "http://127.0.0.1:8000/mcp"}},
        })
        store = McpGlobalConfigStore(f"sqlite:///{(tmp_path / 'mcp.db').as_posix()}")
        try:
            state = await store.load()
            assert state["enabled"] is True
            assert state["revision"] == 1
            assert "demo" in state["configuration"]["mcpServers"]

            saved = await store.save(
                enabled=False,
                configuration={"mcpServers": {}},
                expected_revision=1,
            )
            assert saved == {"enabled": False, "configuration": {"mcpServers": {}}, "revision": 2}
            enabled, runtime = await store.load_runtime()
            assert enabled is False
            assert runtime == {"mcpServers": {}}

            with pytest.raises(McpGlobalConfigChangedError):
                await store.save(
                    enabled=True,
                    configuration={"mcpServers": {}},
                    expected_revision=1,
                )
        finally:
            await store.engine.dispose()

    asyncio.run(run())
