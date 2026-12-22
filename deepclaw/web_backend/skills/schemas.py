from pydantic import BaseModel, Field


class SkillListRequest(BaseModel):
    search: str = Field("", description="Search text")


class SkillDeleteRequest(BaseModel):
    skill_name: str = Field(..., description="Skill name")
    scope: str = Field("user", description="Skill scope: user or shared")


class SkillToggleRequest(BaseModel):
    skill_name: str = Field(..., description="Skill name")
    scope: str = Field("user", description="Skill scope: user or shared")
    enabled: bool = Field(..., description="Whether the skill is enabled for current user")
