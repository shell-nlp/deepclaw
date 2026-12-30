from __future__ import annotations

from typing import Literal

from deepclaw.common.vector_store.base import AbstractVectorStore
from deepclaw.common.vector_store.elasticsearch import ElasticsearchVectorStore
from deepclaw.common.vector_store.sqlite_vec import SqliteVecVectorStore
from deepclaw.constant import HOME_PATH
from deepclaw.settings import settings
from deepclaw.utils.db import database_backend

VectorStoreBackend = Literal["elasticsearch", "pgsql", "sqlite", "none"]


def _load_pg_vector_store():
    from deepclaw.common.vector_store.pgsql import PgVectorStore

    return PgVectorStore


def create_vector_store(
    *,
    backend: VectorStoreBackend,
    embedding_model=None,
    embedding_dimensions: int | None = None,
) -> AbstractVectorStore:
    """统一创建向量库实例，减少业务侧直接依赖具体实现。

    Args:
        backend: 向量库后端标识。
        embedding_model: 写入与检索使用的嵌入模型。
        embedding_dimensions: 向量维度；为空时由实现自行推断。

    Returns:
        AbstractVectorStore: 对应后端的向量库实例。

    Raises:
        ValueError: 后端未启用，或缺少该后端必需的连接配置时抛出。
    """

    if backend == "none":
        raise ValueError(
            "VECTOR_STORE_BACKEND=none 未启用向量库，知识库功能不可用；"
            "如需知识库请配置 pgsql 或 elasticsearch。"
        )

    if backend == "sqlite":
        db_path = settings.SQLITE_VECTOR_DB_PATH or str(HOME_PATH / "vector.db")
        return SqliteVecVectorStore(
            db_path,
            embedding_model=embedding_model,
            embedding_dimensions=embedding_dimensions,
        )

    if backend == "elasticsearch":
        if not settings.ES_URL:
            raise ValueError("未配置 ES_URL，无法创建 ElasticsearchVectorStore")
        return ElasticsearchVectorStore(
            url=settings.ES_URL,
            username=settings.ES_URSR,
            password=settings.ES_PWD,
            embedding_model=embedding_model,
        )

    if not settings.DATABASE_URL or database_backend(settings.DATABASE_URL) != "postgresql":
        raise ValueError("未配置 PostgreSQL 类型的 DATABASE_URL，无法创建 PgVectorStore")
    pg_vector_store_cls = _load_pg_vector_store()

    return pg_vector_store_cls(
        database_url=settings.DATABASE_URL,
        embedding_model=embedding_model,
        embedding_dimensions=embedding_dimensions,
        schema_name=settings.DATABASE_SCHEMA or "public",
    )

def create_default_vector_store(
    *,
    embedding_model=None,
    embedding_dimensions: int | None = None,
) -> AbstractVectorStore:
    """按配置创建默认向量库实例，减少业务侧显式判断后端。"""
    return create_vector_store(
        backend=settings.VECTOR_STORE_BACKEND,
        embedding_model=embedding_model,
        embedding_dimensions=embedding_dimensions,
    )
