"""SSO 登录与提供方配置接口。"""

from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from loguru import logger

from deepclaw.settings import settings
from deepclaw.web_backend.auth.rbac.dependencies import require_permission
from deepclaw.web_backend.auth.sso import oidc
from deepclaw.web_backend.auth.sso.models import SsoProviderRecord
from deepclaw.web_backend.auth.sso.schemas import (
    SsoCallbackUrlResponse,
    SsoDeleteRequest,
    SsoProviderInput,
    SsoProviderListResponse,
    SsoProviderResponse,
    SsoPublicProvider,
    SsoPublicProvidersResponse,
    SsoTestRequest,
    SsoTestResponse,
)
from deepclaw.web_backend.auth.sso.service import SsoService, get_sso_service
from deepclaw.web_backend.auth.sso.store import get_sso_provider_store

router = APIRouter(prefix="/api/auth/sso", tags=["auth-sso"])


def _mask_secret(secret: str) -> str:
    """生成密钥掩码，只暴露末四位。

    Args:
        secret: 原始密钥。
    """
    if not secret:
        return ""
    return f"****{secret[-4:]}" if len(secret) >= 4 else "****"


def _to_response(record: SsoProviderRecord) -> SsoProviderResponse:
    """把数据库记录转换为管理界面响应。

    Args:
        record: 提供方记录。
    """
    return SsoProviderResponse(
        code=record.code,
        display_name=record.display_name,
        enabled=record.enabled,
        issuer=record.issuer,
        client_id=record.client_id,
        client_secret_set=bool(record.client_secret),
        client_secret_masked=_mask_secret(record.client_secret),
        scopes=record.scopes,
        token_auth_method=record.token_auth_method,
        subject_claim=record.subject_claim,
        email_claim=record.email_claim,
        name_claim=record.name_claim,
        username_claim=record.username_claim,
        role_claim=record.role_claim,
        role_map=record.role_map or {},
        default_role=record.default_role,
    )


def _front_base(request: Request) -> str:
    """返回前端访问根地址。

    Args:
        request: 当前请求。
    """
    configured = settings.SSO_REDIRECT_BASE.strip().rstrip("/")
    return configured or str(request.base_url).rstrip("/")


def _callback_url(request: Request, code: str) -> str:
    """生成登记到 IdP 的回调地址。

    Args:
        request: 当前请求。
        code: 提供方编码。
    """
    return f"{_front_base(request)}/api/auth/sso/{code}/callback"


def _safe_next(value: str | None) -> str:
    """限制登录后跳转只允许站内路径。

    Args:
        value: 前端传入的 next。
    """
    candidate = (value or "").strip()
    if not candidate.startswith("/") or candidate.startswith("//") or "\\" in candidate:
        return "/#/chat"
    return candidate[:512]


