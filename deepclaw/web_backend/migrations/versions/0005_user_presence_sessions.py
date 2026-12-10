"""增加浏览器在线心跳会话表。"""

from alembic import op
import sqlalchemy as sa

revision = "0005_user_presence_sessions"
down_revision = "0004_chat_usage_records"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """幂等创建在线心跳会话表和查询索引。"""
    inspector = sa.inspect(op.get_bind())
    if "user_presence_sessions" not in inspector.get_table_names():
        op.create_table(
            "user_presence_sessions",
            sa.Column("user_id", sa.String(length=255), nullable=False),
            sa.Column("session_id", sa.String(length=128), nullable=False),
            sa.Column("last_seen_at", sa.DateTime(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint("user_id", "session_id"),
        )
    index_names = {
        index["name"]
        for index in sa.inspect(op.get_bind()).get_indexes("user_presence_sessions")
    }
    if "ix_user_presence_sessions_user_id" not in index_names:
        op.create_index(
            "ix_user_presence_sessions_user_id",
            "user_presence_sessions",
            ["user_id"],
        )
    if "ix_user_presence_sessions_last_seen" not in index_names:
        op.create_index(
            "ix_user_presence_sessions_last_seen",
            "user_presence_sessions",
            ["last_seen_at"],
        )


def downgrade() -> None:
    """回滚在线心跳会话表。"""
    inspector = sa.inspect(op.get_bind())
    if "user_presence_sessions" not in inspector.get_table_names():
        return
    op.drop_index(
        "ix_user_presence_sessions_last_seen",
        table_name="user_presence_sessions",
    )
    op.drop_index(
        "ix_user_presence_sessions_user_id",
        table_name="user_presence_sessions",
    )
    op.drop_table("user_presence_sessions")
