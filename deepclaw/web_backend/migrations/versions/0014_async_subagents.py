"""新增异步子代理 Thread/Run 持久化表。"""

from alembic import op
import sqlalchemy as sa


revision = "0014_async_subagents"
down_revision = "0013_agent_global_config"
branch_labels = None
depends_on = None

THREAD_TABLE = "async_subagent_threads"
RUN_TABLE = "async_subagent_runs"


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


def upgrade() -> None:
    """幂等创建异步子代理 Thread 与 Run 表。

    Args:
        无。
    """
    if not _has_table(THREAD_TABLE):
        op.create_table(
            THREAD_TABLE,
            sa.Column("thread_id", sa.String(length=128), primary_key=True, nullable=False),
            sa.Column("parent_thread_id", sa.String(length=128), nullable=False),
            sa.Column("owner_user_id", sa.String(length=128), nullable=False),
            sa.Column("agent_name", sa.String(length=128), nullable=False),
            sa.Column("graph_id", sa.String(length=128), nullable=False),
            sa.Column("runtime_mode", sa.String(length=32), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("metadata_payload", sa.JSON(), nullable=False),
            sa.Column("values_payload", sa.JSON(), nullable=False),
            sa.Column("interrupts_payload", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.Float(), nullable=False),
            sa.Column("updated_at", sa.Float(), nullable=False),
        )
    for index_name, column in (
        ("ix_async_subagent_threads_parent_thread_id", "parent_thread_id"),
        ("ix_async_subagent_threads_owner_user_id", "owner_user_id"),
    ):
        if not _has_index(THREAD_TABLE, index_name):
            op.create_index(index_name, THREAD_TABLE, [column])

    if not _has_table(RUN_TABLE):
        op.create_table(
            RUN_TABLE,
            sa.Column("run_id", sa.String(length=128), primary_key=True, nullable=False),
            sa.Column("thread_id", sa.String(length=128), nullable=False),
            sa.Column("assistant_id", sa.String(length=128), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("input_payload", sa.JSON(), nullable=True),
            sa.Column("command_payload", sa.JSON(), nullable=True),
            sa.Column("config_payload", sa.JSON(), nullable=True),
            sa.Column("metadata_payload", sa.JSON(), nullable=False),
            sa.Column("multitask_strategy", sa.String(length=32), nullable=True),
            sa.Column("idempotency_key", sa.String(length=256), nullable=True),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.Float(), nullable=False),
            sa.Column("updated_at", sa.Float(), nullable=False),
            sa.Column("started_at", sa.Float(), nullable=True),
            sa.Column("finished_at", sa.Float(), nullable=True),
        )
    for index_name, column in (
        ("ix_async_subagent_runs_thread_id", "thread_id"),
        ("ix_async_subagent_runs_idempotency_key", "idempotency_key"),
    ):
        if not _has_index(RUN_TABLE, index_name):
            op.create_index(index_name, RUN_TABLE, [column])


def downgrade() -> None:
    """删除异步子代理 Thread 与 Run 表。

    Args:
        无。
    """
    if _has_table(RUN_TABLE):
        op.drop_table(RUN_TABLE)
    if _has_table(THREAD_TABLE):
        op.drop_table(THREAD_TABLE)
