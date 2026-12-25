from pydantic_settings import BaseSettings, SettingsConfigDict


class WeComSettings(BaseSettings):
    """企业微信智能机器人通道的全局默认值，具体凭据仍由用户 binding 提供。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
    )

    WECOM_WS_URL: str = "wss://openws.work.weixin.qq.com"
    WECOM_DEFAULT_STREAMING: bool = True
    WECOM_HEARTBEAT_INTERVAL_SECONDS: float = 30.0
    WECOM_REPLY_ACK_TIMEOUT_SECONDS: float = 5.0
    WECOM_CONNECT_TIMEOUT_SECONDS: float = 15.0


def get_wecom_settings() -> WeComSettings:
    return WeComSettings()


wecom_settings = get_wecom_settings()
