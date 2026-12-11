"""增加外部身份绑定表。"""

from alembic import op
import sqlalchemy as sa

revision = "0007_auth_identities"
down_revision = "0006_usage_user_created_index"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """幂等创建外部身份绑定表。"""
    inspector = sa.inspect(op.get_bind())
    if "auth_identities" not in inspector.get_table_names():
        op.create_table(
            "auth_identities",
            sa.Column("provider", sa.String(length=32), nullable=False),
            sa.Column("external_id", sa.String(length=255), nullable=False),
            sa.Column("user_id", sa.String(length=128), nullable=False),
            sa.Column("email", sa.String(length=320), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint("provider", "external_id"),
        )
    index_names = {
        index["name"]
        for index in sa.inspect(op.get_bind()).get_indexes("auth_identities")
    }
    if "ix_auth_identities_user_id" not in index_names:
        op.create_index("ix_auth_identities_user_id", "auth_identities", ["user_id"])


def downgrade() -> None:
    """回滚外部身份绑定表。"""
    inspector = sa.inspect(op.get_bind())
    if "auth_identities" not in inspector.get_table_names():
        return
    op.drop_index("ix_auth_identities_user_id", table_name="auth_identities")
    op.drop_table("auth_identities")
