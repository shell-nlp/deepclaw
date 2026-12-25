"""增加聊天回答反馈表。"""

import sqlalchemy as sa

revision = "0010_chat_message_feedback"
down_revision = "0009_skill_preferences"
branch_labels = None
depends_on = None

TABLE_NAME = "chat_message_feedback"
UNIQUE_CONSTRAINT = "uq_chat_message_feedback_target"
INDEXES = (
    ("ix_chat_message_feedback_user_id", ["user_id"]),
    ("ix_chat_message_feedback_thread_id", ["thread_id"]),
    ("ix_chat_message_feedback_created_at", ["created_at"]),
    ("ix_chat_message_feedback_rating", ["rating"]),
)


def upgrade() -> None:
    """幂等创建聊天回答反馈表、唯一约束与查询索引。"""
    from alembic import op

    inspector = sa.inspect(op.get_bind())
    if TABLE_NAME not in inspector.get_table_names():
        op.create_table(
            TABLE_NAME,
            sa.Column("id", sa.String(length=32), nullable=False),
            sa.Column("user_id", sa.String(length=128), nullable=False),
            sa.Column("thread_id", sa.String(length=255), nullable=False),
            sa.Column("answer_index", sa.Integer(), nullable=False),
            sa.Column("rating", sa.String(length=16), nullable=False),
            sa.Column("question", sa.Text(), nullable=False),
            sa.Column("answer", sa.Text(), nullable=False),
            sa.Column("message_id", sa.String(length=255), nullable=True),
            sa.Column("run_id", sa.String(length=255), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "user_id",
                "thread_id",
                "answer_index",
                name=UNIQUE_CONSTRAINT,
            ),
        )
    index_names = {
        index["name"]
        for index in sa.inspect(op.get_bind()).get_indexes(TABLE_NAME)
    }
    for index_name, columns in INDEXES:
        if index_name not in index_names:
            op.create_index(index_name, TABLE_NAME, columns)
    if op.get_bind().dialect.name == "postgresql":
        # SQLite 不支持为已有表补约束；新库建表时已经带上唯一约束。
        unique_names = {
            constraint["name"]
            for constraint in sa.inspect(op.get_bind()).get_unique_constraints(TABLE_NAME)
        }
        if UNIQUE_CONSTRAINT not in unique_names:
            op.create_unique_constraint(
                UNIQUE_CONSTRAINT,
                TABLE_NAME,
                ["user_id", "thread_id", "answer_index"],
            )


def downgrade() -> None:
    """回滚聊天回答反馈表。"""
    from alembic import op

    inspector = sa.inspect(op.get_bind())
    if TABLE_NAME not in inspector.get_table_names():
        return
    index_names = {
        index["name"]
        for index in sa.inspect(op.get_bind()).get_indexes(TABLE_NAME)
    }
    for index_name, _ in INDEXES:
        if index_name in index_names:
            op.drop_index(index_name, table_name=TABLE_NAME)
    op.drop_table(TABLE_NAME)
