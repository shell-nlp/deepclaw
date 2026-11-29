"""${message}"""

from alembic import op

revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}
branch_labels = ${repr(branch_labels)}
depends_on = ${repr(depends_on)}


def upgrade() -> None:
    """升级业务数据库。"""
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    """降级业务数据库。"""
    ${downgrades if downgrades else "pass"}
