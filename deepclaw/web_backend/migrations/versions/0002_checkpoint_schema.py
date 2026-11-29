"""修复历史检查点表结构。"""

from pathlib import Path

from alembic import op

revision = "0002_checkpoint_schema"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """修复已登记基线版本的旧检查点表。"""
    ddl = Path(__file__).resolve().parents[1] / "repair_legacy_checkpoints.sql"
    op.get_bind().exec_driver_sql(ddl.read_text(encoding="utf-8"))


def downgrade() -> None:
    """阻止降级为无法读写的检查点表结构。"""
    raise RuntimeError("检查点表结构修复不支持降级。")
