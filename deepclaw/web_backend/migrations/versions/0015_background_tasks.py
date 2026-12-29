"""新增 DeepClaw 原生后台任务表。"""

from alembic import op
import sqlalchemy as sa


revision = "0015_background_tasks"
down_revision = "0014_async_subagents"
branch_labels = None
depends_on = None

TASK_TABLE = "background_tasks"


def _has_table(table_name: str) -> bool:
    """判断目标表是否已经存在。

    Args:
        table_name: 数据库表名。
    """
    return table_name in sa.inspect(op.get_bind()).get_table_names()


def _has_index(table_name: str, index_name: str) -> bool:
    """判断目标索引是否已经存在。

    Args:
        table_name: 数据库表名。
        index_name: 索引名。
    """
    if not _has_table(table_name):
        return False
    return any(
        item.get("name") == index_name
        for item in sa.inspect(op.get_bind()).get_indexes(table_name)
    )


def _has_column(table_name: str, column_name: str) -> bool:
    """判断目标表是否已经包含指定列。

    Args:
        table_name: 数据库表名。
        column_name: 列名。
    """
    if not _has_table(table_name):
        return False
    return any(
        item.get("name") == column_name
        for item in sa.inspect(op.get_bind()).get_columns(table_name)
    )


def upgrade() -> None:
    """幂等创建后台任务表及查询索引。

    Args:
        无。
    """
    if not _has_table(TASK_TABLE):
        op.create_table(
            TASK_TABLE,
            sa.Column("task_id", sa.String(length=128), primary_key=True, nullable=False),
            sa.Column("parent_thread_id", sa.String(length=128), nullable=False),
            sa.Column("owner_user_id", sa.String(length=128), nullable=False),
            sa.Column("tool_name", sa.String(length=256), nullable=False),
            sa.Column("agent_name", sa.String(length=256), nullable=False),
            sa.Column("title", sa.String(length=512), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("parent_tool_call_id", sa.String(length=256), nullable=True),
            sa.Column("idempotency_key", sa.String(length=256), nullable=True),
            sa.Column("summary", sa.Text(), nullable=True),
            sa.Column("result_text", sa.Text(), nullable=True),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("metadata_payload", sa.JSON(), nullable=False),
            sa.Column("notification_delivered_at", sa.Float(), nullable=True),
            sa.Column("worker_id", sa.String(length=128), nullable=True),
            sa.Column("heartbeat_at", sa.Float(), nullable=True),
            sa.Column("created_at", sa.Float(), nullable=False),
            sa.Column("updated_at", sa.Float(), nullable=False),
            sa.Column("started_at", sa.Float(), nullable=True),
            sa.Column("finished_at", sa.Float(), nullable=True),
            sa.UniqueConstraint("idempotency_key", name="uq_background_tasks_idempotency_key"),
        )
    for column_name, column in (
        ("worker_id", sa.Column("worker_id", sa.String(length=128), nullable=True)),
        ("heartbeat_at", sa.Column("heartbeat_at", sa.Float(), nullable=True)),
    ):
        if not _has_column(TASK_TABLE, column_name):
            op.add_column(TASK_TABLE, column)

    for index_name, columns in (
        ("ix_background_tasks_parent_thread_id", ["parent_thread_id"]),
        ("ix_background_tasks_owner_user_id", ["owner_user_id"]),
        (
            "ix_background_tasks_notification_lookup",
            ["parent_thread_id", "owner_user_id", "notification_delivered_at"],
        ),
    ):
        if not _has_index(TASK_TABLE, index_name):
            op.create_index(index_name, TASK_TABLE, columns)


def downgrade() -> None:
    """删除后台任务表。

    Args:
        无。
    """
    if _has_table(TASK_TABLE):
        op.drop_table(TASK_TABLE)