def _login_redirect(
    request: Request,
    *,
    next_path: str,
    token: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    """回到登录页；令牌放在 fragment，避免进入服务端日志。

    Args:
        request: 当前请求。
        next_path: 登录完成后的站内路径。
        token: 本地访问令牌。
        error: 失败原因。
    """
    query = {"next": next_path}
    if error:
        query["sso_error"] = error[:300]
    fragment = f"#sso_token={quote(token, safe='')}" if token else ""
    return RedirectResponse(
        f"{_front_base(request)}/login?{urlencode(query)}{fragment}",
        status_code=302,
    )


@router.get(
    "/providers",
    response_model=SsoPublicProvidersResponse,
    summary="获取可用的 SSO 登录方式",
)
async def list_public_providers(
    service: SsoService = Depends(get_sso_service),
) -> SsoPublicProvidersResponse:
    """返回登录页按钮所需的提供方列表。

    Args:
        service: SSO 服务。
    """
    providers = await service.enabled_providers()
    return SsoPublicProvidersResponse(
        enabled=settings.SSO_ENABLED,
        providers=[
            SsoPublicProvider(code=item.code, display_name=item.display_name)
            for item in providers
        ],
    )


@router.get(
    "/config",
    response_model=SsoProviderListResponse,
    dependencies=[Depends(require_permission("/api/auth/sso/config", "read"))],
    summary="读取 SSO 配置",
)
async def get_sso_config() -> SsoProviderListResponse:
    """返回全部提供方配置，密钥只返回掩码。

    Args:
        无。
    """
    store = get_sso_provider_store()
    records = await store.list_providers()
    return SsoProviderListResponse(
        enabled=settings.SSO_ENABLED,
        items=[_to_response(record) for record in records],
    )


@router.get(
    "/config/callback-url",
    response_model=SsoCallbackUrlResponse,
    dependencies=[Depends(require_permission("/api/auth/sso/config", "read"))],
    summary="获取回调地址",
)
async def get_callback_url(
    request: Request,
    code: str = Query(min_length=1, max_length=32),
) -> SsoCallbackUrlResponse:
    """返回需要登记到 IdP 的回调地址。

    Args:
        request: 当前请求。
        code: 提供方编码。
    """
    return SsoCallbackUrlResponse(code=code, callback_url=_callback_url(request, code))


@router.post(
    "/config",
    response_model=SsoProviderResponse,
    dependencies=[Depends(require_permission("/api/auth/sso/config", "write"))],
    summary="保存 SSO 配置",
)
async def save_sso_config(payload: SsoProviderInput) -> SsoProviderResponse:
    """新增或更新提供方；密钥留空表示不修改。

    Args:
        payload: 表单内容。
    """
    try:
        record = await get_sso_provider_store().upsert(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    logger.info("SSO 提供方已保存 provider={} enabled={}", record.code, record.enabled)
    return _to_response(record)


@router.post(
    "/config/delete",
    dependencies=[Depends(require_permission("/api/auth/sso/config", "write"))],
    summary="删除 SSO 配置",
)
async def delete_sso_config(payload: SsoDeleteRequest) -> dict:
    """删除提供方配置。

    Args:
        payload: 待删除的编码。
    """
    deleted = await get_sso_provider_store().delete_provider(payload.code)
    if not deleted:
        raise HTTPException(status_code=404, detail="该登录方式不存在。")
    logger.info("SSO 提供方已删除 provider={}", payload.code)
    return {"deleted": True}


@router.post(
    "/config/test",
    response_model=SsoTestResponse,
    dependencies=[Depends(require_permission("/api/auth/sso/config", "write"))],
    summary="测试 SSO 连接",
)
async def test_sso_config(payload: SsoTestRequest) -> SsoTestResponse:
    """拉取发现文档验证配置可用。

    Args:
        payload: 待测试的编码。
    """
    record = await get_sso_provider_store().get_provider(payload.code)
    if record is None:
        raise HTTPException(status_code=404, detail="该登录方式不存在。")
    try:
        metadata = await oidc.probe(record)
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=f"连接失败：{type(exc).__name__}",
        ) from exc
    return SsoTestResponse(
        ok=True,
        issuer=str(metadata.get("issuer") or record.issuer),
        authorization_endpoint=str(metadata.get("authorization_endpoint") or ""),
        token_endpoint=str(metadata.get("token_endpoint") or ""),
        jwks_uri=str(metadata.get("jwks_uri") or ""),
        userinfo_endpoint=metadata.get("userinfo_endpoint"),
    )


@router.get(
    "/{provider_code}/start",
    summary="发起 SSO 登录",
)
async def start_sso(
    provider_code: str,
    request: Request,
    next: str = Query(default="/#/chat"),
    service: SsoService = Depends(get_sso_service),
) -> RedirectResponse:
    """跳转到 IdP 授权页，state 与 PKCE 由 authlib 写入会话。

    Args:
        provider_code: 提供方编码。
        request: 当前请求。
        next: 登录完成后的站内路径。
        service: SSO 服务。
    """
    provider = await service.get_provider(provider_code)
    if provider is None:
        raise HTTPException(status_code=404, detail="该登录方式不可用。")
    next_path = _safe_next(next)
    request.session["sso_next"] = next_path
    client = oidc.build_client(provider)
    try:
        return await client.authorize_redirect(
            request,
            _callback_url(request, provider.code),
            nonce=oidc.make_nonce(),
        )
    except Exception as exc:
        logger.warning("SSO 授权跳转失败 provider={} error={}", provider.code, type(exc).__name__)
        return _login_redirect(request, next_path=next_path, error="无法连接身份提供方。")


@router.get(
    "/{provider_code}/callback",
    summary="SSO 回调",
)
async def sso_callback(
    provider_code: str,
    request: Request,
    service: SsoService = Depends(get_sso_service),
) -> RedirectResponse:
    """校验回调并签发本地令牌。

    Args:
        provider_code: 提供方编码。
        request: 当前请求。
        service: SSO 服务。
    """
    provider = await service.get_provider(provider_code)
    if provider is None:
        raise HTTPException(status_code=404, detail="该登录方式不可用。")
    next_path = _safe_next(request.session.pop("sso_next", "/#/chat"))
    try:
        token = await service.complete_login(provider, request)
    except Exception as exc:
        reason = getattr(exc, "description", None) or str(exc) or type(exc).__name__
        logger.warning("SSO 登录失败 provider={} error={}", provider.code, reason)
        return _login_redirect(request, next_path=next_path, error=reason)
    return _login_redirect(request, next_path=next_path, token=token)
