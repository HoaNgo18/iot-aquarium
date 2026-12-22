from datetime import datetime, timedelta
from typing import Annotated

from pydantic import AwareDatetime
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import select, or_, cast, func, Integer

from app.database import get_db
from app.domain.clock import latest_believable
from app.models import Telemetry
from app.repositories.telemetry import get_history, get_latest
from app.schemas import TelemetryResponse


router = APIRouter(prefix="/api/v1/devices", tags=["telemetry"])


@router.get("/{device_id}/telemetry/last-valid", response_model=dict[str, TelemetryResponse | None])
def last_valid_telemetry(device_id: str, db: Session = Depends(get_db)):
    # Independent of the selected chart range and of later invalid samples.
    conditions = {"temperature": Telemetry.temperature_c.is_not(None),
                  "ph": or_(Telemetry.ph.is_not(None), Telemetry.ph_mv.is_not(None)),
                  "clarity": Telemetry.clarity_pct.is_not(None)}
    return {key: db.scalar(select(Telemetry).where(Telemetry.device_id == device_id, condition,
                                                   Telemetry.measured_at <= latest_believable())
                          .order_by(Telemetry.measured_at.desc(), Telemetry.id.desc()).limit(1))
            for key, condition in conditions.items()}


@router.get("/{device_id}/telemetry/latest", response_model=TelemetryResponse)
def latest_telemetry(device_id: str, db: Session = Depends(get_db)) -> Telemetry:
    row = get_latest(db, device_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Thiết bị chưa có telemetry")
    return row


@router.get("/{device_id}/telemetry", response_model=list[TelemetryResponse])
def telemetry_history(
    device_id: str,
    from_time: Annotated[datetime | None, Query(alias="from")] = None,
    to_time: Annotated[datetime | None, Query(alias="to")] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    db: Session = Depends(get_db),
) -> list[Telemetry]:
    return get_history(db, device_id, from_time, to_time, limit)


@router.get("/{device_id}/telemetry/range", response_model=list[TelemetryResponse])
def incident_range(device_id:str, from_time:Annotated[AwareDatetime,Query(alias="from")],
                   to_time:Annotated[AwareDatetime,Query(alias="to")],db:Session=Depends(get_db)):
    if from_time>=to_time or to_time-from_time>timedelta(days=7):
        raise HTTPException(422,"Chọn khoảng thời gian hợp lệ, tối đa 7 ngày")
    seconds=max(1,int((to_time-from_time).total_seconds()/480))
    epoch=(cast(func.strftime('%s',Telemetry.measured_at),Integer) if db.bind.dialect.name=='sqlite' else func.extract('epoch',Telemetry.measured_at))
    ranked=select(Telemetry.id.label('id'),func.row_number().over(partition_by=func.floor(epoch/seconds),
        order_by=(Telemetry.measured_at.desc(),Telemetry.id.desc())).label('rank')).where(
        Telemetry.device_id==device_id,Telemetry.measured_at>=from_time,Telemetry.measured_at<=to_time).subquery()
    return list(db.scalars(select(Telemetry).join(ranked,Telemetry.id==ranked.c.id).where(ranked.c.rank==1).order_by(Telemetry.measured_at)))
