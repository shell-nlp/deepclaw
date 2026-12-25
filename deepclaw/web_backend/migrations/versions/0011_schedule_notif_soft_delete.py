"""增加定时任务通知软删除时间字段。"""

from alembic import op
import sqlalchemy as sa


revision = "0011_schedule_notif_soft_delete"
down_revision = "0010_chat_message_feedback"
branch_labels = None
depends_on = None


def _column_names() -> set[str]:
    """返回当前定时任务运行表的列名。

    Args:
        无。
    """
    inspector = sa.inspect(op.get_bind())
    if "scheduled_task_runs" not in inspector.get_table_names():
        return set()
    return {column["name"] for column in inspector.get_columns("scheduled_task_runs")}


def upgrade() -> None:
    """幂等增加通知软删除字段。"""
    if "notification_deleted_at" not in _column_names():
        op.add_column(
            "scheduled_task_runs",
            sa.Column("notification_deleted_at", sa.DateTime(), nullable=True),
        )


def downgrade() -> None:
    """回滚时移除通知软删除字段。"""
    if "notification_deleted_at" in _column_names():
        op.drop_column("scheduled_task_runs", "notification_deleted_at")
