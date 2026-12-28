"""为 AG-UI Thread 增加固定运行模式。"""

from alembic import op
import sqlalchemy as sa


revision = "0012_agui_thread_runtime_mode"
down_revision = "0011_schedule_notif_soft_delete"
branch_labels = None
depends_on = None

TABLE_NAME = "agui_threads"
INDEX_NAME = "ix_agui_threads_runtime_mode"


def _column_names() -> set[str]:
    """返回当前 Thread 表列名。

    Args:
        无。
    """
    inspector = sa.inspect(op.get_bind())
    if TABLE_NAME not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns(TABLE_NAME)}


def upgrade() -> None:
    """幂等增加 Thread 运行模式字段和索引。

    Args:
        无。
    """
    if "runtime_mode" not in _column_names():
        op.add_column(
            TABLE_NAME,
            sa.Column(
                "runtime_mode",
                sa.String(length=32),
                nullable=False,
                server_default="standard",
            ),
        )
    index_names = {
        index["name"]
        for index in sa.inspect(op.get_bind()).get_indexes(TABLE_NAME)
    }
    if INDEX_NAME not in index_names:
        op.create_index(INDEX_NAME, TABLE_NAME, ["runtime_mode"])


def downgrade() -> None:
    """回滚 Thread 运行模式字段和索引。

    Args:
        无。
    """
    index_names = {
        index["name"]
        for index in sa.inspect(op.get_bind()).get_indexes(TABLE_NAME)
    }
    if INDEX_NAME in index_names:
        op.drop_index(INDEX_NAME, table_name=TABLE_NAME)
    if "runtime_mode" in _column_names():
        op.drop_column(TABLE_NAME, "runtime_mode")