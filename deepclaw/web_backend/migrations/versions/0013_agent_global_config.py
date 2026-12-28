"""新增全局智能体运行配置表。"""

from alembic import op
import sqlalchemy as sa

from deepclaw.settings import settings


revision = "0013_agent_global_config"
down_revision = "0012_agui_thread_runtime_mode"
branch_labels = None
depends_on = None

TABLE_NAME = "agent_global_config"


def upgrade() -> None:
    """幂等创建智能体配置表并播种部署默认值。

    Args:
        无。
    """
    inspector = sa.inspect(op.get_bind())
    if TABLE_NAME not in inspector.get_table_names():
        op.create_table(
            TABLE_NAME,
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
            sa.Column(
                "backend_type",
                sa.String(length=32),
                nullable=False,
                server_default=settings.BACKEND_TYPE,
            ),
            sa.Column(
                "runtime_mode",
                sa.String(length=32),
                nullable=False,
                server_default=settings.AGENT_RUNTIME_MODE,
            ),
        )
    op.get_bind().execute(
        sa.text(
            "INSERT INTO agent_global_config "
            "(id, revision, backend_type, runtime_mode) "
            "SELECT 1, 1, :backend_type, :runtime_mode "
            "WHERE NOT EXISTS "
            "(SELECT 1 FROM agent_global_config WHERE id = 1)"
        ),
        {
            "backend_type": settings.BACKEND_TYPE,
            "runtime_mode": settings.AGENT_RUNTIME_MODE,
        },
    )


def downgrade() -> None:
    """删除智能体配置表。

    Args:
        无。
    """
    inspector = sa.inspect(op.get_bind())
    if TABLE_NAME in inspector.get_table_names():
        op.drop_table(TABLE_NAME)