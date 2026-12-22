"""Compare forecast warnings with threshold alerts on labelled synthetic tanks, or replay a CSV export.

python -m app.evaluation.water_analysis_eval --seeds 30 --out ../docs/results
python -m app.evaluation.water_analysis_eval --csv D:/du-lieu/be-ca.csv --out ../docs/results
"""
import argparse
import csv
import math
import random
from bisect import bisect_right
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean, median, stdev

from app.domain.alert_policy import DEFAULT, ConditionState, advance
from app.domain.alert_rules import ThresholdValues
from app.domain.early_warning import WarningState, advance_warning
from app.domain.water_analysis import (DEFAULT_CONFIG, METRICS, Analysis, AnalysisConfig, Forecast, Limits,
                                       MetricAnalysis, Sample, analyze)

START = datetime(2027, 1, 1, tzinfo=timezone.utc)
FIRST_SEED = 20270101  # Held out: parameters were chosen on seeds 1-12.
HOURS = 16
SAMPLE_S = 30
EVALUATE_S = 300
HISTORY_S = 6 * 3600
THRESHOLDS = ThresholdValues(22, 30, 6.5, 8.5, 60, 80)
LIMITS = Limits((22, 30), (6.5, 8.5), (70, None))
NOISE = {"temperature": 0.05, "ph": 0.03, "clarity": 1.0}


@dataclass(frozen=True)
class Scenario:
    name: str
    samples: list[Sample]
    metric: str | None = None  # Metric that truly crosses its limit
    crosses_at: float | None = None
    finding: str | None = None  # Expected sensor finding or event


def scenarios(seed: int) -> list[Scenario]:
    rng = random.Random(seed)

    def build(name, water, *, metric=None, finding=None, corrupt=None):
        # Every tank has a daily cycle and slow random drift, also in the "steady" case.
        phase, day_t, day_p = rng.uniform(0, 24), rng.uniform(0.1, 0.3), rng.uniform(0.03, 0.08)
        drift = {m: 0.0 for m in METRICS}
        samples, crosses_at = [], None
        for t in range(0, HOURS * 3600, SAMPLE_S):
            h = t / 3600
            values = {"temperature": 26.5 + day_t * math.sin(2 * math.pi * (h + phase) / 24),
                      "ph": 7.3 + day_p * math.sin(2 * math.pi * (h + phase) / 24), "clarity": 94.0}
            for m, scale in (("temperature", 0.003), ("ph", 0.0008), ("clarity", 0.03)):
                drift[m] = 0.998 * drift[m] + rng.gauss(0, scale)
                values[m] += drift[m]
            values.update(water(h, values))
            low, high = getattr(LIMITS, metric) if metric else (None, None)
            if metric and crosses_at is None and ((low is not None and values[metric] < low)
                                                  or (high is not None and values[metric] > high)):
                crosses_at = float(t)
            seen = {m: values[m] + rng.gauss(0, NOISE[m]) for m in METRICS}
            if corrupt:
                corrupt(h, seen, values)
            seen["temperature"] = round(seen["temperature"] / 0.0625) * 0.0625
            samples.append(Sample(START + timedelta(seconds=t), round(seen["temperature"], 2), round(seen["ph"], 2),
                                  seen["clarity"], round(1200 + 170 * (seen["ph"] - 7), 2), round(14 * seen["clarity"], 2)))
        return Scenario(name, samples, metric, crosses_at, finding)

    begin = rng.uniform(6, 7)
    since = lambda h: max(0.0, h - begin)

    hot, tau_hot = rng.uniform(32, 36), rng.uniform(4, 8)
    room, tau_cold = rng.uniform(16, 19.5), rng.uniform(8, 14)
    acid, clog = rng.uniform(0.1, 0.2), rng.uniform(3.5, 7)
    warm, tau_warm = rng.uniform(28, 29), rng.uniform(1.5, 3)
    cool, new_ph, tau_back = rng.uniform(1.0, 2.5), rng.uniform(0.3, 0.6), rng.uniform(1, 2)
    day_amp, day_ph, night = rng.uniform(0.8, 1.4), rng.uniform(0.2, 0.35), rng.uniform(0, 24)
    wave = lambda h: math.sin(2 * math.pi * (h + night) / 24)
    offset = rng.choice((-1, 1)) * rng.uniform(0.4, 0.8)
    held = {}

    def freeze(h, seen, _):
        if h >= begin:
            seen["ph"] = held.setdefault("ph", seen["ph"])

    def loose(h, seen, _):
        if h >= begin:
            seen["ph"] += rng.gauss(0, 0.25)

    def shift(h, seen, _):
        if h >= begin:
            seen["ph"] += offset

    def spikes(h, seen, _):
        if rng.random() < 0.01:
            seen["temperature"] += rng.choice((-6, 6))
            seen["ph"] += rng.choice((-1.5, 1.5))

    def water_change(h, v):
        s = since(h)
        if not s:
            return {}
        poured = min(1, s / 0.15)
        return {"temperature": v["temperature"] - cool * poured * math.exp(-max(0, s - 0.15) / tau_back),
                "ph": v["ph"] + new_ph * poured * math.exp(-max(0, s - 0.15) / 12)}

    return [
        build("heater_stuck", lambda h, v: {"temperature": v["temperature"] + (hot - 26.5) * (1 - math.exp(-since(h) / tau_hot))}, metric="temperature"),
        build("heater_failed", lambda h, v: {"temperature": v["temperature"] + (room - 26.5) * (1 - math.exp(-since(h) / tau_cold))}, metric="temperature"),
        build("ph_decline", lambda h, v: {"ph": v["ph"] - acid * since(h)}, metric="ph"),
        build("filter_clog", lambda h, v: {"clarity": max(20, v["clarity"] - clog * since(h))}, metric="clarity"),
        build("steady", lambda h, v: {}),
        build("daily_cycle", lambda h, v: {"temperature": 28.2 + day_amp * wave(h), "ph": 7.5 + day_ph * wave(h)}),
        build("warm_up_levels_off", lambda h, v: {"temperature": v["temperature"] + (warm - 26.5) * (1 - math.exp(-since(h) / tau_warm))}),
        build("water_change", water_change, finding="multi"),
        build("spikes", lambda h, v: {}, corrupt=spikes),
        build("ph_loose_wire", lambda h, v: {}, finding="noisy", corrupt=loose),
        build("ph_frozen", lambda h, v: {}, finding="frozen", corrupt=freeze),
        build("ph_probe_moved", lambda h, v: {}, finding="moved", corrupt=shift),
    ]


