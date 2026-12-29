import secrets
from urllib.parse import urlsplit

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from loguru import logger
from starlette.middleware.sessions import SessionMiddleware

from deepclaw.middleware.chart import storage as chart_storage
from deepclaw.settings import settings
from deepclaw.web_backend.agui.runtime import AgentRuntimeCache
from deepclaw.web_backend.agui.router import router as agui_router
from deepclaw.web_backend.auth.rbac.router import router as rbac_router
from deepclaw.web_backend.auth.router import router as auth_router
from deepclaw.web_backend.auth.sso.router import router as sso_router
from deepclaw.web_backend.agent_config_router import router as agent_config_router
from deepclaw.web_backend.background_tasks.router import router as background_task_router
from deepclaw.web_backend.channels.router import router as channels_router
from deepclaw.web_backend.chat_feedback.router import router as chat_feedback_router
from deepclaw.web_backend.common.agui_runs import runtime_router
from deepclaw.web_backend.common.errors import BusinessRuleError
from deepclaw.web_backend.knowledge_bases.router import (
    router as knowledge_bases_router,
)
from deepclaw.web_backend.mcp_router import router as mcp_router
from deepclaw.web_backend.model_router import router as model_router
from deepclaw.web_backend.schedules import router as schedules_router
from deepclaw.web_backend.files import router as files_router
from deepclaw.web_backend.lifespan import app_lifespan
from deepclaw.web_backend.skills.router import router as skills_router
from deepclaw.web_backend.devices.router import router as devices_router
from deepclaw.web_backend.system_logs.capture import ApiLogMiddleware, business_module_for_path
from deepclaw.web_backend.system_logs.router import router as system_logs_router
from deepclaw.web_backend.system_analytics.router import router as system_analytics_router

# SSO 关闭时用一个进程内随机密钥即可；启用后必须由 SSO_STATE_SECRET 提供。
_EPHEMERAL_SESSION_SECRET = secrets.token_urlsafe(32)


async def handle_internal_error(request: Request, exc: Exception) -> Response:
    """记录未处理异常并返回通用错误文案和链路编号。

    Args:
        request: 当前 FastAPI 请求。
        exc: 未捕获的异常。
    """
    trace_id = getattr(request.state, "trace_id", None)
    headers = {"X-Trace-Id": trace_id} if trace_id else None
    logger.bind(business_module=business_module_for_path(request.url.path)).opt(
        exception=(type(exc), exc, exc.__traceback__),
    ).error(
        "API 未处理异常 trace_id={} method={} path={}",
        trace_id,
        request.method,
        request.url.path,
    )
    return PlainTextResponse("Internal Server Error", status_code=500, headers=headers)


async def handle_business_rule_error(
    request: Request,
    exc: BusinessRuleError,
) -> JSONResponse:
    """记录业务规则异常并转换为统一 HTTP 错误响应。

    Args:
        request: 当前 FastAPI 请求。
        exc: 业务规则异常。

    Returns:
        包含 detail 字段的 JSON 响应。
    """
    logger.bind(business_module=business_module_for_path(request.url.path)).opt(
        exception=(type(exc), exc, exc.__traceback__),
    ).warning(
        "业务规则异常 trace_id={} status={} method={} path={}",
        getattr(request.state, "trace_id", None),
        exc.status_code,
        request.method,
        request.url.path,
    )
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


