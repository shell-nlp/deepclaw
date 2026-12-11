"""SSO 登录编排：令牌交换、声明映射与本地账号绑定。"""

from authlib.integrations.base_client.errors import OAuthError

from deepclaw.settings import settings
from deepclaw.web_backend.auth.service import get_auth_service
from deepclaw.web_backend.auth.sso import oidc
from deepclaw.web_backend.auth.sso.models import SsoProviderRecord
from deepclaw.web_backend.auth.sso.store import SsoProviderStore, get_sso_provider_store


def _claim_text(claims: dict, name: str) -> str | None:
    """读取声明并规范为去空格文本。

    Args:
        claims: IdP 返回的声明。
        name: 声明名称。
    """
    if not name:
        return None
    value = claims.get(name)
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _claim_values(claims: dict, name: str) -> list[str]:
    """把角色声明统一成字符串列表。

    Args:
        claims: IdP 返回的声明。
        name: 声明名称。
    """
    value = claims.get(name) if name else None
    if value is None:
        return []
    items = value if isinstance(value, (list, tuple, set)) else [value]
    return [str(item).strip() for item in items if str(item).strip()]


class SsoService:
    """读取提供方配置并完成登录。

    Args:
        store: 提供方配置存储。
    """

    def __init__(self, store: SsoProviderStore | None = None) -> None:
        self.store = store or get_sso_provider_store()

    async def enabled_providers(self) -> list[SsoProviderRecord]:
        """返回登录页可用的提供方。

        Args:
            无。
        """
        if not settings.SSO_ENABLED:
            return []
        return await self.store.list_providers(enabled_only=True)

    async def get_provider(self, code: str) -> SsoProviderRecord | None:
        """按编码读取启用的提供方。

        Args:
            code: 提供方编码。
        """
        if not settings.SSO_ENABLED:
            return None
        provider = await self.store.get_provider(code)
        if provider is None or not provider.enabled:
            return None
        return provider

    async def complete_login(self, provider: SsoProviderRecord, request) -> str:
        """用回调请求换取本地访问令牌。

        Args:
            provider: 提供方配置。
            request: 当前 Starlette 请求（携带会话中的 state 与 PKCE）。

        Returns:
            str: 本地 opaque 访问令牌。

        Raises:
            OAuthError: IdP 交互或断言校验失败。
        """
        client = oidc.build_client(provider)
        token = await client.authorize_access_token(request)
        claims = token.get("userinfo")
        if not claims:
            # 部分 IdP 不回 id_token，退化为 userinfo 端点。
            claims = await client.userinfo(token=token)
        claims = dict(claims or {})

        external_id = _claim_text(claims, provider.subject_claim) or _claim_text(claims, "sub")
        if not external_id:
            raise OAuthError(description="IdP 未返回用户唯一标识。")

        email = _claim_text(claims, provider.email_claim)
        if claims.get("email_verified") is False:
            email = None
        display_name = _claim_text(claims, provider.name_claim)
        username_hint = _claim_text(claims, provider.username_claim)
        role = self._resolve_role(provider, claims)

        issued = await get_auth_service().login_with_identity(
            provider=provider.code,
            external_id=external_id,
            email=email,
            display_name=display_name,
            username_hint=username_hint,
            role=role,
            auto_create=settings.SSO_AUTO_CREATE,
        )
        return issued.token

    def _resolve_role(self, provider: SsoProviderRecord, claims: dict) -> str:
        """按角色声明映射本地角色。

        Args:
            provider: 提供方配置。
            claims: IdP 返回的声明。
        """
        fallback = provider.default_role or settings.SSO_DEFAULT_ROLE
        if not provider.role_claim:
            return fallback
        mapping = provider.role_map or {}
        for value in _claim_values(claims, provider.role_claim):
            mapped = mapping.get(value)
            if mapped:
                return mapped
        return fallback


_service: SsoService | None = None


def get_sso_service() -> SsoService:
    """返回进程内共享的 SSO 服务。

    Args:
        无。
    """
    global _service
    if _service is None:
        _service = SsoService()
    return _service
