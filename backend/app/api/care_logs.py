from datetime import datetime, timezone
from typing import Literal, Annotated
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import AwareDatetime, Field, BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database import get_db
from app.api.deps import current_user
from app.models import CareLog, Tank, Alert, User
from app.schemas import UTCResponse, AlertResponse
from app.domain.incidents import metric_for
from app.services.sensor_errors import utc

router=APIRouter(prefix="/api/v1",tags=["care"])
Action=Literal['water_change','heater_adjust','clean_probe','recalibrate','feeding_change','filter_clean','other']
class CareCreate(BaseModel):
    action: Action
    note: str | None = Field(default=None,max_length=500)
    performed_at: AwareDatetime
    alert_id: int | None = None
class CareResponse(UTCResponse):
    model_config={"from_attributes":True}
    id:int
    tank_id:int
    alert_id:int|None
    action:str
    note:str|None
    performed_at:datetime
    created_at:datetime
class IncidentResponse(AlertResponse):
    metric: str|None
    care_logs:list[CareResponse]
    seconds_to_acknowledge:float|None
    seconds_to_recovery:float|None
    seconds_action_to_recovery:float|None

def owned_tank(db,user,tank_id):
    tank=db.get(Tank,tank_id)
    if tank is None or tank.owner_id!=user.id:raise HTTPException(404,"Không tìm thấy bể")
    return tank

def owned_alert(db,tank,alert_id):
    alert=db.get(Alert,alert_id)
    if alert is None or alert.device_id!=tank.device_id:raise HTTPException(404,"Không tìm thấy sự cố của bể")
    return alert

@router.get('/tanks/{tank_id}/care-logs',response_model=list[CareResponse])
def list_care(tank_id:int,alert_id:int|None=None,limit:Annotated[int,Query(ge=1,le=200)]=50,
              before:Annotated[int|None,Query(ge=1)]=None,user:User=Depends(current_user),db:Session=Depends(get_db)):
    tank=owned_tank(db,user,tank_id)
    stmt=select(CareLog).where(CareLog.tank_id==tank_id,CareLog.owner_id==user.id)
    if alert_id is not None:
        owned_alert(db,tank,alert_id);stmt=stmt.where(CareLog.alert_id==alert_id)
    if before is not None:stmt=stmt.where(CareLog.id<before)
    return list(db.scalars(stmt.order_by(CareLog.id.desc()).limit(limit)))

@router.post('/tanks/{tank_id}/care-logs',response_model=CareResponse,status_code=201)
def create_care(tank_id:int,body:CareCreate,user:User=Depends(current_user),db:Session=Depends(get_db)):
    tank=owned_tank(db,user,tank_id);now=datetime.now(timezone.utc)
    if body.performed_at>now:raise HTTPException(422,"Thời điểm thực hiện không được ở tương lai")
    if body.alert_id is not None:
        alert=owned_alert(db,tank,body.alert_id)
        # The web form sends whole minutes.
        if body.performed_at.replace(second=0,microsecond=0)<utc(alert.started_at).replace(second=0,microsecond=0):raise HTTPException(422,"Việc xử lý phải sau khi sự cố bắt đầu")
        if alert.acknowledged_at is None:alert.acknowledged_at=now
    row=CareLog(owner_id=user.id,tank_id=tank_id,**body.model_dump())
    row.note=(row.note or '').strip() or None
    db.add(row);db.commit();db.refresh(row);return row

@router.delete('/tanks/{tank_id}/care-logs/{log_id}',status_code=204)
def delete_care(tank_id:int,log_id:int,user:User=Depends(current_user),db:Session=Depends(get_db)):
    owned_tank(db,user,tank_id);row=db.get(CareLog,log_id)
    if row is None or row.owner_id!=user.id or row.tank_id!=tank_id:raise HTTPException(404,"Không tìm thấy nhật ký")
    db.delete(row);db.commit();return Response(status_code=204)

@router.get('/devices/{device_id}/alerts/{alert_id}',response_model=IncidentResponse)
def incident_detail(device_id:str,alert_id:int,user:User=Depends(current_user),db:Session=Depends(get_db)):
    tank=db.scalar(select(Tank).where(Tank.device_id==device_id,Tank.owner_id==user.id))
    if tank is None:raise HTTPException(404,"Không tìm thấy bể")
    alert=owned_alert(db,tank,alert_id)
    logs=list(db.scalars(select(CareLog).where(CareLog.tank_id==tank.id,CareLog.owner_id==user.id,CareLog.alert_id==alert.id).order_by(CareLog.performed_at,CareLog.id)))
    def seconds(end,start):return (utc(end)-utc(start)).total_seconds() if end and start else None
    # A log after recovery cannot be credited as the intervention that preceded recovery.
    actions=[r.performed_at for r in logs if alert.ended_at is None or utc(r.performed_at)<=utc(alert.ended_at)]
    return IncidentResponse(**AlertResponse.model_validate(alert).model_dump(),metric=metric_for(alert.alert_type),
        care_logs=[CareResponse.model_validate(r) for r in logs],
        seconds_to_acknowledge=seconds(alert.acknowledged_at,alert.detected_at or alert.started_at),
        seconds_to_recovery=seconds(alert.ended_at,alert.started_at),
        seconds_action_to_recovery=seconds(alert.ended_at,actions[0] if actions else None))
