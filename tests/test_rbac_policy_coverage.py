"""RBAC 策略与代码一致性回归测试。

策略文件、权限定义和路由上声明的权限必须保持一致：
1. 代码里每个 require_permission 声明的路径动作，内置角色都要能通过；
2. 权限定义中出现过的每条规则都要写进策略文件，避免角色权限矩阵出现「未归类规则」。
"""

import csv
import io
import pathlib
import re

from deepclaw.web_backend.auth.rbac.enforcer import resolve_rbac_paths
from deepclaw.web_backend.auth.rbac.permissions import PERMISSION_DEFINITIONS

PACKAGE_ROOT = pathlib.Path(__file__).resolve().parents[1] / "deepclaw"
REQUIRE_PERMISSION_PATTERN = re.compile(
    r"require_permission\(\s*[\"']([^\"']+)[\"']\s*,\s*[\"']([^\"']+)[\"']"
)


def _read_policy_rows() -> list[tuple[str, str, str]]:
    """读取策略文件中的 p 规则。

    Returns:
        list[tuple[str, str, str]]: 主体、路径、动作三元组。
    """
    _, policy_path = resolve_rbac_paths()
    with io.open(policy_path, encoding="utf-8") as handle:
        rows = [row for row in csv.reader(handle) if row and row[0].strip() == "p"]
    return [(row[1].strip(), row[2].strip(), row[3].strip()) for row in rows]


def _key_match(key: str, pattern: str) -> bool:
    """按 Casbin keyMatch 语义匹配路径。

    Args:
        key: 实际请求路径。
        pattern: 策略中的路径模式。

    Returns:
        bool: 匹配时返回真。
    """
    if pattern.endswith("*"):
        return key.startswith(pattern[:-1])
    return key == pattern


def _collect_declared_permissions() -> set[tuple[str, str]]:
    """收集代码中所有 require_permission 声明的路径与动作。

    Returns:
        set[tuple[str, str]]: 路径动作二元组。
    """
    declared: set[tuple[str, str]] = set()
    for file in PACKAGE_ROOT.rglob("*.py"):
        text = file.read_text(encoding="utf-8")
        for path, action in REQUIRE_PERMISSION_PATTERN.findall(text):
            declared.add((path, action))
    return declared


def test_builtin_roles_cover_all_declared_permissions():
    """验证内置角色覆盖代码中声明的全部权限路径。

    管理员继承普通用户，两者规则合并后应能匹配所有路由声明，
    否则对应页面会直接返回 403。
    """
    builtin_rules = {(path, action) for subject, path, action in _read_policy_rows() if subject in ("admin", "user")}
    uncovered = [
        (path, action)
        for path, action in sorted(_collect_declared_permissions())
        if not any(_key_match(path, rule_path) and rule_action == action for rule_path, rule_action in builtin_rules)
    ]
    assert uncovered == [], f"内置角色缺少以下权限策略: {uncovered}"


def test_policy_file_covers_all_permission_definitions():
    """验证权限定义中的每条规则都写进了策略文件。

    缺少的规则会以「未归类规则」的形式出现在角色权限矩阵之外。
    """
    policy_pairs = {(path, action) for _, path, action in _read_policy_rows()}
    defined_pairs = {
        (rule.path.strip(), rule.action.strip())
        for definition in PERMISSION_DEFINITIONS
        for rule in definition.rules
    }
    assert defined_pairs - policy_pairs == set()