def naive_analysis(samples: list[Sample], limits: Limits) -> Analysis:
    """Baseline: least squares on 90 minutes of raw samples, extrapolated for the same two hours."""
    end = samples[-1].at
    recent = [s for s in samples if (end - s.at).total_seconds() <= 5400]
    metrics = {}
    for metric in METRICS:
        xs = [(s.at - end).total_seconds() for s in recent]
        ys = [getattr(s, metric) for s in recent]
        mx, my = mean(xs), mean(ys)
        slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
        level = my - slope * mx
        low, high = getattr(limits, metric)
        outside = (low is not None and level < low) or (high is not None and level > high)
        limit = high if slope > 0 else low
        eta = (limit - level) / slope if limit is not None and slope else None
        forecast = Forecast(limit, "up" if slope > 0 else "down", eta, eta, eta, 5400) if (
            not outside and eta is not None and 0 < eta <= 7200) else None
        metrics[metric] = MetricAnalysis(level, slope * 3600, "stable", outside, forecast, ())
    return Analysis(end, 1.0, metrics, ())


METHODS = {
    "linear": None,
    "no_steps": replace(DEFAULT_CONFIG, segment_on_step=False),
    "no_leveling": replace(DEFAULT_CONFIG, check_leveling=False),
    "full": DEFAULT_CONFIG,
}


