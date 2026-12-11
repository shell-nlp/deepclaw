"""SSO 管理接口的请求与响应模型。"""

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator
CODE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")


def normalize_scopes(value: list[str] | str) -> str:
    """把授权范围统一为空格分隔字符串。

    Args:
        value: 列表或空格分隔字符串。
    """
    items = value if isinstance(value, list) else value.replace(",", " ").split()
    cleaned = [item.strip() for item in items if item and str(item).strip()]
    return " ".join(cleaned) or "openid profile email"


class SsoProviderInput(BaseModel):
    """新增或修改一个 OIDC 提供方。

    Args:
        client_secret: 修改时留空表示保留原密钥。
    """

    code: str = Field(min_length=1, max_length=32)
    display_name: str = Field(min_length=1, max_length=64)
    enabled: bool = True
    issuer: str = Field(min_length=1, max_length=512)
    client_id: str = Field(min_length=1, max_length=255)
    client_secret: str = Field(default="", max_length=1024)
    scopes: list[str] | str = "openid profile email"
    token_auth_method: Literal["client_secret_basic", "client_secret_post"] = (
        "client_secret_basic"
    )
    subject_claim: str = Field(default="sub", max_length=64)
    email_claim: str = Field(default="email", max_length=64)
    name_claim: str = Field(default="name", max_length=64)
    username_claim: str = Field(default="preferred_username", max_length=64)
    role_claim: str = Field(default="", max_length=64)
    role_map: dict[str, str] = Field(default_factory=dict)
    default_role: str = Field(default="", max_length=64)

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str) -> str:
        """校验编码只含小写字母、数字、下划线与短横线。

        Args:
            value: 原始编码。
        """
        normalized = value.strip().lower()
        if not CODE_PATTERN.fullmatch(normalized):
            raise ValueError("编码只能包含小写字母、数字、下划线和短横线，且不超过 32 位。")
        return normalized

    @field_validator("issuer")
    @classmethod
    def validate_issuer(cls, value: str) -> str:
        """校验 Issuer 是 HTTP(S) 地址。

        Args:
            value: 原始 Issuer。
        """
        normalized = value.strip().rstrip("/")
        if not normalized.startswith(("http://", "https://")):
            raise ValueError("Issuer 必须以 http:// 或 https:// 开头。")
        return normalized

    @field_validator("display_name", "client_id", "client_secret")
    @classmethod
    def strip_value(cls, value: str) -> str:
        """去除首尾空白。

        Args:
            value: 原始值。
        """
        return value.strip()


class SsoProviderResponse(BaseModel):
    """返回给管理界面的提供方配置，密钥仅返回掩码。

    Args:
        client_secret_set: 是否已配置密钥。
    """

    code: str
    display_name: str
    enabled: bool
    issuer: str
    client_id: str
    client_secret_set: bool
    client_secret_masked: str
    scopes: str
    token_auth_method: str
    subject_claim: str
    email_claim: str
    name_claim: str
    username_claim: str
    role_claim: str
    role_map: dict[str, str]
    default_role: str


class SsoProviderListResponse(BaseModel):
    """管理界面的提供方列表。

    Args:
        enabled: SSO 总开关是否打开。
    """

    enabled: bool
    items: list[SsoProviderResponse]


class SsoPublicProvider(BaseModel):
    """登录页可见的提供方。

    Args:
        code: 提供方编码。
        display_name: 按钮文案。
    """

    code: str
    display_name: str


class SsoPublicProvidersResponse(BaseModel):
    """登录页使用的公开提供方列表。

    Args:
        enabled: SSO 总开关是否打开。
    """

    enabled: bool
    providers: list[SsoPublicProvider]


class SsoDeleteRequest(BaseModel):
    """删除提供方请求。

    Args:
        code: 提供方编码。
    """

    code: str


class SsoTestRequest(BaseModel):
    """测试连接请求。

    Args:
        code: 已保存的提供方编码。
    """

    code: str


class SsoTestResponse(BaseModel):
    """测试连接结果。

    Args:
        authorization_endpoint: 授权端点。
        token_endpoint: 令牌端点。
        jwks_uri: 公钥地址。
    """

    ok: bool
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    jwks_uri: str
    userinfo_endpoint: str | None = None


class SsoCallbackUrlResponse(BaseModel):
    """自动生成的回调地址。

    Args:
        callback_url: 需要登记到 IdP 的重定向地址。
    """

    code: str
    callback_url: str
