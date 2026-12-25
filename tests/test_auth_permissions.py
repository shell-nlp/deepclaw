from io import BytesIO
from zipfile import ZipFile

from fastapi import FastAPI
from fastapi.testclient import TestClient

from deepclaw.web_backend.knowledge_bases.router import (
    router as knowledge_bases_router,
)
from deepclaw.web_backend.skills.router import router as skills_router


def build_skill_zip() -> bytes:
    """构造用于测试上传路由的最小技能包。

    Args:
        无。

    Returns:
        bytes: zip 文件内容。
    """
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("demo/SKILL.md", "# demo")
    return buffer.getvalue()


def test_anonymous_cannot_upload_skill_or_create_kb():
    """验证未登录请求无法上传技能包或创建知识库。"""
    app = FastAPI()
    app.include_router(skills_router)
    app.include_router(knowledge_bases_router)
    client = TestClient(app, raise_server_exceptions=False)

    skill = client.post(
        "/api/agent/skills/upload",
        files={"file": ("skill.zip", build_skill_zip(), "application/zip")},
    )
    kb = client.post(
        "/api/rag/knowledge-bases/create",
        json={"user_id": "guest", "name": "demo", "description": ""},
    )

    assert skill.status_code == 401
    assert kb.status_code == 401
