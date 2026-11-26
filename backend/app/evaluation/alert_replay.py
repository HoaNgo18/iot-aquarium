"""Replay labelled synthetic samples or a read-only dashboard telemetry export."""
import argparse
import csv
import random
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import isfinite
from pathlib import Path
from statistics import mean, stdev

from app.domain.alert_policy import DEFAULT, IMMEDIATE, SAMPLE_SECONDS, AlertPolicy, ConditionState, advance
from app.domain.alert_rules import ThresholdValues, evaluate_connectivity
from app.domain.sensor_health import missing_confirmed, sensor_health

THRESHOLDS = ThresholdValues(22, 30, 6.5, 8.5, 60, 80)
START = datetime(2026, 1, 1, tzinfo=timezone.utc)
FIRST_SEED = 20261125
SEED_COUNT = 30
FLAP_WINDOW_SECONDS = 600
# Noise assumptions from review 15. Replace with estimates from stationary hardware logs.
TEMPERATURE_SIGMA_C = 0.05
PH_SIGMA = 0.03
CLARITY_SIGMA_PCT = 1.0
# DS18B20 datasheet, 12-bit temperature register LSB.
TEMPERATURE_STEP_C = 0.0625
WATER_METRICS = ("temperature", "ph", "clarity")


@dataclass(frozen=True)
class Incident:
    source: str
    metric: str
    start: float
    end: float


@dataclass(frozen=True)
class Sample:
    second: float
    temperature: float | None = 27
    ph: float | None = 7
    clarity: float | None = 95
    online: bool = True


@dataclass(frozen=True)
class Scenario:
    name: str
    samples: tuple[Sample, ...]
    truth: tuple[Incident, ...] = ()


def scenarios(seed=FIRST_SEED):
    rng = random.Random(seed)

    def noisy(sample):
        temperature = sample.temperature
        ph = sample.ph
        clarity = sample.clarity
        if temperature is not None:
            temperature += rng.gauss(0, TEMPERATURE_SIGMA_C)
            temperature = round(temperature / TEMPERATURE_STEP_C) * TEMPERATURE_STEP_C
        if ph is not None:
            ph += rng.gauss(0, PH_SIGMA)
        if clarity is not None:
            clarity += rng.gauss(0, CLARITY_SIGMA_PCT)
        return Sample(sample.second, temperature, ph, clarity, sample.online)

    def build(name, nominal, truth=()):
        return Scenario(name, tuple(noisy(nominal(t)) for t in range(0, 3601, int(SAMPLE_SECONDS))), tuple(truth))

    boundary_offset = 0.0

    def boundary(t):
        nonlocal boundary_offset
        # Mean-reverting walk for the water itself, with independent measurement noise added by build().
        boundary_offset = min(0.25, max(-0.25, 0.88 * boundary_offset + rng.gauss(0, 0.07)))
        return Sample(t, 30 + boundary_offset)

    def heater(t):
        temperature = 27 + min(5, max(0, (t - 300) / 180)) if t < 2400 else max(27, 32 - (t - 2400) / 60)
        return Sample(t, temperature)

    recovery_start = 1200
    recovery_offset = 0.0

    def near_threshold(t):
        nonlocal recovery_offset
        if t < recovery_start:
            return Sample(t, 32 if t >= 300 else 27)
        recovery_offset = min(0.1, max(-0.1, 0.85 * recovery_offset + rng.gauss(0, 0.025)))
        since = t - recovery_start
        # Post-intervention warm rebound, then active cooling and eventual near-threshold equilibrium.
        if 180 <= since < 270:
            return Sample(t, 30.18 + recovery_offset)
        if 270 <= since < 480:
            return Sample(t, 29.58 + recovery_offset)
        return Sample(t, 29.85 + recovery_offset)

    return [
        build("normal", Sample),
        build("boundary", boundary),
        build("spikes", lambda t: Sample(t, 33 if t in (300, 900, 905, 1800) else 27)),
        build("heater", heater, [Incident("water", "temperature", 845, 2520)]),
        build("ph_drift", lambda t: Sample(t, ph=max(6, 7 - (t - 300) / 1200) if t >= 300 else 7),
              [Incident("water", "ph", 905, 3605)]),
        build("probe_failure", lambda t: Sample(t, ph=None if 300 <= t < 900 else 7),
              [Incident("sensor", "ph", 300, 900)]),
        build("offline_normal", lambda t: Sample(t, online=not 300 <= t < 900),
              [Incident("connectivity", "offline", 300, 900)]),
        build("offline_incident", lambda t: Sample(t, 32 if 200 <= t < 1500 else 27, online=not 600 <= t < 1200),
              [Incident("water", "temperature", 200, 1500), Incident("connectivity", "offline", 600, 1200)]),
        build("feeding", lambda t: Sample(t, clarity=65 if 300 <= t < 330 else 95)),
        build("recovery_near_threshold", near_threshold,
              [Incident("water", "temperature", 300, recovery_start)]),
    ]


