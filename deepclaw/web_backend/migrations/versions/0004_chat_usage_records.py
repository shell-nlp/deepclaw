"""增加问答使用量统计表。"""

from alembic import op
import sqlalchemy as sa

revision = "0004_chat_usage_records"
down_revision = "0003_mcp_global_config"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """幂等创建问答使用量记录表和查询索引。"""
    inspector = sa.inspect(op.get_bind())
    if "chat_usage_records" not in inspector.get_table_names():
        op.create_table(
            "chat_usage_records",
            sa.Column("run_id", sa.String(length=255), nullable=False),
            sa.Column("user_id", sa.String(length=255), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint("run_id"),
        )
    index_names = {index["name"] for index in sa.inspect(op.get_bind()).get_indexes("chat_usage_records")}
    if "ix_chat_usage_records_user_id" not in index_names:
        op.create_index("ix_chat_usage_records_user_id", "chat_usage_records", ["user_id"])
    if "ix_chat_usage_records_created_at" not in index_names:
        op.create_index("ix_chat_usage_records_created_at", "chat_usage_records", ["created_at"])
    try:
        op.execute(
            """
            INSERT INTO chat_usage_records (run_id, user_id, created_at)
            SELECT run_id, owner_user_id, created_at
            FROM agui_runs
            ON CONFLICT (run_id) DO NOTHING
            """
        )
    except Exception:
        # SQLite 或尚未有 agui_runs 表时跳过回填。
        pass


def downgrade() -> None:
    """回滚问答使用量记录表。"""
    inspector = sa.inspect(op.get_bind())
    if "chat_usage_records" not in inspector.get_table_names():
        return
    op.drop_index("ix_chat_usage_records_created_at", table_name="chat_usage_records")
    op.drop_index("ix_chat_usage_records_user_id", table_name="chat_usage_records")
    op.drop_table("chat_usage_records")
