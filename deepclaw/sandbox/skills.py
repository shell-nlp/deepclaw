from __future__ import annotations

import json
import shutil
from pathlib import Path

from loguru import logger

from deepclaw.constant import SKILL_RUNTIME_PATH, WORKSPACE_PATH, skill_user_key

SKILLS_SYNC_MAX_BYTES = 50 * 1024 * 1024


def user_skills_source(user_id: str) -> Path:
    """返回当前用户按启用开关物化后的有效技能目录。

    Args:
        user_id: 当前用户标识。

    Returns:
        宿主侧有效技能目录。
    """

    return SKILL_RUNTIME_PATH / skill_user_key(user_id) / "skills"


def mirror_managed_skills(source_dir: Path, target_dir: Path) -> None:
    """把用户有效技能镜像到宿主挂载的沙箱私有技能目录。

    只覆盖由技能管理同步过来的目录，保留用户在沙箱内自行创建的技能。

    Args:
        source_dir: 宿主侧按用户物化后的技能目录。
        target_dir: 沙箱私有技能在宿主上的挂载目录。
    """

    if not source_dir.is_dir():
        return
    target_dir.mkdir(parents=True, exist_ok=True)
    marker = target_dir / ".managed_skills.json"
    try:
        previous = set(json.loads(marker.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        previous = set()
    current = {
        path.name
        for path in source_dir.iterdir()
        if path.is_dir() and (path / "SKILL.md").exists()
    }
    for name in previous - current:
        shutil.rmtree(target_dir / name, ignore_errors=True)
    for name in current:
        destination = target_dir / name
        if destination.exists():
            shutil.rmtree(destination)
        shutil.copytree(source_dir / name, destination)
    marker.write_text(json.dumps(sorted(current)), encoding="utf-8")


def collect_workspace_entries(
    user_id: str,
    *,
    skills_root: str,
    agents_root: str,
    max_bytes: int = SKILLS_SYNC_MAX_BYTES,
) -> list[dict[str, object]]:
    """收集需要写入沙箱的文件条目。

    个人与共用技能按用户物化后写入私有技能目录，AGENTS.md 写入公共工作区。

    Args:
        user_id: 当前用户标识。
        skills_root: 沙箱内私有技能目录路径。
        agents_root: 沙箱内 AGENTS.md 路径。
        max_bytes: 单次同步允许的最大字节数。

    Returns:
        E2B 风格的文件写入条目列表；超过上限时返回空列表。
    """

    entries: list[dict[str, object]] = []
    total_bytes = 0
    sources: list[tuple[Path, str]] = []
    skill_source = user_skills_source(user_id)
    if skill_source.is_dir():
        sources.append((skill_source, skills_root))
    agents_md = WORKSPACE_PATH / "AGENTS.md"
    if agents_md.is_file():
        sources.append((agents_md, agents_root))

    for source, target_root in sources:
        files = (
            [source]
            if source.is_file()
            else [path for path in sorted(source.rglob("*")) if path.is_file()]
        )
        for path in files:
            data = path.read_bytes()
            total_bytes += len(data)
            if total_bytes > max_bytes:
                logger.warning("公共工作区超过 {} 字节，跳过同步", max_bytes)
                return []
            relative = (
                target_root
                if source.is_file()
                else f"{target_root}/{path.relative_to(source).as_posix()}"
            )
            entries.append({"path": relative, "data": data})
    return entries
