from __future__ import annotations

import io
import json
import re
import shutil
import threading
from datetime import datetime
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from loguru import logger
from pydantic import BaseModel, Field

from deepclaw.constant import (
    SKILL_RUNTIME_PATH,
    USER_SKILLS_PATH,
    WORKSPACE_PATH,
    skill_user_key,
)
from deepclaw.web_backend.common.errors import BusinessRuleError

SKILL_SCOPE_SHARED = "shared"
SKILL_SCOPE_USER = "user"


class SkillRecord(BaseModel):
    skill_name: str
    scope: str = SKILL_SCOPE_USER
    path: str
    description: str = ""
    file_count: int = 0
    enabled: bool = True
    created_at: str
    updated_at: str


class SkillListResponse(BaseModel):
    items: list[SkillRecord] = Field(default_factory=list)
    total: int = 0


class SkillUploadResponse(BaseModel):
    skill: SkillRecord
    extracted_files: int = 0


class SkillDeleteResponse(BaseModel):
    skill_name: str
    scope: str = SKILL_SCOPE_USER
    deleted_path: str


class SkillManager:
    # 共用技能目录，仅管理员可上传与删除。
    SKILLS_ROOT = WORKSPACE_PATH / "skills"
    # 用户私有技能根目录，每个用户一个子目录。
    USER_SKILLS_ROOT = USER_SKILLS_PATH
    # 按用户物化后的有效技能目录。
    RUNTIME_ROOT = SKILL_RUNTIME_PATH

    def __init__(self) -> None:
        self.SKILLS_ROOT.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def list_skills(
        self,
        *,
        user_id: str | None = None,
        search: str = "",
    ) -> SkillListResponse:
        normalized_search = search.strip().lower()
        user_disabled = self._user_disabled_keys(user_id)
        shared_disabled = self._shared_disabled_keys()
        items: list[SkillRecord] = []

        for scope, root, disabled in (
            (SKILL_SCOPE_USER, self._user_skills_root(user_id), user_disabled),
            (SKILL_SCOPE_SHARED, self.SKILLS_ROOT, shared_disabled),
        ):
            for skill_dir in self._iter_skill_dirs(root):
                record = self._build_skill_record(
                    skill_dir,
                    scope=scope,
                    enabled=self._skill_key(scope, skill_dir.name) not in disabled,
                )
                if normalized_search and normalized_search not in (
                    f"{record.skill_name}\n{record.description}".lower()
                ):
                    continue
                items.append(record)

        items.sort(key=lambda item: item.updated_at, reverse=True)
        items.sort(key=lambda item: 0 if item.scope == SKILL_SCOPE_USER else 1)
        return SkillListResponse(items=items, total=len(items))

    def upload_skill_zip(
        self,
        *,
        file_name: str,
        data: bytes,
        user_id: str | None = None,
        scope: str = SKILL_SCOPE_USER,
    ) -> SkillUploadResponse:
        normalized_scope = self._normalize_scope(scope)
        if not data:
            raise BusinessRuleError("Uploaded zip file is empty.")
        if not file_name.lower().endswith(".zip"):
            raise BusinessRuleError("Only .zip skill packages are supported.")

        root = self._scope_root(user_id, normalized_scope)
        root.mkdir(parents=True, exist_ok=True)
        members, skill_name = self._load_archive_members(file_name=file_name, data=data)
        target_dir = root / skill_name
        if target_dir.exists():
            raise BusinessRuleError(
                f"Skill {skill_name!r} already exists. Delete it before uploading again."
            )

        extracted_files = 0
        try:
            for relative_path, content in members:
                destination = target_dir / relative_path
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(content)
                extracted_files += 1
        except Exception:
            shutil.rmtree(target_dir, ignore_errors=True)
            raise

        self._set_disabled_key(
            user_id,
            normalized_scope,
            skill_name,
            disabled=False,
        )
        logger.info("Skill uploaded: {} -> {}", file_name, target_dir)
        return SkillUploadResponse(
            skill=self._build_skill_record(
                target_dir,
                scope=normalized_scope,
                enabled=True,
            ),
            extracted_files=extracted_files,
        )

    def delete_skill(
        self,
        *,
        skill_name: str,
        user_id: str | None = None,
        scope: str = SKILL_SCOPE_USER,
    ) -> SkillDeleteResponse:
        normalized_scope = self._normalize_scope(scope)
        normalized_name = self._normalize_skill_name(skill_name)
        root = self._scope_root(user_id, normalized_scope)
        target_dir = root / normalized_name
        if not target_dir.exists() or not target_dir.is_dir():
            raise BusinessRuleError("Skill not found.")
        if not (target_dir / "SKILL.md").exists():
            raise BusinessRuleError("Target directory is not a valid skill.")

        shutil.rmtree(target_dir)
        self._set_disabled_key(
            user_id,
            normalized_scope,
            normalized_name,
            disabled=False,
        )
        logger.info("Skill deleted: {}", target_dir)
        return SkillDeleteResponse(
            skill_name=normalized_name,
            scope=normalized_scope,
            deleted_path=str(target_dir),
        )

    def set_skill_enabled(
        self,
        *,
        skill_name: str,
        scope: str,
        enabled: bool,
        user_id: str | None = None,
    ) -> SkillRecord:
        normalized_scope = self._normalize_scope(scope)
        normalized_name = self._normalize_skill_name(skill_name)
        target_dir = self._scope_root(user_id, normalized_scope) / normalized_name
        if not target_dir.is_dir() or not (target_dir / "SKILL.md").exists():
            raise BusinessRuleError("Skill not found.")

        self._set_disabled_key(
            user_id,
            normalized_scope,
            normalized_name,
            disabled=not enabled,
        )
        return self._build_skill_record(
            target_dir,
            scope=normalized_scope,
            enabled=enabled,
        )

    def materialize_skills(self, user_id: str | None = None) -> Path:
        """按用户生成只包含已启用技能的有效技能目录。

        Args:
            user_id: 当前用户标识。

        Returns:
            运行时有效技能目录，供各执行后端加载。
        """

        shared_disabled = self._shared_disabled_keys()
        user_disabled = self._user_disabled_keys(user_id)
        entries: dict[str, Path] = {}
        for skill_dir in self._iter_skill_dirs(self.SKILLS_ROOT):
            if self._skill_key(SKILL_SCOPE_SHARED, skill_dir.name) not in shared_disabled:
                entries[skill_dir.name] = skill_dir
        for skill_dir in self._iter_skill_dirs(self._user_skills_root(user_id)):
            if self._skill_key(SKILL_SCOPE_USER, skill_dir.name) not in user_disabled:
                entries[skill_dir.name] = skill_dir

        signature_payload = [
            {
                "name": name,
                "source": str(skill_dir),
                "fingerprint": self._skill_fingerprint(skill_dir),
            }
            for name, skill_dir in sorted(entries.items())
        ]
        signature = json.dumps(signature_payload, ensure_ascii=False)

        runtime_root = self.RUNTIME_ROOT / skill_user_key(user_id)
        skills_dir = runtime_root / "skills"
        signature_path = runtime_root / "signature.json"
        if skills_dir.is_dir() and self._read_signature(signature_path) == signature:
            return skills_dir

        with self._lock:
            if skills_dir.is_dir() and self._read_signature(signature_path) == signature:
                return skills_dir
            if skills_dir.exists():
                shutil.rmtree(skills_dir, ignore_errors=True)
            skills_dir.mkdir(parents=True, exist_ok=True)
            for name, skill_dir in sorted(entries.items()):
                shutil.copytree(skill_dir, skills_dir / name)
            signature_path.write_text(signature, encoding="utf-8")
        logger.info(
            "技能已物化到运行时目录：用户 {}，启用 {} 个",
            skill_user_key(user_id),
            len(entries),
        )
        return skills_dir

    def _normalize_scope(self, scope: str | None) -> str:
        normalized = (scope or SKILL_SCOPE_USER).strip().lower()
        if normalized not in {SKILL_SCOPE_USER, SKILL_SCOPE_SHARED}:
            raise BusinessRuleError("Invalid skill scope.")
        return normalized

    def _scope_root(self, user_id: str | None, scope: str) -> Path:
        if scope == SKILL_SCOPE_SHARED:
            return self.SKILLS_ROOT
        return self._user_skills_root(user_id)

    def _user_root(self, user_id: str | None) -> Path:
        return self.USER_SKILLS_ROOT / skill_user_key(user_id)

    def _user_skills_root(self, user_id: str | None) -> Path:
        return self._user_root(user_id) / "skills"

    def _skill_key(self, scope: str, skill_name: str) -> str:
        return f"{scope}:{skill_name}"

    def _preferences_path(self, user_id: str | None) -> Path:
        return self._user_root(user_id) / "preferences.json"

    def _shared_preferences_path(self) -> Path:
        return self.SKILLS_ROOT / ".preferences.json"

    def _read_signature(self, path: Path) -> str | None:
        try:
            return path.read_text(encoding="utf-8")
        except OSError:
            return None

    def _read_disabled(self, path: Path) -> set[str]:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return set()
        disabled = payload.get("disabled") if isinstance(payload, dict) else None
        if not isinstance(disabled, list):
            return set()
        return {str(item) for item in disabled}

    def _write_disabled(self, path: Path, disabled: set[str]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps({"disabled": sorted(disabled)}, ensure_ascii=False),
            encoding="utf-8",
        )
        temporary.replace(path)

    def _user_disabled_keys(self, user_id: str | None) -> set[str]:
        return self._read_disabled(self._preferences_path(user_id))

    def _shared_disabled_keys(self) -> set[str]:
        return self._read_disabled(self._shared_preferences_path())

    def _set_disabled_key(
        self,
        user_id: str | None,
        scope: str,
        skill_name: str,
        *,
        disabled: bool,
    ) -> None:
        key = self._skill_key(scope, skill_name)
        with self._lock:
            if scope == SKILL_SCOPE_SHARED:
                path = self._shared_preferences_path()
                disabled_keys = self._shared_disabled_keys()
            else:
                path = self._preferences_path(user_id)
                disabled_keys = self._user_disabled_keys(user_id)
            if disabled:
                disabled_keys.add(key)
            else:
                disabled_keys.discard(key)
            self._write_disabled(path, disabled_keys)

    def _skill_fingerprint(self, skill_dir: Path) -> list[int]:
        files = [path for path in skill_dir.rglob("*") if path.is_file()]
        return [
            len(files),
            max((path.stat().st_mtime_ns for path in files), default=0),
        ]

    def _iter_skill_dirs(self, root: Path | None = None) -> list[Path]:
        target_root = root or self.SKILLS_ROOT
        if not target_root.exists():
            return []
        return [
            path
            for path in target_root.iterdir()
            if path.is_dir() and (path / "SKILL.md").exists()
        ]

    def _build_skill_record(
        self,
        skill_dir: Path,
        *,
        scope: str,
        enabled: bool,
    ) -> SkillRecord:
        skill_md = skill_dir / "SKILL.md"
        stat = skill_dir.stat()
        description = self._extract_description(skill_md)
        file_count = sum(1 for path in skill_dir.rglob("*") if path.is_file())
        return SkillRecord(
            skill_name=skill_dir.name,
            scope=scope,
            path=str(skill_dir),
            description=description,
            file_count=file_count,
            enabled=enabled,
            created_at=datetime.fromtimestamp(stat.st_ctime).isoformat(),
            updated_at=datetime.fromtimestamp(stat.st_mtime).isoformat(),
        )

    def _extract_description(self, skill_md: Path) -> str:
        try:
            text = skill_md.read_text(encoding="utf-8")
        except Exception:
            return ""

        for line in text.splitlines():
            normalized = line.strip()
            if not normalized or normalized.startswith("#"):
                continue
            return normalized[:240]
        return ""

    def _load_archive_members(
        self, *, file_name: str, data: bytes
    ) -> tuple[list[tuple[Path, bytes]], str]:
        try:
            archive = ZipFile(io.BytesIO(data))
        except Exception as exc:
            raise BusinessRuleError("Invalid zip archive.") from exc

        with archive:
            file_infos = [
                info
                for info in archive.infolist()
                if not info.is_dir() and not info.filename.startswith("__MACOSX/")
            ]
            if not file_infos:
                raise BusinessRuleError("Zip archive does not contain any files.")

            member_paths = [self._validate_archive_path(info.filename) for info in file_infos]
            top_levels = {path.parts[0] for path in member_paths if path.parts}
            has_single_root = len(top_levels) == 1 and all(
                len(path.parts) > 1 for path in member_paths
            )

            if has_single_root:
                archive_root = next(iter(top_levels))
                relative_paths = [Path(*path.parts[1:]) for path in member_paths]
                skill_name = self._normalize_skill_name(archive_root)
            else:
                relative_paths = [Path(*path.parts) for path in member_paths]
                skill_name = self._normalize_skill_name(Path(file_name).stem)

            if not any(path == Path("SKILL.md") for path in relative_paths):
                raise BusinessRuleError("The zip root must contain SKILL.md.")

            members: list[tuple[Path, bytes]] = []
            for info, relative_path in zip(file_infos, relative_paths, strict=True):
                if not relative_path.parts:
                    continue
                members.append((relative_path, archive.read(info)))

        return members, skill_name

    def _validate_archive_path(self, raw_path: str) -> PurePosixPath:
        path = PurePosixPath(raw_path)
        if path.is_absolute():
            raise BusinessRuleError("Zip archive contains an absolute path, which is not allowed.")
        if any(part in {"", ".", ".."} for part in path.parts):
            raise BusinessRuleError("Zip archive contains an invalid path.")
        return path

    def _normalize_skill_name(self, skill_name: str) -> str:
        normalized = skill_name.strip().strip("/\\")
        if not normalized:
            raise BusinessRuleError("Skill name cannot be empty.")
        if normalized in {".", ".."}:
            raise BusinessRuleError("Invalid skill name.")
        normalized = re.sub(r"[\\/]+", "-", normalized)
        return normalized


skill_manager = SkillManager()
