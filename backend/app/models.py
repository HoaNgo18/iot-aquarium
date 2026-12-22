from __future__ import annotations

from datetime import date, datetime
from secrets import token_urlsafe

from sqlalchemy import JSON, BigInteger, CheckConstraint, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, false, func, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Device(Base):
    __tablename__ = "devices"
    __table_args__ = (
        CheckConstraint("connectivity IN ('online', 'offline')", name="ck_devices_connectivity"),
        CheckConstraint("sensor_status IN ('normal', 'error')", name="ck_devices_sensor_status"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    connectivity: Mapped[str] = mapped_column(String(16), default="offline", nullable=False)
    sensor_status: Mapped[str] = mapped_column(String(16), default="normal", nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    telemetry: Mapped[list[Telemetry]] = relationship(back_populates="device")
    threshold: Mapped[Threshold | None] = relationship(back_populates="device")


class Telemetry(Base):
    __tablename__ = "aquarium_telemetry"
    __table_args__ = (
        UniqueConstraint(
            "device_id", "sequence", "measured_at", name="uq_aquarium_telemetry_sample"
        ),
        Index("ix_aquarium_telemetry_device_measured", "device_id", "measured_at"),
        CheckConstraint("sensor_status IN ('normal', 'error')", name="ck_telemetry_sensor_status"),
        CheckConstraint("temperature_c IS NULL OR temperature_c BETWEEN -55 AND 125", name="ck_aquarium_temperature"),
        CheckConstraint("ph IS NULL OR ph BETWEEN 0 AND 14", name="ck_aquarium_ph"),
        CheckConstraint("turbidity_pct IS NULL OR turbidity_pct BETWEEN 0 AND 100", name="ck_aquarium_turbidity"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    temperature_c: Mapped[float | None] = mapped_column(Float)
    ph: Mapped[float | None] = mapped_column(Float)
    ph_mv: Mapped[float | None] = mapped_column(Float)
    turbidity_pct: Mapped[float | None] = mapped_column(Float)
    turbidity_mv: Mapped[float | None] = mapped_column(Float)
    turbidity_reference_mv: Mapped[float | None] = mapped_column(Float)
    clarity_mv: Mapped[float | None] = mapped_column(Float)
    clarity_pct: Mapped[float | None] = mapped_column(Float)
    clarity_state: Mapped[str | None] = mapped_column(String(16))
    clarity_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    clarity_baseline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    signal_strength_dbm: Mapped[int] = mapped_column(Integer, nullable=False)
    sensor_status: Mapped[str] = mapped_column(String(16), nullable=False)
    settings_revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)

    device: Mapped[Device] = relationship(back_populates="telemetry")


class ClarityBaseline(Base):
    __tablename__ = "clarity_baselines"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), index=True)
    reference_mv: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    water_changed: Mapped[bool] = mapped_column(default=False)


class DeviceSettings(Base):
    __tablename__ = "device_settings"
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    clarity_revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    values: Mapped[dict] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SettingsChange(Base):
    __tablename__ = "settings_changes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), index=True)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    before: Mapped[dict] = mapped_column(JSON, nullable=False)
    after: Mapped[dict] = mapped_column(JSON, nullable=False)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    baseline_id: Mapped[int | None] = mapped_column(ForeignKey("clarity_baselines.id"), unique=True)


class SensorHealthState(Base):
    __tablename__ = "sensor_health_states"
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), primary_key=True)
    sensor: Mapped[str] = mapped_column(String(16), primary_key=True)
    last_sample_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    missing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AlertCondition(Base):
    __tablename__ = "alert_conditions"
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), primary_key=True)
    alert_type: Mapped[str] = mapped_column(String(32), primary_key=True)
    pending_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    clearing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_sample_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Threshold(Base):
    __tablename__ = "aquarium_thresholds"
    __table_args__ = (
        CheckConstraint("-55 <= temperature_min_c AND temperature_min_c < temperature_max_c AND temperature_max_c <= 125", name="ck_aquarium_temp_range"),
        CheckConstraint("0 <= ph_min AND ph_min < ph_max AND ph_max <= 14", name="ck_aquarium_ph_range"),
        CheckConstraint("0 <= turbidity_warning_pct AND turbidity_warning_pct < turbidity_critical_pct AND turbidity_critical_pct <= 100", name="ck_aquarium_turbidity_range"),
    )

    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), primary_key=True)
    temperature_min_c: Mapped[float] = mapped_column(Float, default=22.0, nullable=False)
    temperature_max_c: Mapped[float] = mapped_column(Float, default=30.0, nullable=False)
    ph_min: Mapped[float] = mapped_column(Float, default=6.5, nullable=False)
    ph_max: Mapped[float] = mapped_column(Float, default=8.5, nullable=False)
    turbidity_warning_pct: Mapped[float] = mapped_column(Float, default=60.0, nullable=False)
    turbidity_critical_pct: Mapped[float] = mapped_column(Float, default=80.0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    device: Mapped[Device] = relationship(back_populates="threshold")


class Alert(Base):
    __tablename__ = "aquarium_alerts"
    __table_args__ = (
        CheckConstraint("severity IN ('warning', 'critical')", name="ck_alerts_severity"),
        Index("ix_aquarium_alerts_device_started", "device_id", "started_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), nullable=False)
    alert_type: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    message: Mapped[str] = mapped_column(String(255), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    threshold_low: Mapped[float | None] = mapped_column(Float)
    threshold_high: Mapped[float | None] = mapped_column(Float)
    value_at_start: Mapped[float | None] = mapped_column(Float)
    peak_value: Mapped[float | None] = mapped_column(Float)
    detected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(64), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    session_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    avatar: Mapped[str | None] = mapped_column(Text, deferred=True)  # Loaded only when a profile is returned.
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    tanks: Mapped[list[Tank]] = relationship(back_populates="owner", cascade="all, delete-orphan")


class Tank(Base):
    __tablename__ = "tanks"
    __table_args__ = (CheckConstraint("volume_l IS NULL OR volume_l > 0", name="ck_tanks_volume"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    # Một thiết bị chỉ thuộc một bể của một người tại một thời điểm.
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    volume_l: Mapped[float | None] = mapped_column(Float)
    species: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    owner: Mapped[User] = relationship(back_populates="tanks")


class Reminder(Base):
    __tablename__ = "reminders"
    __table_args__ = (
        CheckConstraint("repeat IN ('none', 'daily', 'weekly', 'biweekly', 'monthly')", name="ck_reminders_repeat"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    tank_id: Mapped[int | None] = mapped_column(ForeignKey("tanks.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
    repeat: Mapped[str] = mapped_column(String(16), default="none", nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    repeat_day: Mapped[int | None] = mapped_column(Integer)  # Monthly: wanted day; NULL means due_date.day.
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CareLog(Base):
    __tablename__ = "care_logs"
    __table_args__ = (CheckConstraint("action IN ('water_change','heater_adjust','clean_probe','recalibrate','feeding_change','filter_clean','other')", name="ck_care_action"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    tank_id: Mapped[int] = mapped_column(ForeignKey("tanks.id", ondelete="CASCADE"), index=True)
    alert_id: Mapped[int | None] = mapped_column(ForeignKey("aquarium_alerts.id", ondelete="SET NULL"), index=True)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
    performed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PushKey(Base):
    __tablename__ = "push_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_key: Mapped[str] = mapped_column(String(100))
    private_key: Mapped[str] = mapped_column(String(256))


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    browser_token: Mapped[str] = mapped_column(String(64), unique=True, default=token_urlsafe)
    endpoint: Mapped[str] = mapped_column(String(2048), unique=True)
    p256dh: Mapped[str] = mapped_column(String(90))
    auth: Mapped[str] = mapped_column(String(24))
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PushJob(Base):
    __tablename__ = "push_jobs"

    subscription_id: Mapped[int] = mapped_column(ForeignKey("push_subscriptions.id", ondelete="CASCADE"), primary_key=True)
    alert_id: Mapped[int] = mapped_column(ForeignKey("aquarium_alerts.id", ondelete="CASCADE"), primary_key=True)
    tank_id: Mapped[int] = mapped_column(ForeignKey("tanks.id", ondelete="CASCADE"), index=True)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    attempts: Mapped[int] = mapped_column(default=0)


class TelegramLink(Base):
    __tablename__ = "telegram_links"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    chat_id: Mapped[int | None] = mapped_column(BigInteger, index=True)
    link_code: Mapped[str | None] = mapped_column(String(64), unique=True)
    link_code_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notify_forecast: Mapped[bool] = mapped_column(default=True, server_default=true())
    notify_recovery: Mapped[bool] = mapped_column(default=True, server_default=true())
    blocked: Mapped[bool] = mapped_column(default=False, server_default=false())
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TelegramMessage(Base):
    __tablename__ = "telegram_messages"
    __table_args__ = (
        CheckConstraint("kind IN ('opened', 'worse', 'closed')", name="ck_telegram_kind"),
        CheckConstraint("status IN ('pending', 'sent', 'skipped', 'failed')", name="ck_telegram_status"),
        Index("ix_telegram_messages_status_due", "status", "due_at"),
    )

    alert_id: Mapped[int] = mapped_column(ForeignKey("aquarium_alerts.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(8), primary_key=True)
    status: Mapped[str] = mapped_column(String(8), default="pending")
    attempts: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    value: Mapped[float | None] = mapped_column(Float)  # Reading told in a "worse" message