def register_charts_static(app: FastAPI) -> None:
    """挂载图表对象读取路由。

    图表统一挂在 /api/charts 下：外层反代通常只转发 /api/ 前缀，
    图不会被漏掉，不依赖对方额外配置。

    Args:
        app: 待挂载图表静态路由的 FastAPI 应用。
    """
    chart_routes = [("/api/charts", "api_charts")]
    # CHART_PUBLIC_URL 只取路径前缀；前缀已含 /charts 或就是 /api 时视为默认。
    configured_url = settings.CHART_PUBLIC_URL.strip()
    prefix = (urlsplit(configured_url).path if "://" in configured_url else configured_url).rstrip("/")
    if prefix.endswith("/charts"):
        prefix = prefix.removesuffix("/charts")
    if configured_url and prefix not in {"", "/", "/api"}:
        chart_routes.append((f"{prefix}/api/charts", f"public_charts_{len(chart_routes)}"))

    existing_paths = {getattr(route, "path", None) for route in app.routes}

    def serve_configured_chart(file_name: str) -> Response:
        """从对象存储返回图表 PNG。

        Args:
            file_name: 图表文件名。

        Returns:
            Response: PNG 图片响应。

        Raises:
            HTTPException: 文件名非法或对象不存在时返回 404。
        """
        try:
            chart_data = chart_storage.read_chart_png(file_name)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=404, detail="图表不存在") from exc
        return Response(
            content=chart_data,
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )

    chart_router = APIRouter()
    for route_path, route_name in chart_routes:
        endpoint_path = f"{route_path}/{{file_name}}"
        if endpoint_path in existing_paths:
            continue
        chart_router.add_api_route(
            endpoint_path,
            serve_configured_chart,
            methods=["GET"],
            include_in_schema=False,
            name=route_name,
        )
    app.include_router(chart_router)


def parse_cors_origins(value: str) -> list[str]:
    """解析跨域来源白名单。

    Args:
        value: 逗号分隔的来源列表。

    Returns:
        list[str]: 去除空白和末尾斜杠后的来源列表。
    """
    origins: list[str] = []
    for raw_origin in value.split(","):
        origin = raw_origin.strip().rstrip("/")
        if origin and origin not in origins:
            origins.append(origin)
    return origins


def configure_cors(app: FastAPI) -> None:
    """按配置的允许来源开放跨域访问。

    Args:
        app: 待配置的 FastAPI 应用。
    """
    allowed_origins = parse_cors_origins(settings.CORS_ALLOW_ORIGINS)
    if not allowed_origins:
        return
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Trace-Id"],
        expose_headers=["X-Trace-Id"],
    )


def create_app() -> FastAPI:
    """创建 FastAPI 应用并完成路由装配。

    Returns:
        已完成路由与生命周期装配的应用实例。
    """
    app = FastAPI(lifespan=app_lifespan)
    app.state.agent_runtime_cache = AgentRuntimeCache()
    app.add_exception_handler(BusinessRuleError, handle_business_rule_error)
    app.add_exception_handler(Exception, handle_internal_error)
    configure_cors(app)
    app.add_middleware(ApiLogMiddleware)
    # authlib 把 state、nonce 与 PKCE verifier 存放在签名会话中，天然支持多 worker。
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.SSO_STATE_SECRET or _EPHEMERAL_SESSION_SECRET,
        session_cookie="deepclaw_sso",
        same_site="lax",
        https_only=False,
        max_age=settings.SSO_STATE_TTL_SECONDS,
    )

    @app.get("/health", include_in_schema=False)
    async def health():
        """返回服务存活状态，供网关与负载均衡探活。

        Args:
            无。

        Returns:
            dict[str, str]: 固定 ok 状态。
        """
        return {"status": "ok"}

    app.include_router(auth_router)
    app.include_router(rbac_router)
    app.include_router(agui_router)
    app.include_router(agent_config_router)
    app.include_router(background_task_router)
    app.include_router(channels_router)
    app.include_router(skills_router)
    app.include_router(knowledge_bases_router)
    app.include_router(runtime_router)
    app.include_router(devices_router)
    app.include_router(model_router)
    app.include_router(mcp_router)
    app.include_router(schedules_router)
    app.include_router(files_router)
    app.include_router(system_logs_router)
    app.include_router(system_analytics_router)
    app.include_router(chat_feedback_router)
    app.include_router(sso_router)

    register_charts_static(app)
    return app
