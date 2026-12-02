"""采集 LangGraph PostgreSQL 连接池诊断信息。"""

from typing import Any

from psycopg_pool import AsyncConnectionPool

_POOLS: dict[str, AsyncConnectionPool[Any]] = {}


def register_postgres_pool(name: str, pool: AsyncConnectionPool[Any]) -> None:
    """登记运行中的连接池。

    Args:
        name: 稳定诊断名称。
        pool: psycopg 异步连接池。
    """
    _POOLS[name] = pool


def unregister_postgres_pool(name: str) -> None:
    """移除已经关闭的连接池。

    Args:
        name: 稳定诊断名称。
    """
    _POOLS.pop(name, None)


def postgres_pool_diagnostics() -> list[dict[str, Any]]:
    """返回可用于日志的连接池容量和等待状态。"""
    result = []
    for name, pool in _POOLS.items():
        try:
            stats = pool.get_stats()
        except Exception as exc:
            result.append({"name": name, "error_type": type(exc).__name__})
            continue
        result.append({
            "name": name,
            "min_size": stats.get("pool_min"),
            "max_size": stats.get("pool_max"),
            "size": stats.get("pool_size"),
            "available": stats.get("pool_available"),
            "waiting": stats.get("requests_waiting"),
            "request_errors": stats.get("requests_errors"),
            "usage_ms": stats.get("usage_ms"),
        })
    return result
