from datetime import datetime,timedelta,timezone
from pathlib import Path
import importlib.util
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,select,text,inspect
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.main import create_app
from app.database import Base,get_db
from app.api.deps import current_user
from app.models import User,Device,Tank,Alert,Telemetry,CareLog,Threshold
from app.domain.incidents import category,excursion
from app.schemas import TelemetryPayload
from app.services.alert_service import evaluate_telemetry_alerts
from app.repositories.telemetry import add_telemetry
from app.config import Settings
from unittest.mock import patch

NOW=datetime.now(timezone.utc)-timedelta(hours=2)
@pytest.fixture
def api():
 engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool);Base.metadata.create_all(engine);sessions=sessionmaker(engine,expire_on_commit=False)
 with sessions() as s:
  s.add_all([User(id=1,username='alice',display_name='Alice',password_hash='unused'),User(id=2,username='bob',display_name='Bob',password_hash='unused'),Device(id='one'),Device(id='two')]);s.flush()
  s.add_all([Tank(id=1,owner_id=1,device_id='one',name='One'),Tank(id=2,owner_id=2,device_id='two',name='Two')]);s.flush()
  s.add_all([Alert(id=1,device_id='one',alert_type='temperature',severity='warning',message='Hot',started_at=NOW,detected_at=NOW+timedelta(seconds=60)),Alert(id=2,device_id='two',alert_type='offline',severity='warning',message='Offline',started_at=NOW)]);s.commit()
 app=create_app(start_background_services=False)
 def db():
  with sessions() as s:yield s
 def user():
  with sessions() as s:return s.get(User,1)
 app.dependency_overrides[get_db]=db;app.dependency_overrides[current_user]=user
 with TestClient(app) as client:yield client,sessions
 engine.dispose()

def test_categories():
 assert [category(x) for x in ['temperature','ph','turbidity','clarity']]==['water']*4
 assert category('sensor_error_ph')==category('sensor_error')=='sensor'
 assert category('offline')=='connectivity'

def test_care_crud_detail_and_ownership(api):
 client,sessions=api
 assert client.get('/api/v1/devices/two/alerts/2').status_code==404
 assert client.get('/api/v1/devices/one/alerts/2').status_code==404
 assert client.get('/api/v1/tanks/2/care-logs').status_code==404
 body={'action':'heater_adjust','performed_at':(NOW+timedelta(minutes=5)).isoformat(),'note':'Đã giảm sưởi','alert_id':1}
 assert client.post('/api/v1/tanks/1/care-logs',json={**body,'alert_id':2}).status_code==404
 assert client.post('/api/v1/tanks/2/care-logs',json=body).status_code==404
 assert client.post('/api/v1/tanks/1/care-logs',json={**body,'action':'invalid'}).status_code==422
 assert client.post('/api/v1/tanks/1/care-logs',json={**body,'note':'a'*501}).status_code==422
 assert client.post('/api/v1/tanks/1/care-logs',json={**body,'performed_at':datetime.now(timezone.utc).replace(year=2099).isoformat()}).status_code==422
 created=client.post('/api/v1/tanks/1/care-logs',json=body);assert created.status_code==201
 a=client.get('/api/v1/devices/one/alerts/1').json();assert a['acknowledged_at'] and not a['ended_at'];assert a['category']=='water' and a['metric']=='temperature_c';assert len(a['care_logs'])==1
 with sessions() as s:a=s.get(Alert,1);a.ended_at=NOW+timedelta(minutes=20);s.commit()
 a=client.get('/api/v1/devices/one/alerts/1').json();assert a['seconds_to_recovery']==1200 and a['seconds_action_to_recovery']==900
 assert client.get('/api/v1/tanks/1/care-logs?alert_id=2').status_code==404
 assert client.delete(f"/api/v1/tanks/2/care-logs/{created.json()['id']}").status_code==404
 assert client.delete(f"/api/v1/tanks/1/care-logs/{created.json()['id']}").status_code==204
 assert client.get('/api/v1/tanks/1/care-logs').json()==[]

