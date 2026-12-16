"""安全边界配置测试。"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deepclaw.web_backend.app import configure_cors, parse_cors_origins


def test_parse_cors_origins_requires_explicit_sources(monkeypatch):
    """验证 CORS 来源解析会去重并去除末尾斜杠。"""
    from deepclaw.web_backend import app as app_module

    monkeypatch.setattr(app_module.settings, "CORS_ALLOW_ORIGINS", "https://a.example, https://b.example/")
    assert parse_cors_origins(app_module.settings.CORS_ALLOW_ORIGINS) == [
        "https://a.example",
        "https://b.example",
    ]


def test_configure_cors_allows_wildcard_without_credentials(monkeypatch):
    """验证通配来源允许跨域但不启用浏览器凭据。"""
    from deepclaw.web_backend import app as app_module

    monkeypatch.setattr(app_module.settings, "CORS_ALLOW_ORIGINS", "*")
    app = FastAPI()
    app.get("/health")(lambda: {"status": "ok"})
    configure_cors(app)
    with TestClient(app) as client:
        response = client.get("/health", headers={"Origin": "https://any.example"})
        preflight = client.options(
            "/health",
            headers={
                "Origin": "https://any.example",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization",
            },
        )
    assert response.headers.get("access-control-allow-origin") == "*"
    assert response.headers.get("access-control-allow-credentials") is None
    assert preflight.headers.get("access-control-allow-origin") == "*"
    assert preflight.headers.get("access-control-allow-credentials") is None
    assert "authorization" in preflight.headers.get("access-control-allow-headers", "").lower()


def test_gateway_adds_security_headers_and_hides_versions():
    """验证网关安全响应头、麦克风策略和版本隐藏配置。"""
    config = Path("deploy/openresty/deepclaw.conf").read_text(encoding="utf-8")
    assert "server_tokens off;" in config
    assert "proxy_hide_header X-Powered-By;" in config
    assert "Permissions-Policy" in config
    assert "microphone=(self)" in config
    assert "clipboard-write=(self)" in config
    assert "Content-Security-Policy-Report-Only" in config
    assert "connect-src 'self' ws: wss:" in config
    assert "location = /healthz" in config
    assert "location = /health" in config
    compose = Path("deploy/docker-compose.middleware.yml").read_text(encoding="utf-8")
    assert "http://127.0.0.1/healthz" in compose


def test_remembered_login_does_not_store_plaintext_password():
    """验证前端记住账号逻辑不再持久化密码。"""
    auth_source = Path("frontend/components/chat/utils/auth.ts").read_text(encoding="utf-8")
    login_source = Path("frontend/app/login/page.tsx").read_text(encoding="utf-8")
    assert "password: login.password" not in auth_source
    assert "password: normalizedPassword" not in login_source
    assert "记住账号（密码由浏览器安全保存）" in login_source


def test_agent_metadata_endpoints_follow_guest_policy(monkeypatch):
    """验证智能体元数据接口遵守游客访问开关。"""
    from deepclaw.settings import settings
    from deepclaw.web_backend.agui.router import router as agui_router
    from deepclaw.web_backend.common.agui_runs import runtime_router

    monkeypatch.setattr(settings, "ALLOW_GUEST_ACCESS", False)
    app = FastAPI()
    app.include_router(agui_router)
    app.include_router(runtime_router)
    with TestClient(app) as client:
        for path in ("/api/agui/agents", "/api/agui/models", "/api/runtime-config"):
            assert client.get(path).status_code == 401
