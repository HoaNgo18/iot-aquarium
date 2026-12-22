from dataclasses import replace
from datetime import datetime,timedelta,timezone
import importlib.util
from pathlib import Path
from unittest.mock import patch
import pytest
from sqlalchemy import create_engine,select,text,inspect
from sqlalchemy.orm import sessionmaker
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.domain.alert_policy import AlertPolicy, ConditionState, DEFAULT, IMMEDIATE, SAMPLE_SECONDS, advance
from app.domain.alert_rules import ThresholdValues, evaluate_telemetry
from app.evaluation.alert_replay import (
 Alarm, Incident, Sample, Scenario, THRESHOLDS, evaluate, evaluate_export, read_export, replay, scenarios, score,
)
from app.models import Alert,AlertCondition,Device
from app.database import Base
from app.schemas import AlertResponse,TelemetryPayload
from app.services.alert_service import evaluate_telemetry_alerts
from app.config import Settings

BASE=datetime(2026,1,1,tzinfo=timezone.utc)
def step(state,t,value,policy=DEFAULT,metric="temperature"):
 return advance(state,metric=metric,measured_at=BASE+timedelta(seconds=t),value=value,thresholds=THRESHOLDS,policy=policy)

def test_confirm_backdated_start_and_recovery():
 s=ConditionState()
 for t in range(0,65,5):
  r=step(s,t,32);s=r.state
  assert r.event==("opened" if t==60 else None)
 assert r.occurred_at==BASE and r.detected_at==BASE+timedelta(seconds=60)
 for t in range(65,190,5):r=step(s,t,29.7);s=r.state
 assert r.event=="closed" and r.occurred_at==BASE+timedelta(seconds=65)
 assert r.detected_at==BASE+timedelta(seconds=185)

def test_spike_hysteresis_none_and_gap():
 s=step(ConditionState(),0,32).state
 assert step(s,5,27).state.pending_since is None
 assert step(s,5,None).state.pending_since==BASE
 s=ConditionState(active=True,last_sample_at=BASE)
 r=step(s,5,29.9);assert r.state.active and r.state.clearing_since is None
 s=step(s,5,29.5).state
 assert step(s,10,None).state.clearing_since==BASE+timedelta(seconds=5)
 r=step(s,30,None);assert r.state.active and r.state.clearing_since is None
 assert step(ConditionState(pending_since=BASE,last_sample_at=BASE),20,32).state.pending_since==BASE+timedelta(seconds=20)
 assert step(s,0,27).state==s

def test_none_preserves_active_and_pending_across_regular_samples():
 s=step(ConditionState(),0,32).state
 for t in range(5,60,5):s=step(s,t,None).state
 assert step(s,60,32).event=="opened"
 s=ConditionState(active=True,last_sample_at=BASE)
 for t in range(5,200,5):s=step(s,t,None).state
 assert s.active

@pytest.mark.parametrize('metric,values',[('temperature',[27,31,29.9,22,21,None,27]),('ph',[7,9,8.5,6, None,7]),('turbidity',[20,60,80,59.9,None,20])])
def test_immediate_is_identical_to_old_decisions(metric,values):
 s=ConditionState();active=False
 for t,value in enumerate(values):
  result=step(s,t*5,value,IMMEDIATE,metric);s=result.state
  if value is not None:
   args=dict(temperature_c=None,ph=None,turbidity_pct=None,sensor_status='normal',thresholds=THRESHOLDS)
   args[dict(temperature='temperature_c',ph='ph',turbidity='turbidity_pct')[metric]]=value
   decision=next(d for d in evaluate_telemetry(**args) if d.alert_type==metric);active=decision.active
   assert result.severity==decision.severity
  assert result.state.active==active

def test_replay_default_no_missed_and_fewer_false_sources():
 data=scenarios()
 assert sum(score(s,DEFAULT)['missed'] for s in data)==0
 assert sum(score(s,DEFAULT)['false'] for s in data)<sum(score(s,IMMEDIATE)['false'] for s in data)
 for s in data:
  if s.name in ('probe_failure','offline_normal'):assert not [a for a in replay(s,DEFAULT) if a.source=='water']
 offline=next(s for s in data if s.name=='offline_incident')
 water=[a for a in replay(offline,DEFAULT) if a.source=='water']
 assert len(water)==1 and water[0].closed>=1500
 assert sum(score(s, DEFAULT)['source_correct'] for s in data) > sum(
  score(s, IMMEDIATE)['source_correct'] for s in data
 )

