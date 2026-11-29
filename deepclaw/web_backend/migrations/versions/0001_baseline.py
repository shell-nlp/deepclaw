"""固定业务元数据和 LangGraph 的 PostgreSQL 初始结构。"""

import re
from pathlib import Path
from uuid import uuid4

from alembic import op
from sqlalchemy import text
from sqlalchemy.engine import Connection

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None

# 目录查询用于比较既有库和基线结构。索引按定义比较，允许历史库使用不同索引名。
COLUMNS = text("""
    SELECT c.relname, a.attname, pg_catalog.format_type(a.atttypid, a.atttypmod),
           a.attnotnull, pg_get_expr(d.adbin, d.adrelid),
           a.attidentity <> '' OR a.attgenerated <> ''
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    JOIN pg_attribute a ON a.attrelid = c.oid
    LEFT JOIN pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
    WHERE n.nspname = current_schema() AND c.relkind IN ('r', 'p')
      AND c.relname = ANY(:tables) AND a.attnum > 0 AND NOT a.attisdropped
""")
CONSTRAINTS = text("""
    SELECT c.relname, pg_get_constraintdef(t.oid)
    FROM pg_constraint t
    JOIN pg_class c ON c.oid = t.conrelid
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = current_schema() AND c.relname = ANY(:tables) AND t.convalidated
""")
INDEXES = text("""
    SELECT c.relname, i.indisunique, split_part(pg_get_indexdef(i.indexrelid), ' USING ', 2)
    FROM pg_index i
    JOIN pg_class c ON c.oid = i.indrelid
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = current_schema() AND c.relname = ANY(:tables)
      AND i.indisvalid AND i.indisready
""")


def _snapshot(conn: Connection, tables: list[str]) -> tuple[dict, set, set]:
    """读取目标表的列、约束和索引定义。

    Args:
        conn: 迁移事务连接。
        tables: 基线覆盖的数据表。
    """
    params = {"tables": tables}
    columns = {(table, name): (kind, required, default, generated)
               for table, name, kind, required, default, generated in conn.execute(COLUMNS, params)}
    return columns, set(conn.execute(CONSTRAINTS, params)), set(conn.execute(INDEXES, params))


def _apply_snapshot(conn: Connection, ddl: str) -> None:
    """执行冻结的基线语句。

    Args:
        conn: 迁移事务连接。
        ddl: 仓库内的基线 SQL。
    """
    # 首版 SQL 没有过程体；逐条执行以兼容 psycopg 的参数协议。
    for statement in ddl.split(";"):
        if statement.strip():
            conn.exec_driver_sql(statement)


def _repair_empty_checkpoint_table(conn: Connection) -> None:
    """修正历史 ORM 提前创建的空检查点表，保留表和索引。

    Args:
        conn: 位于应用 schema 的迁移事务连接。
    """
    columns, _, _ = _snapshot(conn, ["checkpoints"])
    legacy_types = {"thread_id": "character varying", "checkpoint_ns": "character varying",
                    "checkpoint_id": "character varying", "checkpoint": "json"}
    if {name: data[0] for (_, name), data in columns.items()} != legacy_types:
        return
    conn.exec_driver_sql("LOCK TABLE checkpoints IN ACCESS EXCLUSIVE MODE")
    if conn.exec_driver_sql("SELECT EXISTS (SELECT 1 FROM checkpoints)").scalar_one():
        raise RuntimeError("历史 ORM 检查点表已有记录，需确认数据格式后再迁移。")
    conn.exec_driver_sql("""
        ALTER TABLE checkpoints
            ALTER COLUMN thread_id TYPE text,
            ALTER COLUMN checkpoint_ns TYPE text,
            ALTER COLUMN checkpoint_ns SET DEFAULT '',
            ALTER COLUMN checkpoint_id TYPE text,
            ALTER COLUMN checkpoint TYPE jsonb USING checkpoint::jsonb,
            ALTER COLUMN checkpoint SET NOT NULL,
            ADD COLUMN parent_checkpoint_id text,
            ADD COLUMN type text,
            ADD COLUMN metadata jsonb NOT NULL DEFAULT '{}'
    """)


def upgrade() -> None:
    """初始化缺失对象并核对已有业务表和 LangGraph 表。"""
    conn = op.get_bind()
    ddl = Path(__file__).with_suffix(".sql").read_text(encoding="utf-8")
    tables = re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", ddl)
    schema = conn.exec_driver_sql("SELECT current_schema()").scalar_one()
    quote = conn.dialect.identifier_preparer.quote_identifier
    for table, expected_version in (("checkpoint_migrations", 9), ("store_migrations", 3)):
        if conn.execute(text("SELECT to_regclass(:name)"), {"name": table}).scalar():
            version = conn.exec_driver_sql(f"SELECT max(v) FROM {table}").scalar()
            if version is not None and version > expected_version:
                raise RuntimeError(f"{table} 已由更新的 LangGraph 版本迁移，停止接管。")

    # 在同一事务内生成参考结构，使类型和约束使用目标 PostgreSQL 自身的表示。
    reference = quote(f"_deepclaw_baseline_{uuid4().hex}")
    conn.exec_driver_sql(f"CREATE SCHEMA {reference}")
    conn.exec_driver_sql(f"SET LOCAL search_path TO {reference}")
    _apply_snapshot(conn, ddl)
    expected_columns, expected_constraints, expected_indexes = _snapshot(conn, tables)

    conn.exec_driver_sql(f"SET LOCAL search_path TO {quote(schema)}")
    _repair_empty_checkpoint_table(conn)
    _apply_snapshot(conn, ddl)
    columns, constraints, indexes = _snapshot(conn, tables)
    mismatches = []
    for key, (kind, required, default, generated) in expected_columns.items():
        actual = columns.get(key)
        if (actual is None or actual[:2] != (kind, required)
                or (default and not actual[2] and not actual[3])
                or (generated and not actual[3])):
            mismatches.append("列 " + ".".join(key))
    for key in columns.keys() - expected_columns.keys():
        _, required, default, generated = columns[key]
        if required and not default and not generated:
            mismatches.append("额外必填列 " + ".".join(key))
    mismatches.extend(f"约束 {table} {definition}" for table, definition
                      in expected_constraints - constraints)
    mismatches.extend(f"索引 {table} {definition}" for table, _, definition
                      in expected_indexes - indexes)
    if mismatches:
        raise RuntimeError("数据库与初始迁移基线不匹配：\n- " + "\n- ".join(sorted(mismatches)))
    conn.exec_driver_sql(f"DROP SCHEMA {reference} CASCADE")
    conn.exec_driver_sql("""
        UPDATE agui_runs SET agent_id = 'rag'
        WHERE agent_id = 'agent'
          AND (strpos(CAST(input_json AS TEXT), '"index_names"') > 0
               OR strpos(CAST(input_json AS TEXT), '"index_name"') > 0)
    """)
    conn.exec_driver_sql("""
        UPDATE agui_threads AS thread SET agent_id = run.agent_id
        FROM (
            SELECT DISTINCT ON (thread_id) thread_id, agent_id FROM agui_runs
            ORDER BY thread_id, updated_at DESC, run_id DESC
        ) AS run
        WHERE run.thread_id = thread.thread_id AND thread.agent_id IS DISTINCT FROM run.agent_id
    """)


def downgrade() -> None:
    """保留业务数据，阻止删除初始结构。"""
    raise RuntimeError("初始基线不支持降级。需要回退数据库时请恢复发布前的备份。")