def test_range_and_history(api):
 client,sessions=api
 with sessions() as s:
  for i in range(1000):s.add(Telemetry(device_id='one',sequence=i+1,measured_at=NOW+timedelta(seconds=i*5),temperature_c=27,ph=7,turbidity_pct=20,signal_strength_dbm=-50,sensor_status='normal'))
  s.add(Alert(id=3,device_id='one',alert_type='ph',severity='warning',message='Low',started_at=NOW,ended_at=NOW+timedelta(minutes=5)));s.commit()
 params={'from':NOW.isoformat(),'to':(NOW+timedelta(hours=2)).isoformat()}
 result=client.get('/api/v1/devices/one/telemetry/range',params=params);assert result.status_code==200 and 100<len(result.json())<=481
 assert client.get('/api/v1/devices/two/telemetry/range',params=params).status_code==404
 assert client.get('/api/v1/devices/one/telemetry/range',params={**params,'to':(NOW+timedelta(days=8)).isoformat()}).status_code==422
 assert client.get('/api/v1/devices/one/telemetry/range',params={'from':params['to'],'to':params['from']}).status_code==422
 assert [a['id'] for a in client.get('/api/v1/devices/one/alerts?closed_only=true').json()]==[3]
 assert [a['id'] for a in client.get('/api/v1/devices/one/alerts?limit=1&before=3').json()]==[1]

def test_snapshot_captures_pending_start_peak_and_frozen_threshold(api):
 _,sessions=api
 with patch('app.services.alert_service.get_settings',return_value=Settings(_env_file=None)):
  for t in range(0,70,5):
   with sessions() as s:
    p=TelemetryPayload(schema_version=2,device_id='one',timestamp=NOW+timedelta(seconds=t),sequence=t+1,temperature_c=32 if t!=10 else 34,ph=7,turbidity_pct=20,signal_strength_dbm=-50,sensor_status='normal')
    # Remove initial fixture alert to exercise opening by policy.
    if t==0:s.delete(s.get(Alert,1));s.flush()
    row=add_telemetry(s,p);evaluate_telemetry_alerts(s,p,observed_at=p.timestamp,row=row);s.commit()
  with sessions() as s:
   a=s.scalar(select(Alert).where(Alert.device_id=='one'));assert (a.threshold_low,a.threshold_high,a.value_at_start,a.peak_value)==(22,30,32,34)
   threshold=s.get(Threshold,'one');threshold.temperature_max_c=31;s.commit()
  with sessions() as s:
   p.timestamp=NOW+timedelta(seconds=70);p.sequence=71;p.temperature_c=35
   row=add_telemetry(s,p);evaluate_telemetry_alerts(s,p,observed_at=p.timestamp,row=row);s.commit()
   a=s.scalar(select(Alert).where(Alert.device_id=='one'))
   assert a.threshold_high==30 and a.value_at_start==32 and a.peak_value==35


def test_migration_preserves_alerts():
 p=Path(__file__).parents[1]/'alembic/versions/0010_incidents_care_logs.py';spec=importlib.util.spec_from_file_location('m10',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
 e=create_engine('sqlite://')
 with e.begin() as c:
  for stmt in ['CREATE TABLE users(id INTEGER PRIMARY KEY)','CREATE TABLE tanks(id INTEGER PRIMARY KEY)','CREATE TABLE aquarium_alerts(id INTEGER PRIMARY KEY, started_at DATETIME)',"INSERT INTO aquarium_alerts VALUES(1,'2026-01-01')"]:c.execute(text(stmt))
  with Operations.context(MigrationContext.configure(c)):m.upgrade()
  assert c.execute(text('SELECT threshold_low,peak_value FROM aquarium_alerts')).one()==(None,None)
  assert 'care_logs' in inspect(c).get_table_names()
 e.dispose()

def test_care_logged_in_the_minute_the_alert_started(api):
 client,sessions=api
 start=NOW.replace(second=40,microsecond=0)
 with sessions() as s:s.get(Alert,1).started_at=start;s.commit()
 def send(at):return client.post('/api/v1/tanks/1/care-logs',json={'action':'other','performed_at':at.isoformat(),'alert_id':1})
 assert send(start.replace(second=0)).status_code==201  # The form sends whole minutes.
 assert send(start.replace(second=0)-timedelta(seconds=1)).status_code==422