@pytest.mark.parametrize('sample_s', [5, 20])
def test_db_persistence_existing_active_and_api_fallback(sample_s, monkeypatch):
 monkeypatch.setenv('ALERT_SAMPLE_SECONDS', str(sample_s))
 assert Settings(_env_file=None).alert_sample_seconds == sample_s
 engine=create_engine('sqlite://');Base.metadata.create_all(engine);sessions=sessionmaker(engine)
 with patch('app.services.alert_service.get_settings',return_value=Settings(_env_file=None)):
  for t in range(0,61,sample_s):
   with sessions() as db:
    if t==0:db.add(Device(id='test-policy'));db.flush()
    p=TelemetryPayload(schema_version=2,device_id='test-policy',timestamp=BASE+timedelta(seconds=t),sequence=t+1,temperature_c=32,ph=7,turbidity_pct=20,signal_strength_dbm=-50,sensor_status='normal')
    evaluate_telemetry_alerts(db,p,observed_at=BASE+timedelta(days=1));db.commit()
    if t < 60:
     assert db.scalar(select(Alert).where(Alert.alert_type=='temperature')) is None
  with sessions() as db:
   a=db.scalar(select(Alert).where(Alert.alert_type=='temperature'))
   assert a.started_at==BASE.replace(tzinfo=None)
   assert a.detected_at==(BASE+timedelta(seconds=60)).replace(tzinfo=None)
   a.detected_at=None;db.commit()
   response=AlertResponse.model_validate(a);assert response.detected_at==response.started_at
   # After deployment a pre-existing active alert has no condition row.
   c=db.get(AlertCondition,('test-policy','temperature'));db.delete(c);db.commit()
  with sessions() as db:
   p.timestamp=BASE+timedelta(seconds=65);p.temperature_c=27
   evaluate_telemetry_alerts(db,p,observed_at=BASE+timedelta(days=2));db.commit()
   a=db.scalar(select(Alert).where(Alert.alert_type=='temperature'));assert a.ended_at is None
 engine.dispose()