def warnings_for(samples: list[Sample], config: AnalysisConfig | None):
    """Warnings opened by the production state machine, plus every finding seen."""
    times = [(s.at - START).total_seconds() for s in samples]
    states = {m: WarningState() for m in METRICS}
    opened, findings = [], []
    for t in range(5400, int(times[-1]) + 1, EVALUATE_S):
        window = samples[bisect_right(times, t - HISTORY_S):bisect_right(times, t)]
        result = naive_analysis(window, LIMITS) if config is None else analyze(window, LIMITS, config)
        for metric in METRICS:
            item = result.metrics[metric]
            states[metric], event = advance_warning(states[metric], item.forecast is not None, result.at)
            if event == "opened":
                opened.append((metric, t, item.forecast))
            findings += [(issue, metric, t) for issue in item.issues]
        findings += [("multi", None, t) for e in result.events if e.kind == "multi"]
    return opened, findings


def threshold_alert(samples: list[Sample], metric: str) -> float | None:
    state = ConditionState()
    for s in samples:
        step = advance(state, metric=metric, measured_at=s.at, value=getattr(s, metric), thresholds=THRESHOLDS,
                       policy=DEFAULT, sample_s=SAMPLE_S)
        state = step.state
        if step.event == "opened":
            return (s.at - START).total_seconds()
    return None


def run_seed(seed: int) -> list[dict]:
    rows = []
    for scenario in scenarios(seed):
        threshold = threshold_alert(scenario.samples, scenario.metric) if scenario.metric else None
        for method, config in METHODS.items():
            opened, findings = warnings_for(scenario.samples, config)
            row = dict(seed=seed, scenario=scenario.name, method=method, crosses_h="", early="", lead_min="",
                       gain_min="", eta_error_pct="", false_warnings=0, finding_ok="", false_findings=0)
            hits = []
            for metric, t, forecast in opened:
                if metric == scenario.metric and scenario.crosses_at is not None and t < scenario.crosses_at:
                    hits.append((t, forecast))
                else:
                    row["false_warnings"] += 1
            if scenario.crosses_at is not None:
                row["crosses_h"] = round(scenario.crosses_at / 3600, 2)
                row["early"] = int(bool(hits))
                if hits:
                    t, forecast = hits[0]
                    left = scenario.crosses_at - t
                    row["lead_min"] = round(left / 60, 1)
                    row["gain_min"] = round((threshold - t) / 60, 1) if threshold else ""
                    row["eta_error_pct"] = round(100 * abs(forecast.eta_s - left) / left, 1)
            kinds = {kind for kind, *_ in findings}
            if scenario.finding:
                row["finding_ok"] = int(scenario.finding in kinds)
            row["false_findings"] = len(kinds - {scenario.finding})
            rows.append(row)
    return rows


def number(values, digits=1):
    values = [v for v in values if v != ""]
    if not values:
        return "—"
    return f"{mean(values):.{digits}f} ± {stdev(values) if len(values) > 1 else 0:.{digits}f}"


LABELS = {"linear": "Hồi quy tuyến tính thường", "no_steps": "Bỏ tách bước nhảy", "no_leveling": "Bỏ kiểm tra chững lại",
          "full": "Phương pháp đầy đủ"}


