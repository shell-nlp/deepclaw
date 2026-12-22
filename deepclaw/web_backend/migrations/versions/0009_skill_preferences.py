"""增加技能启停偏好表。"""

from deepclaw.web_backend.skills.models import SkillPreference

revision = "0009_skill_preferences"
down_revision = "0008_sso_providers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """幂等创建技能启停偏好表。"""
    from alembic import op

    SkillPreference.__table__.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    """回滚技能启停偏好表。"""
    from alembic import op

    SkillPreference.__table__.drop(op.get_bind(), checkfirst=True)
