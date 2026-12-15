"""图表地址与后端挂载路径测试。"""

from __future__ import annotations

from deepclaw.middleware.chart import utils as chart_utils


def test_chart_public_url_only_keeps_path_prefix(monkeypatch) -> None:
    """验证配置的完整域名不会被写进图表地址，只保留路径前缀。

    Args:
        monkeypatch: pytest 补丁工具。
    """
    settings = chart_utils.settings
    monkeypatch.setattr(settings, "CHART_PUBLIC_URL", "https://old.example.com/tool/charts/")

    assert chart_utils._resolve_chart_public_url() == "/tool"


def test_chart_public_url_ignores_local_host(monkeypatch) -> None:
    """验证只配路径前缀时不会再拼上服务器侧 LOCAL_HOST。

    Args:
        monkeypatch: pytest 补丁工具。
    """
    settings = chart_utils.settings
    monkeypatch.setattr(settings, "CHART_PUBLIC_URL", "/charts")
    monkeypatch.setattr(settings, "LOCAL_HOST", "http://localhost:7869")

    assert chart_utils._resolve_chart_public_url() == ""


def _collect_route_paths(routes) -> set[str]:
    """递归收集应用及被包含路由的路径。

    Args:
        routes: FastAPI/Starlette 路由列表。

    Returns:
        所有已注册路由的路径集合。
    """
    paths: set[str] = set()
    for route in routes:
        path = getattr(route, "path", None)
        if path:
            paths.add(path)
        included_router = getattr(route, "original_router", None)
        if included_router is not None:
            paths |= _collect_route_paths(included_router.routes)
    return paths


def test_chart_routes_only_use_api_prefix() -> None:
    """验证图表只挂在 /api/charts，只转发 /api 的反代也能取图。

    Args:
        无。
    """
    from deepclaw.web_backend.app import create_app

    paths = _collect_route_paths(create_app().routes)

    assert "/api/charts/{file_name}" in paths
    assert "/charts/{file_name}" not in paths