def test_migration_0009_preserves_open_alerts():
 path=Path(__file__).parents[1]/'alembic/versions/0009_alert_policy.py'
 spec=importlib.util.spec_from_file_location('migration9',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
 engine=create_engine('sqlite://')
 with engine.begin() as c:
  c.execute(text('CREATE TABLE devices(id VARCHAR(64) PRIMARY KEY)'))
  c.execute(text('CREATE TABLE aquarium_alerts(id INTEGER PRIMARY KEY, started_at DATETIME, ended_at DATETIME)'))
  c.execute(text("INSERT INTO aquarium_alerts VALUES(1,'2026-01-01',NULL)"))
  with Operations.context(MigrationContext.configure(c)):m.upgrade()
  assert c.execute(text('SELECT ended_at,detected_at FROM aquarium_alerts')).one()==(None,None)
  assert 'alert_conditions' in inspect(c).get_table_names()
 engine.dispose()

def test_severity_updates_while_active_and_hysteresis_blocks_recovery():
 s=step(ConditionState(),0,65,IMMEDIATE,'turbidity').state
 r=step(s,5,90,DEFAULT,'turbidity');assert r.event=='updated' and r.severity=='critical'
 for t in range(10,200,5):r=step(r.state,t,59,DEFAULT,'turbidity')
 assert r.state.active and r.state.clearing_since is None

def test_gap_during_recovery_requires_full_new_clear_period():
 s=ConditionState(active=True,last_sample_at=BASE)
 s=step(s,5,27).state
 r=step(s,200,27);assert r.state.active and r.state.clearing_since==BASE+timedelta(seconds=200)
 for t in range(205,325,5):r=step(r.state,t,27)
 assert r.event=='closed' and r.occurred_at==BASE+timedelta(seconds=200)

def test_replay_is_deterministic_and_cadence_matches_firmware_example():
 assert scenarios()==scenarios()
 assert scenarios() != scenarios(20261126)
 for scenario in scenarios():
  assert len({sample.temperature for sample in scenario.samples}) > 1
  assert all(sample.temperature % 0.0625 == 0 for sample in scenario.samples)
 text=(Path(__file__).parents[2]/'firmware/include/config.example.h').read_text()
 import re
 assert int(re.search(r'SAMPLE_INTERVAL_MS = (\d+)',text).group(1))/1000==SAMPLE_SECONDS


def test_single_seed_summary_and_hysteresis_close_without_reopening():
 rows = evaluate(seeds=1)
 indexed = {(row['policy'], row['scenario']): row for row in rows}
 immediate = indexed['IMMEDIATE', 'recovery_near_threshold']
 default = indexed['DEFAULT', 'recovery_near_threshold']
 no_hysteresis = indexed[f'{DEFAULT.confirm_s:g}s/0', 'recovery_near_threshold']
 assert immediate['flapping_mean'] > 0
 assert default['flapping_mean'] == 0 < no_hysteresis['flapping_mean']
 assert default['recoveries'] == default['recoverable'] == 1
 assert default['recovery_s_sd'] == 0
 assert immediate['source_pct_mean'] == 100


def test_flapping_counts_reopens_through_the_inclusive_post_incident_window():
 scenario = Scenario('labelled', (Sample(900),), (Incident('water', 'temperature', 10, 100),))
 alarms = [
  Alarm('water', 'temperature', 20, 20, 90, 90),
  Alarm('water', 'temperature', 200, 200, 300, 300),
  Alarm('water', 'temperature', 700, 700, 701, 701),
  Alarm('water', 'temperature', 702, 702),
 ]
 with patch('app.evaluation.alert_replay.replay', return_value=alarms):
  result = score(scenario, IMMEDIATE)
  assert result['flapping'] == 2
  assert result['false'] == 3
  assert result['recoveries'] == []
  assert score(Scenario('unlabelled', (Sample(900),)), IMMEDIATE)['flapping'] == 4


def test_replay_dashboard_csv_with_bom_missing_rows_and_wider_cadence(tmp_path):
 from types import SimpleNamespace

 from app.api.export import COLUMNS, build_csv

 empty_row = dict.fromkeys(COLUMNS)
 records = [SimpleNamespace(**(empty_row | {
  'measured_at': BASE + timedelta(seconds=t), 'received_at': BASE + timedelta(seconds=t),
  'sequence': index, 'temperature_c': 27, 'clarity_pct': clarity,
 })) for index, (t, clarity) in enumerate(((0, 70), (20, 60), (40, 60), (60, 60), (80, 60), (100, None), (120, 95))) ]
 path = tmp_path / 'web.csv'
 path.write_bytes(('\ufeff' + build_csv(records)).encode('utf-8'))
 scenario = read_export(path)
 assert scenario.samples[-2].clarity is None
 rows = {row['policy']: row for row in evaluate_export(scenario, sample_s=20)}
 assert rows['IMMEDIATE'] == dict(policy='IMMEDIATE', opened=1, closed=1, toggles=2, alert_seconds=100)
 assert rows['DEFAULT'] == dict(policy='DEFAULT', opened=1, closed=0, toggles=1, alert_seconds=40)
 assert all(row['opened'] == 0 for row in evaluate_export(scenario) if row['policy'] != 'IMMEDIATE')

def test_policy_env_zero_and_invalid_config(monkeypatch):
 for name in ('ALERT_CONFIRM_SECONDS','ALERT_CLEAR_SECONDS','ALERT_TEMPERATURE_HYSTERESIS','ALERT_PH_HYSTERESIS','ALERT_TURBIDITY_HYSTERESIS'):
  monkeypatch.setenv(name,'0')
 config=Settings(_env_file=None)
 assert AlertPolicy(config.alert_confirm_seconds,config.alert_clear_seconds,{'temperature':config.alert_temperature_hysteresis,'ph':config.alert_ph_hysteresis,'turbidity':config.alert_turbidity_hysteresis})==IMMEDIATE
 with pytest.raises(ValueError):AlertPolicy(-1,0,{})
 with pytest.raises(ValueError):AlertPolicy(0,0,{'temperature':float('nan')})

@pytest.mark.parametrize('metric,limits,outside,middle',[
 ('temperature',dict(temperature_min_c=25.0,temperature_max_c=25.3),26,25.15),
 ('ph',dict(ph_min=7.0,ph_max=7.1),7.4,7.05)])
def test_narrow_safe_range_can_still_close(metric,limits,outside,middle):
 thresholds=replace(ThresholdValues(22,30,6.5,8.5,60,80),**limits)
 s=ConditionState();events=[]
 for t in range(0,400,5):
  r=advance(s,metric=metric,measured_at=BASE+timedelta(seconds=t),value=outside if t<100 else middle,thresholds=thresholds)
  s=r.state;events.append(r.event)
 assert events.count('opened')==1 and events.count('closed')==1

@pytest.mark.parametrize('metric,value',[('temperature',29.81),('temperature',22.19),('ph',8.44),('ph',6.56)])
def test_default_margin_is_unchanged_for_normal_ranges(metric,value):
 r=step(ConditionState(active=True),0,value,metric=metric)
 assert r.state.clearing_since is None
