from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.care_logs import owned_alert, owned_tank
from app.api.deps import current_user
from app.database import get_db
from app.models import User
from app.schemas import UTCResponse
from app.services.insights import build_insights, explain_incident


router = APIRouter(prefix="/api/v1/tanks", tags=["insights"])


class ForecastResponse(UTCResponse):
    limit: float
    direction: Literal["up", "down"]
    at: datetime
    earliest_at: datetime
    latest_at: datetime


class UsualResponse(BaseModel):
    """What this tank normally shows at this time of day. Levels are null while still learning."""
    ready: bool
    days: int
    days_needed: int
    expected: float | None
    low: float | None
    high: float | None
    direction: Literal["up", "down"] | None


class MetricInsight(BaseModel):
    current: float | None
    trend: Literal["up", "down", "stable", "unknown"]
    slope_per_hour: float | None
    outside: bool
    outside: bool
    reliable: bool
    issues: list[str]
    summary: str
    forecast: ForecastResponse | None
    usual: UsualResponse | None


class EventInsight(UTCResponse):
    at: datetime
    kind: Literal["multi", "single"]
    text: str


class Advice(BaseModel):
    metric: str
    cause: str
    evidence: str
    check: str


class InsightsResponse(UTCResponse):
    at: datetime | None
    connection: Literal["live", "stale", "offline"]
    level: Literal["ok", "watch", "act", "unknown"]
    headline: str
    focus: Literal["temperature", "ph", "clarity"] | None
    alert_id: int | None
    connection: Literal["live", "stale", "offline"]
    focus: str | None
    alert_id: int | None
    coverage_pct: int
    metrics: dict[str, MetricInsight]
    events: list[EventInsight]
    advice: list[Advice]


@router.get("/{tank_id}/insights", response_model=InsightsResponse)
def tank_insights(tank_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return build_insights(db, owned_tank(db, user, tank_id))


@router.get("/{tank_id}/alerts/{alert_id}/advice", response_model=list[Advice])
def incident_advice(tank_id: int, alert_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    tank = owned_tank(db, user, tank_id)
    return explain_incident(db, tank, owned_alert(db, tank, alert_id))
