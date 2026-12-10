"""增加账号使用量聚合索引。"""

from alembic import op
import sqlalchemy as sa

revision = "0006_usage_user_created_index"
down_revision = "0005_user_presence_sessions"
branch_labels = None
depends_on = None


def _index_names() -> set[str]:
    """返回问答使用量表的索引名称。

    Args:
        无。
    """
    inspector = sa.inspect(op.get_bind())
    if "chat_usage_records" not in inspector.get_table_names():
        return set()
    return {
        index["name"]
        for index in inspector.get_indexes("chat_usage_records")
    }


def upgrade() -> None:
    """幂等增加按用户和时间聚合的复合索引。"""
    if "ix_chat_usage_records_user_created" not in _index_names():
        op.create_index(
            "ix_chat_usage_records_user_created",
            "chat_usage_records",
            ["user_id", "created_at"],
        )


def downgrade() -> None:
    """回滚账号使用量聚合索引。"""
    if "ix_chat_usage_records_user_created" in _index_names():
        op.drop_index(
            "ix_chat_usage_records_user_created",
            table_name="chat_usage_records",
        )
