"""智能体全局配置接口的数据模型。"""

from typing import Literal

from pydantic import BaseModel, Field


BackendType = Literal["local_shell", "store", "opensandbox", "cube_sandbox"]
AgentRuntimeMode = Literal["standard", "deep"]


class AgentConfigResponse(BaseModel):
    """全局智能体配置响应。"""

    backend_type: BackendType
    runtime_mode: AgentRuntimeMode
    revision: int


class AgentConfigUpdateRequest(BaseModel):
    """管理员更新全局智能体配置的请求。"""

    backend_type: BackendType
    runtime_mode: AgentRuntimeMode
    expected_revision: int = Field(ge=1)