@dataclass
class Alarm:
    source: str
    metric: str
    started: float
    detected: float
    ended: float | None = None
    closed: float | None = None


def replay(scenario, policy, *, sample_s=SAMPLE_SECONDS, track_sources=True):
    states = dict.fromkeys(WATER_METRICS, ConditionState())
    active = {}
    alarms = []
    missing = {}

    def source_event(source, metric, on, t):
        key = (source, metric)
        if on and key not in active:
            alarm = Alarm(source, metric, t, t)
            alarms.append(alarm)
            active[key] = alarm
        elif not on and key in active:
            alarm = active.pop(key)
            alarm.ended = alarm.closed = t

    last_second = None
    for sample in scenario.samples:
        t = sample.second
        if last_second is not None and t <= last_second:
            continue
        last_second = t
        now = START + timedelta(seconds=t)
        if track_sources:
            offline = evaluate_connectivity("online" if sample.online else "offline")[0]
            source_event("connectivity", "offline", offline.active, t)
        if not sample.online:
            for metric in WATER_METRICS:
                source_event("sensor", metric, False, t)
            missing.clear()
            continue
        health = sensor_health(temperature_c=sample.temperature, ph=sample.ph)
        health["clarity"] = sample.clarity is not None and isfinite(sample.clarity) and sample.clarity >= 0
        for metric in WATER_METRICS:
            if track_sources:
                since = None if health[metric] else missing.get(metric) or now
                missing[metric] = since
                source_event("sensor", metric, missing_confirmed(since, now, 0), t)
            value = getattr(sample, metric) if health[metric] else None
            event = advance(states[metric], metric=metric, measured_at=now, value=value,
                            thresholds=THRESHOLDS, policy=policy, sample_s=sample_s)
            states[metric] = event.state
            key = ("water", metric)
            if event.event == "opened":
                alarm = Alarm("water", metric, (event.occurred_at - START).total_seconds(), t)
                alarms.append(alarm)
                active[key] = alarm
            elif event.event == "closed":
                alarm = active.pop(key)
                alarm.ended = (event.occurred_at - START).total_seconds()
                alarm.closed = t
    return alarms


def score(scenario, policy):
    alarms = replay(scenario, policy)
    truth = [incident for incident in scenario.truth if incident.source == "water"]
    water = [alarm for alarm in alarms if alarm.source == "water"]
    matched = set()
    initial = set()
    reopened = set()
    delays = []
    recoveries = []
    recoverable = 0
    for incident in truth:
        overlaps = [
            index for index, alarm in enumerate(water)
            if alarm.metric == incident.metric and alarm.detected < incident.end
            and (alarm.closed is None or alarm.closed > incident.start)
        ]
        first = overlaps[0] if overlaps else None
        matched.update(overlaps)
        if first is not None:
            initial.add(first)
            delays.append(max(0, water[first].detected - incident.start))
            reopened.update(
                index for index, alarm in enumerate(water)
                if alarm.metric == incident.metric and incident.start <= alarm.detected <= incident.end + FLAP_WINDOW_SECONDS
            )
        if first is not None and incident.end <= scenario.samples[-1].second:
            recoverable += 1
            # Use the last overlapping alert. A brief closure before the incident ends isn't recovery.
            closed = water[overlaps[-1]].closed
            if closed is not None and closed >= incident.end:
                recoveries.append(closed - incident.end)
    return {
        "false": len(water) - len(matched),
        "false_active_s": sum(alert_duration(alarm, scenario.samples[-1].second)
                              for index, alarm in enumerate(water) if index not in matched),
        "missed": len(truth) - len(delays),
        "flapping": len(reopened - initial) if truth else len(water),
        "source_correct": int({a.source for a in alarms} == {i.source for i in scenario.truth}),
        "delays": delays,
        "recoveries": recoveries,
        "recoverable": recoverable,
    }


