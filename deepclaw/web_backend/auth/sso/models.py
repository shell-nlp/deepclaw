"""SSO 身份提供方配置表。"""

from datetime import datetime

from sqlalchemy import JSON, Column, DateTime
from sqlmodel import Field, SQLModel

from deepclaw.web_backend.auth.models import utc_now


class SsoProviderRecord(SQLModel, table=True):
    """数据库中的 OIDC 提供方配置，由系统管理界面维护。

    Args:
        code: 提供方编码，用于登录回调路径。
        display_name: 登录页按钮名称。
        enabled: 是否在登录页展示。
        issuer: OIDC Issuer，用于自动发现端点。
        client_id: 客户端 ID。
        client_secret: 客户端密钥，仅保存在服务端，接口只返回掩码。
        scopes: 空格分隔的授权范围。
        subject_claim: 用户唯一标识所在的 claim 名称。
        email_claim: 邮箱 claim 名称。
        name_claim: 显示名 claim 名称。
        username_claim: 用户名 claim 名称。
        role_claim: 角色 claim 名称，留空表示不映射角色。
        role_map: IdP 角色值到本地角色的映射。
        default_role: 该提供方的默认角色，留空时使用全局默认。
    """

    __tablename__ = "sso_providers"

    code: str = Field(primary_key=True, max_length=32)
    display_name: str = Field(max_length=64)
    enabled: bool = Field(default=True)
    issuer: str = Field(max_length=512)
    client_id: str = Field(max_length=255)
    client_secret: str = Field(max_length=1024)
    scopes: str = Field(default="openid profile email", max_length=255)
    # 令牌端点的客户端认证方式：client_secret_basic 或 client_secret_post。
    token_auth_method: str = Field(default="client_secret_basic", max_length=32)
    subject_claim: str = Field(default="sub", max_length=64)
    email_claim: str = Field(default="email", max_length=64)
    name_claim: str = Field(default="name", max_length=64)
    username_claim: str = Field(default="preferred_username", max_length=64)
    role_claim: str = Field(default="", max_length=64)
    role_map: dict[str, str] = Field(default_factory=dict, sa_column=Column(JSON))
    default_role: str = Field(default="", max_length=64)
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)
    updated_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)
