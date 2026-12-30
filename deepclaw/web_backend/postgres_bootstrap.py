"""在应用持久化组件启动前初始化 PostgreSQL 数据库与 schema。"""

from psycopg import AsyncConnection, OperationalError, sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from deepclaw.utils.db import postgres_libpq_url


async def initialize_postgres(
    database_url: str, schema_name: str | None, *, enable_vector_store: bool,
) -> None:
    """创建缺失的目标库、schema 和向量扩展。DDL 与数据库目录检查集中在启动迁移中。

    Args:
        database_url: 带有目标库名的 PostgreSQL 连接串。
        schema_name: 可选的应用 schema。
        enable_vector_store: 是否在目标库初始化向量检索所需扩展。
    """
    database_url = postgres_libpq_url(database_url)
    connection_parameters = conninfo_to_dict(database_url)
    connect_timeout = int(connection_parameters.get("connect_timeout", 5))
    database_name = connection_parameters.get("dbname")
    if not database_name:
        raise RuntimeError("PostgreSQL 类型的 DATABASE_URL 必须指定目标数据库名。")
    try:
        conn = await AsyncConnection.connect(database_url, connect_timeout=connect_timeout)
    except OperationalError:
        # libpq 在握手失败时可能不返回 SQLSTATE，以维护库的目录查询确认目标库是否缺失。
        maintenance_url = make_conninfo(database_url, dbname="postgres")
        async with await AsyncConnection.connect(
            maintenance_url, autocommit=True, connect_timeout=connect_timeout,
        ) as maintenance_conn:
            await maintenance_conn.execute(
                "SELECT pg_advisory_lock(hashtext('deepclaw:create_database'), hashtext(%s))",
                (database_name,),
            )
            found = await maintenance_conn.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s", (database_name,),
            )
            if await found.fetchone() is None:
                await maintenance_conn.execute(
                    sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database_name))
                )
        conn = await AsyncConnection.connect(database_url, connect_timeout=connect_timeout)

    async with conn:
        if not schema_name and not enable_vector_store:
            return
        await conn.execute("SELECT pg_advisory_xact_lock(hashtext('deepclaw:initialize_schema'))")
        if schema_name:
            found = await conn.execute("SELECT 1 FROM pg_namespace WHERE nspname = %s", (schema_name,))
            if await found.fetchone() is None:
                await conn.execute(
                    sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name))
                )
        if enable_vector_store:
            for extension_name in ("vector", "pg_search"):
                found = await conn.execute(
                    "SELECT 1 FROM pg_extension WHERE extname = %s", (extension_name,),
                )
                if await found.fetchone() is None:
                    await conn.execute(
                        sql.SQL("CREATE EXTENSION {}").format(sql.Identifier(extension_name))
                    )