def policies():
    return [("IMMEDIATE", IMMEDIATE), ("DEFAULT", DEFAULT)] + [
        (f"{confirm}s/{'H' if with_h else '0'}", AlertPolicy(
            confirm, DEFAULT.clear_s, DEFAULT.hysteresis if with_h else IMMEDIATE.hysteresis))
        for confirm in (30, 60, 120, 300) for with_h in (False, True)
        if not (confirm == DEFAULT.confirm_s and with_h)
    ]


def seed_metrics(scores):
    delays = [delay for score in scores for delay in score["delays"]]
    recoveries = [recovery for score in scores for recovery in score["recoveries"]]
    metrics = {key: sum(score[key] for score in scores) for key in ("false", "false_active_s", "missed", "flapping")}
    metrics["delay_s"] = mean(delays) if delays else None
    metrics["recovery_s"] = mean(recoveries) if recoveries else None
    metrics["source_pct"] = 100 * mean(score["source_correct"] for score in scores)
    return metrics, len(recoveries), sum(score["recoverable"] for score in scores)


def evaluate(seeds=SEED_COUNT):
    if seeds < 1:
        raise ValueError("Cần ít nhất một seed")
    candidates = policies()
    runs = {name: {} for name, _ in candidates}
    for seed in range(FIRST_SEED, FIRST_SEED + seeds):
        data = scenarios(seed)
        for name, policy in candidates:
            scores = [score(scenario, policy) for scenario in data]
            for scenario, metrics in [("ALL", seed_metrics(scores)), *(
                (scenario.name, seed_metrics([result])) for scenario, result in zip(data, scores)
            )]:
                runs[name].setdefault(scenario, []).append(metrics)

    rows = []
    for policy, scenarios_by_name in runs.items():
        for scenario, metrics in scenarios_by_name.items():
            row = {"policy": policy, "scenario": scenario, "seeds": seeds}
            for key in metrics[0][0]:
                values = [values[key] for values, _, _ in metrics if values[key] is not None]
                row[f"{key}_mean"] = mean(values) if values else None
                row[f"{key}_sd"] = stdev(values) if len(values) > 1 else 0.0 if values else None
            row["recoveries"] = sum(recovered for _, recovered, _ in metrics)
            row["recoverable"] = sum(recoverable for _, _, recoverable in metrics)
            rows.append(row)
    return rows


def read_export(path):
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        required = ("measured_at_utc", "temperature_c", "ph", "clarity_pct")
        if not set(required).issubset(reader.fieldnames or ()):
            raise ValueError(f"CSV cần các cột {', '.join(required)}")

        def number(row, key):
            raw = row[key]
            if raw is None:
                raise ValueError(f"Thiếu ô {key}")
            return float(raw) if raw.strip() else None

        samples = []
        for row in reader:
            try:
                timestamp = datetime.fromisoformat(row["measured_at_utc"])
                if timestamp.utcoffset() is None:
                    raise ValueError("measured_at_utc cần có múi giờ")
                samples.append(Sample((timestamp - START).total_seconds(), number(row, "temperature_c"),
                                      number(row, "ph"), number(row, "clarity_pct")))
            except (ValueError, TypeError) as exc:
                raise ValueError(f"CSV dòng {reader.line_num}: {exc}") from exc
    if not samples:
        raise ValueError("CSV không có mẫu telemetry")
    return Scenario(path.name, tuple(sorted(samples, key=lambda sample: sample.second)))


def evaluate_export(scenario, *, sample_s=SAMPLE_SECONDS):
    end = scenario.samples[-1].second
    rows = []
    for name, policy in policies():
        alarms = replay(scenario, policy, sample_s=sample_s, track_sources=False)
        closes = sum(alarm.closed is not None for alarm in alarms)
        rows.append({
            "policy": name,
            "opened": len(alarms),
            "alert_seconds": sum(alert_duration(alarm, end) for alarm in alarms),
            "closed": closes,
            "toggles": len(alarms) + closes,
        })
    return rows


