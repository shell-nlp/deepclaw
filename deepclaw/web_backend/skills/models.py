"""技能启停偏好表。"""

from datetime import datetime

from sqlalchemy import DateTime, UniqueConstraint
from sqlmodel import Field, SQLModel

from deepclaw.web_backend.auth.models import utc_now


class SkillPreference(SQLModel, table=True):
    """个人或全局的技能启停状态。

    Args:
        user_key: 技能归属键，个人技能为规范化用户键，共用技能为空字符串。
        scope: 技能作用域，user 或 shared。
        skill_name: 技能目录名称。
        enabled: 是否启用。
        updated_at: 最近一次切换时间。
    """

    __tablename__ = "skill_preferences"
    __table_args__ = (
        UniqueConstraint(
            "user_key",
            "scope",
            "skill_name",
            name="uq_skill_preference",
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    user_key: str = Field(max_length=128, index=True)
    scope: str = Field(default="user", max_length=16)
    skill_name: str = Field(max_length=255)
    enabled: bool = Field(default=True)
    updated_at: datetime = Field(default_factory=utc_now, sa_type=DateTime)
