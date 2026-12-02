"""增加全局 MCP 配置表。"""

from deepclaw.web_backend.mcp_store import McpGlobalConfig

revision = "0003_mcp_global_config"
down_revision = "0002_checkpoint_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """创建全局 MCP 配置表，重复执行时复用已存在的表。"""
    from alembic import op

    McpGlobalConfig.__table__.create(op.get_bind(), checkfirst=True)


def downgrade() -> None:
    """移除全局 MCP 配置表。"""
    from alembic import op

    McpGlobalConfig.__table__.drop(op.get_bind(), checkfirst=True)