def alert_duration(alarm, end):
    return (alarm.closed if alarm.closed is not None else end) - alarm.detected


def markdown(rows):
    def spread(row, key):
        avg = row[f"{key}_mean"]
        return "—" if avg is None else f"{avg:.2f} ± {row[f'{key}_sd']:.2f}"

    def table(selected, detail=False):
        columns = "| Chính sách |" + (" Kịch bản |" if detail else "")
        lines = [
            columns + " Báo giả | Thời gian báo giả (s) | Bỏ sót | Trễ phát hiện (s) | Trễ phục hồi (s) | Bật lại | Đúng nguồn (%) | Đã phục hồi |",
            "|---|" + ("---|" if detail else "") + "---:|" * 8,
        ]
        for row in selected:
            label = f"| {row['policy']} |" + (f" {row['scenario']} |" if detail else "")
            measures = " | ".join(spread(row, key) for key in
                                  ("false", "false_active_s", "missed", "delay_s", "recovery_s", "flapping", "source_pct"))
            recovered = f"{row['recoveries']}/{row['recoverable']}" if row["recoverable"] else "—"
            lines.append(f"{label} {measures} | {recovered} |")
        return "\n".join(lines)

    last_seed = FIRST_SEED + rows[0]["seeds"] - 1
    return "\n\n".join([
        f"# Replay tổng hợp · {rows[0]['seeds']} seed ({FIRST_SEED}–{last_seed})",
        table(row for row in rows if row["scenario"] == "ALL"),
        "Trung bình ± độ lệch chuẩn mẫu theo seed. Dấu — chỉ trường hợp không có phép đo tương ứng. "
        "Cột Đã phục hồi là số lần đóng sau khi kết thúc trên số sự cố đã được phát hiện và có điểm kết thúc. "
        "Nhãn sự cố lấy theo kịch bản thiết kế. Nhiễu cảm biến dùng mức giả định.",
        "## Theo kịch bản · IMMEDIATE và DEFAULT",
        table((row for row in rows if row["scenario"] != "ALL" and row["policy"] in ("IMMEDIATE", "DEFAULT")), detail=True),
    ])


def export_markdown(rows, scenario, sample_s):
    duration = scenario.samples[-1].second - scenario.samples[0].second
    lines = [
        f"# Replay CSV · {scenario.name}",
        "",
        f"{len(scenario.samples)} dòng, khoảng quan sát {duration:g} giây, chu kỳ cấu hình {sample_s:g} giây.",
        "Đếm cảnh báo nước cho nhiệt độ, pH và độ trong đã lọc. Tổng thời gian tính từ lúc xác nhận mở đến lúc đóng "
        "hoặc mẫu cuối, cộng từng chỉ số. Số lần bật/tắt là tổng số lần mở và đóng.",
        "",
        "| Chính sách | Mở | Tổng thời gian cảnh báo (s) | Đóng | Bật/tắt |",
        "|---|---:|---:|---:|---:|",
    ]
    lines.extend(f"| {row['policy']} | {row['opened']} | {row['alert_seconds']:.2f} | {row['closed']} | {row['toggles']} |"
                 for row in rows)
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("../docs/results"))
    parser.add_argument("--seeds", type=int, default=SEED_COUNT, help="number of synthetic seeds (1 for deterministic CI)")
    parser.add_argument("--csv", type=Path, help="replay a CSV exported by the dashboard")
    parser.add_argument("--sample-seconds", type=float, default=SAMPLE_SECONDS, help="expected sample cadence for CSV mode")
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("--seeds must be positive")
    if not isfinite(args.sample_seconds) or args.sample_seconds <= 0:
        parser.error("--sample-seconds must be finite and positive")

    if args.csv:
        try:
            scenario = read_export(args.csv)
        except (OSError, ValueError, csv.Error) as exc:
            parser.error(str(exc))
        rows = evaluate_export(scenario, sample_s=args.sample_seconds)
        report = export_markdown(rows, scenario, args.sample_seconds)
        stem = "alert_replay_real"
    else:
        rows = evaluate(args.seeds)
        report = markdown(rows)
        stem = "alert_replay"

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(report)
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / f"{stem}.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (args.out / f"{stem}.md").write_text(report + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
