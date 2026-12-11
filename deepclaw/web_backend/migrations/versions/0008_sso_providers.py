"""增加 OIDC 单点登录提供方配置表。"""

from alembic import op
import sqlalchemy as sa

revision = "0008_sso_providers"
down_revision = "0007_auth_identities"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """幂等创建 SSO 提供方配置表。"""
    inspector = sa.inspect(op.get_bind())
    if "sso_providers" in inspector.get_table_names():
        return
    op.create_table(
        "sso_providers",
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("display_name", sa.String(length=64), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("issuer", sa.String(length=512), nullable=False),
        sa.Column("client_id", sa.String(length=255), nullable=False),
        sa.Column("client_secret", sa.String(length=1024), nullable=False),
        sa.Column("scopes", sa.String(length=255), nullable=False),
        sa.Column("token_auth_method", sa.String(length=32), nullable=False),
        sa.Column("subject_claim", sa.String(length=64), nullable=False),
        sa.Column("email_claim", sa.String(length=64), nullable=False),
        sa.Column("name_claim", sa.String(length=64), nullable=False),
        sa.Column("username_claim", sa.String(length=64), nullable=False),
        sa.Column("role_claim", sa.String(length=64), nullable=False),
        sa.Column("role_map", sa.JSON(), nullable=True),
        sa.Column("default_role", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("code"),
    )


def downgrade() -> None:
    """回滚 SSO 提供方配置表。"""
    inspector = sa.inspect(op.get_bind())
    if "sso_providers" in inspector.get_table_names():
        op.drop_table("sso_providers")
