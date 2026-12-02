"""全局 MCP 配置接口的权限作用域与版本校验测试。"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deepclaw.web_backend.auth.dependencies import CurrentActor, require_authenticated_actor
from deepclaw.web_backend.auth.rbac import dependencies
from deepclaw.web_backend import mcp_router as router_module
from deepclaw.web_backend.mcp_store import McpGlobalConfigChangedError


class FakeMcpStore:
    """提供可控状态的全局 MCP 存储。"""

    def __init__(self):
        """创建初始测试状态。"""
        self.state = {
            "enabled": True,
            "configuration": {"mcpServers": {"demo": {"type": "streamable-http", "url": "http://127.0.0.1:8000/mcp"}}},
            "revision": 3,
        }

    async def load(self):
        """返回当前全局状态。"""
        return dict(self.state)

    async def save(self, *, enabled, configuration, expected_revision):
        """按版本保存状态。

        Args:
            enabled: 全局总开关。
            configuration: 服务配置。
            expected_revision: 客户端读取版本。
        """
        if expected_revision != self.state["revision"]:
            raise McpGlobalConfigChangedError
        self.state = {"enabled": enabled, "configuration": configuration, "revision": expected_revision + 1}
        return dict(self.state)


def test_global_mcp_api_is_manage_only_and_keeps_revision(monkeypatch):
    """验证管理员可读写全局配置，浏览器不再提交运行配置。

    Args:
        monkeypatch: pytest 提供的依赖替换工具。
    """
    fake = FakeMcpStore()
    allowed = False

    def actor():
        """返回已登录的管理员测试身份。"""
        return CurrentActor(is_guest=False, user_id="admin-1", email="admin@example.com", role="admin")

    def check_permission(_actor, *, path, action, owner):
        """按测试步骤控制 MCP 管理权限。

        Args:
            _actor: 当前账号。
            path: 资源路径。
            action: 操作名称。
            owner: 资源归属。
        """
        return allowed and path == "/agent/tools/mcp" and action == "manage"

    monkeypatch.setattr(router_module, "get_mcp_config_store", lambda: fake)
    monkeypatch.setattr(dependencies, "is_allowed", check_permission)
    app = FastAPI()
    app.include_router(router_module.router)
    app.dependency_overrides[require_authenticated_actor] = actor

    with TestClient(app) as client:
        assert client.get("/api/mcp/config").status_code == 403
        allowed = True
        current = client.get("/api/mcp/config")
        assert current.status_code == 200
        assert current.json()["revision"] == 3

        updated = client.put("/api/mcp/config", json={
            "enabled": False,
            "configuration": {"mcpServers": {}},
            "expected_revision": 3,
        })
        assert updated.status_code == 200
        assert updated.json() == {"enabled": False, "configuration": {"mcpServers": {}}, "revision": 4}

        stale = client.put("/api/mcp/config", json={
            "enabled": True,
            "configuration": {"mcpServers": {}},
            "expected_revision": 3,
        })
        assert stale.status_code == 409
