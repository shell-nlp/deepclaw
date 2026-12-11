"""基于 authlib 的 OIDC 集成。

端点发现、state、PKCE、id_token 验签与 nonce 校验都由 authlib 完成，
这里只负责把数据库里的提供方配置翻译成 authlib 客户端。
"""

import secrets

from authlib.integrations.base_client.errors import OAuthError
from authlib.integrations.starlette_client import OAuth, StarletteOAuth2App

from deepclaw.web_backend.auth.sso.models import SsoProviderRecord

__all__ = ["OAuthError", "build_client", "probe"]


def build_client(provider: SsoProviderRecord) -> StarletteOAuth2App:
    """按提供方配置创建 authlib 客户端。

    Args:
        provider: 数据库中的提供方配置。

    Returns:
        StarletteOAuth2App: 已注册 OIDC 元数据地址与 PKCE 的客户端。
    """
    oauth = OAuth()
    oauth.register(
        name=provider.code,
        client_id=provider.client_id,
        client_secret=provider.client_secret,
        server_metadata_url=(
            provider.issuer.rstrip("/") + "/.well-known/openid-configuration"
        ),
        client_kwargs={
            "scope": provider.scopes,
            # 启用 PKCE（S256）；authlib 会把 code_verifier 写入会话。
            "code_challenge_method": "S256",
            # 兼容 Keycloak 默认的 basic 与飞书/钉钉要求的 post。
            "token_endpoint_auth_method": provider.token_auth_method,
        },
    )
    client = oauth.create_client(provider.code)
    return client


async def probe(provider: SsoProviderRecord) -> dict:
    """拉取发现文档用于管理界面「测试连接」。

    Args:
        provider: 提供方配置。

    Returns:
        dict: IdP 的 OIDC 元数据。

    Raises:
        OAuthError: 发现地址不可达或返回错误。
    """
    client = build_client(provider)
    return await client.load_server_metadata()


def make_nonce() -> str:
    """生成一次性 nonce，交由 authlib 在回调时校验。

    Args:
        无。
    """
    return secrets.token_urlsafe(24)
