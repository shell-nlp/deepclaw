from pydantic import BaseModel, Field, field_validator

from deepclaw.web_backend.channels.wecom.settings import wecom_settings


class WeComBindingRequest(BaseModel):
    """企业微信智能机器人绑定创建请求。"""

    owner_user_id: str | None = None
    display_name: str | None = None
    bot_id: str = Field(min_length=1)
    secret: str = Field(min_length=1)
    streaming: bool = wecom_settings.WECOM_DEFAULT_STREAMING

    @field_validator("bot_id", "secret")
    @classmethod
    def _strip_required_value(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("不能为空")
        return stripped