def report(rows: list[dict], seeds: int, first_seed: int) -> str:
    by = defaultdict(list)
    for row in rows:
        by[row["method"]].append(row)
    lines = [f"# Dự báo chạm ngưỡng · {seeds} seed ({first_seed}–{first_seed + seeds - 1})", "",
             "Dữ liệu tổng hợp, mỗi kịch bản 16 giờ, mẫu 30 giây. Chưa phải kết quả trên bể thật.", "",
             "| Phương pháp | Báo trước khi chạm ngưỡng | Báo trước (phút, trung vị) | Sớm hơn cảnh báo ngưỡng (phút, trung vị) | Sai số thời gian dự báo (%, trung vị) | Lượt chạy có báo nhầm |",
             "|---|---:|---:|---:|---:|---:|"]
    mid = lambda values: f"{median(v):.0f}" if (v := [x for x in values if x != ""]) else "—"
    for method in METHODS:
        group = by[method]
        real = [r for r in group if r["crosses_h"] != ""]
        lines.append(f"| {LABELS[method]} | {sum(r['early'] for r in real)}/{len(real)} | {mid(r['lead_min'] for r in real)} | "
                     f"{mid(r['gain_min'] for r in real)} | {mid(r['eta_error_pct'] for r in real)} | "
                     f"{sum(r['false_warnings'] > 0 for r in group)}/{len(group)} |")
    lines += ["", "## Phương pháp đầy đủ theo kịch bản", "",
              "| Kịch bản | Báo trước | Báo trước (phút, TB ± ĐLC) | Sớm hơn cảnh báo ngưỡng (phút, TB ± ĐLC) | Lượt có báo nhầm | Nhận đúng dấu hiệu | Lượt có dấu hiệu sai |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for name in dict.fromkeys(r["scenario"] for r in rows):
        group = [r for r in by["full"] if r["scenario"] == name]
        real = [r for r in group if r["crosses_h"] != ""]
        found = [r for r in group if r["finding_ok"] != ""]
        lines.append(f"| {name} | {f'''{sum(r['early'] for r in real)}/{len(real)}''' if real else '—'} | "
                     f"{number(r['lead_min'] for r in real)} | {number(r['gain_min'] for r in real)} | "
                     f"{sum(r['false_warnings'] > 0 for r in group)}/{len(group)} | "
                     f"{f'''{sum(r['finding_ok'] for r in found)}/{len(found)}''' if found else '—'} | "
                     f"{sum(r['false_findings'] > 0 for r in group)}/{len(group)} |")
    return "\n".join(lines) + "\n"


def replay_csv(path: Path) -> str:
    samples = []
    value = lambda row, key: float(row[key]) if row.get(key) else None
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            mv, reference = value(row, "turbidity_mv"), value(row, "turbidity_reference_mv")
            samples.append(Sample(datetime.fromisoformat(row["measured_at_utc"]), value(row, "temperature_c"), value(row, "ph"),
                                  100 * mv / reference if mv is not None and reference else value(row, "clarity_pct"),
                                  value(row, "ph_mv"), mv))
    samples.sort(key=lambda s: s.at)
    if not samples:
        raise SystemExit("CSV không có mẫu nào")
    times = [s.at for s in samples]
    states, lines, seen = {m: WarningState() for m in METRICS}, [], set()
    at = samples[0].at + timedelta(seconds=5400)
    while at <= samples[-1].at:
        window = samples[bisect_right(times, at - timedelta(seconds=HISTORY_S)):bisect_right(times, at)]
        if window and (at - window[-1].at).total_seconds() <= DEFAULT_CONFIG.fresh_s:
            result = analyze(window, LIMITS)
            for metric, item in result.metrics.items():
                states[metric], event = advance_warning(states[metric], item.forecast is not None, result.at)
                if event == "opened":
                    lines.append(f"| {at.isoformat(timespec='minutes')} | Dự báo {metric} chạm {item.forecast.limit:g} | sau {item.forecast.eta_s / 60:.0f} phút |")
                elif event == "closed":
                    lines.append(f"| {at.isoformat(timespec='minutes')} | Dự báo {metric} kết thúc | |")
                for issue in item.issues:
                    if (metric, issue) not in seen:
                        seen.add((metric, issue))
                        lines.append(f"| {at.isoformat(timespec='minutes')} | Đầu dò {metric}: {issue} | lần đầu |")
        at += timedelta(seconds=EVALUATE_S)
    return ("# Phát lại dữ liệu thật\n\n"
            f"{len(samples)} mẫu, {samples[0].at.isoformat()} đến {samples[-1].at.isoformat()}. Ngưỡng mặc định của bộ đánh giá.\n\n"
            "| Thời điểm (UTC) | Kết quả | Chi tiết |\n|---|---|---|\n" + "\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=30)
    parser.add_argument("--first-seed", type=int, default=FIRST_SEED)
    parser.add_argument("--csv", type=Path)
    parser.add_argument("--out", type=Path, default=Path("../docs/results"))
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.csv:
        text = replay_csv(args.csv)
        (args.out / "water_analysis_real.md").write_text(text, encoding="utf-8")
        print(text)
        return
    with ProcessPoolExecutor() as pool:
        rows = [row for part in pool.map(run_seed, range(args.first_seed, args.first_seed + args.seeds)) for row in part]
    with (args.out / "water_analysis.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    text = report(rows, args.seeds, args.first_seed)
    (args.out / "water_analysis.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
