from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import DateTime, Index
from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class AuthUser(SQLModel, table=True):
    """用户账号。

    Args:
        username: 登录用户名，唯一且必填。
        display_name: 可选显示名；为空时界面回退显示用户名。
        email: 可选邮箱，仅作附加资料展示，可为空且不要求唯一。
    """

    id: int | None = Field(default=None, primary_key=True)
    user_id: str = Field(index=True, unique=True)
    username: str | None = Field(default=None, index=True, unique=True)
    display_name: str | None = Field(default=None, max_length=64)
    email: str | None = Field(default=None, index=True)
    password_hash: str
    role: str = Field(default="user")
    is_active: bool = True
    # 连续登录失败次数与临时锁定截止时间，用于暴力破解防护
    failed_login_attempts: int = Field(default=0)
    locked_until: datetime | None = Field(default=None, sa_type=DateTime)
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)
    updated_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)


class AuthIdentity(SQLModel, table=True):
    """外部身份与本地账号的绑定关系。

    Args:
        provider: 身份提供方编码。
        external_id: IdP 侧稳定用户标识（sub / unionid / userid）。
        user_id: 本地账号 ID。
        email: 最近一次登录从 IdP 拿到的邮箱，仅作诊断展示。
    """

    __tablename__ = "auth_identities"
    __table_args__ = (Index("ix_auth_identities_user_id", "user_id"),)

    provider: str = Field(primary_key=True, max_length=32)
    external_id: str = Field(primary_key=True, max_length=255)
    user_id: str = Field(max_length=128)
    email: str | None = Field(default=None, max_length=320)
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)
    updated_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)


class AccessTokenRecord(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    user_id: str = Field(index=True)
    token_hash: str = Field(index=True, unique=True)
    expires_at: datetime = Field(sa_type=DateTime)
    last_used_at: datetime | None = Field(default=None, sa_type=DateTime)
    created_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)


@dataclass(slots=True)
class IssuedAccessToken:
    token: str
    user: AuthUser
    record: AccessTokenRecord


@dataclass(slots=True)
class AuthenticatedActor:
    user: AuthUser
    record: AccessTokenRecord
