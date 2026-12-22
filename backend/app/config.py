from functools import lru_cache
from typing import Literal

from app.domain.alert_policy import DEFAULT, SAMPLE_SECONDS
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Aquarium Monitoring API"
    app_version: str = "0.2.0"
    database_url: str = Field(
        default="postgresql+psycopg://flood_app:change-me-for-local-development@localhost:5432/flood_monitoring"
    )
    mqtt_host: str = "localhost"
    mqtt_port: int = 1884
    mqtt_client_id: str = "aquarium-monitoring-backend"
    mqtt_username: str | None = None
    mqtt_password: str | None = None
    # Ký cookie phiên và sinh mã ghép nối. Bắt buộc đổi khi triển khai thật.
    secret_key: str = "dev-only-change-me"
    push_contact: str = "https://app.dreamer02.id.vn"
    # Để trống token thì tắt toàn bộ thông báo Telegram.
    telegram_bot_token: str = ""
    telegram_bot_username: str = ""
    app_public_url: str = "https://app.dreamer02.id.vn"
    notify_offline_delay_seconds: float = Field(default=300, ge=0, allow_inf_nan=False)
    early_warning_enabled: bool = True
    session_days: int = 14
    cookie_secure: bool = False
    # Đăng ký tài khoản: "open" (ai cũng đăng ký được), "device" (phải nhập mã thiết bị + mã ghép nối
    # trên nhãn ESP32; tạo tài khoản và bể cùng lúc) hoặc "closed" (quản trị tạo bằng app.cli create-user).
    registration_mode: Literal["open", "device", "closed"] = "open"

    alert_confirm_seconds: float = Field(default=DEFAULT.confirm_s, ge=0, allow_inf_nan=False)
    alert_clear_seconds: float = Field(default=DEFAULT.clear_s, ge=0, allow_inf_nan=False)
    alert_sample_seconds: float = Field(default=SAMPLE_SECONDS, gt=0, allow_inf_nan=False)
    alert_temperature_hysteresis: float = Field(default=DEFAULT.hysteresis["temperature"], ge=0, allow_inf_nan=False)
    alert_ph_hysteresis: float = Field(default=DEFAULT.hysteresis["ph"], ge=0, allow_inf_nan=False)
    alert_turbidity_hysteresis: float = Field(default=DEFAULT.hysteresis["turbidity"], ge=0, allow_inf_nan=False)

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
