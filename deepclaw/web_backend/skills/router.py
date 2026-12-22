from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from deepclaw.web_backend.auth.dependencies import CurrentActor, get_current_actor
from deepclaw.web_backend.auth.rbac import require_permission
from deepclaw.web_backend.skills.schemas import (
    SkillDeleteRequest,
    SkillListRequest,
    SkillToggleRequest,
)
from deepclaw.web_backend.skills.service import (
    SKILL_SCOPE_SHARED,
    SkillDeleteResponse,
    SkillListResponse,
    SkillRecord,
    SkillUploadResponse,
    skill_manager,
)


router = APIRouter(prefix="/api/agent", tags=["agent-skills"])


def _require_shared_management(actor: CurrentActor, scope: str) -> None:
    """校验共用技能仅管理员可管理。

    Args:
        actor: 当前操作者。
        scope: 目标技能作用域。
    """

    if (scope or "").strip().lower() == SKILL_SCOPE_SHARED and actor.role != "admin":
        raise HTTPException(status_code=403, detail="只有管理员可以管理共用技能。")


@router.post("/skills/list", response_model=SkillListResponse, summary="查询技能列表", description="返回当前用户可见的个人技能与共用技能。")
async def list_skills(
    request: SkillListRequest,
    actor: CurrentActor = Depends(get_current_actor),
    _permission: CurrentActor = Depends(require_permission("/api/agent/*", "read", allow_guest=True)),
):
    """查询技能包列表。"""
    return await skill_manager.list_skills(user_id=actor.user_id, search=request.search)


@router.post("/skills/upload", response_model=SkillUploadResponse, summary="上传技能", description="上传技能包文件并保存到当前用户目录；管理员可指定保存为共用技能。")
async def upload_skill(
    file: UploadFile = File(..., description="Skill zip package"),
    scope: str = Form("user", description="Skill scope: user or shared"),
    actor: CurrentActor = Depends(get_current_actor),
    _permission: CurrentActor = Depends(require_permission("/api/agent/*", "write", allow_guest=True)),
):
    """上传技能包压缩文件。"""
    _require_shared_management(actor, scope)
    data = await file.read()
    await file.close()
    return await skill_manager.upload_skill_zip(
        file_name=file.filename or "skill.zip",
        data=data,
        user_id=actor.user_id,
        scope=scope,
    )


@router.post("/skills/delete", response_model=SkillDeleteResponse, summary="删除技能", description="删除指定技能包及其关联文件；共用技能仅管理员可删除。")
async def delete_skill(
    request: SkillDeleteRequest,
    actor: CurrentActor = Depends(get_current_actor),
    _permission: CurrentActor = Depends(require_permission("/api/agent/*", "write", allow_guest=True)),
):
    """删除指定技能包。"""
    _require_shared_management(actor, request.scope)
    return await skill_manager.delete_skill(
        skill_name=request.skill_name,
        user_id=actor.user_id,
        scope=request.scope,
    )


@router.post("/skills/toggle", response_model=SkillRecord, summary="启用或停用技能", description="启用或停用指定技能；个人技能仅影响当前用户，共用技能仅管理员可操作且对所有用户生效。")
async def toggle_skill(
    request: SkillToggleRequest,
    actor: CurrentActor = Depends(get_current_actor),
    _permission: CurrentActor = Depends(require_permission("/api/agent/*", "write", allow_guest=True)),
):
    """切换技能的启用状态；共用技能仅管理员可操作且对所有用户生效。"""
    _require_shared_management(actor, request.scope)
    return await skill_manager.set_skill_enabled(
        skill_name=request.skill_name,
        scope=request.scope,
        enabled=request.enabled,
        user_id=actor.user_id,
    )
