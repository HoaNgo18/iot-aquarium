"""Does a learned daily rhythm notice changes that fixed limits miss? Labelled synthetic tanks.

python -m app.evaluation.rhythm_eval --seeds 30 --out ../docs/results
"""
import argparse
import math
import random
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
from statistics import median

from app.domain.rhythm import DEFAULT_RHYTHM, SLOT_S, slot_medians, usual_now

FIRST_SEED = 20270201  # Held out: parameters were chosen on seeds 1-12.
STEP_S = 300
LEARN_DAYS, TEST_DAYS = 7, 5
LIMITS = {"temperature": (22, 30), "ph": (6.5, 8.5), "clarity": (70, 1000)}
NOISE = {"temperature": 0.05, "ph": 0.03, "clarity": 1.0}
METHODS = {"flat": replace(DEFAULT_RHYTHM, by_time_of_day=False), "rhythm": DEFAULT_RHYTHM}
# name: metric that really changed, or None for a healthy tank
CASES = {"heater_weak": "temperature", "heater_too_high": "temperature", "light_left_on": "ph", "ph_level_drop": "ph",
         "filter_partly_blocked": "clarity", "ph_slow_drift": "ph",
         "normal": None, "strong_daily_cycle": None, "changing_weather": None, "one_odd_day_in_history": None}


def simulate(name: str, seed: int):
    """Samples every five minutes and the time the change starts."""
    rng = random.Random(f"{name}-{seed}")
    amp_t, amp_p = rng.uniform(0.2, 0.7), rng.uniform(0.05, 0.15)
    if name == "strong_daily_cycle":
        amp_t, amp_p = rng.uniform(1.0, 1.5), rng.uniform(0.25, 0.35)
    base_t, base_p, warmest = rng.uniform(25.5, 27), rng.uniform(7.1, 7.6), rng.uniform(13, 17)
    start = (LEARN_DAYS + rng.uniform(0, 1)) * 86400
    size = {"heater_weak": rng.uniform(1.5, 2.5), "heater_too_high": rng.uniform(1.2, 2), "light_left_on": 0,
            "ph_level_drop": rng.uniform(0.3, 0.5), "filter_partly_blocked": rng.uniform(12, 20),
            "ph_slow_drift": rng.uniform(0.06, 0.12)}.get(name, 0)
    odd_day = rng.randrange(1, LEARN_DAYS - 1)
    weather, drift = 0.0, {"temperature": 0.0, "ph": 0.0, "clarity": 0.0}
    daily = 0.8 if name == "changing_weather" else 0.25
    series = {m: [] for m in LIMITS}
    for t in range(0, (LEARN_DAYS + TEST_DAYS + 1) * 86400, STEP_S):
        hour, day = t / 3600 % 24, t // 86400
        # Room temperature: mean-reverting, about one day of memory.
        weather += -weather * STEP_S / 86400 + rng.gauss(0, daily * math.sqrt(2 * STEP_S / 86400))
        for m, scale in (("temperature", 0.004), ("ph", 0.0015), ("clarity", 0.05)):
            drift[m] = 0.998 * drift[m] + rng.gauss(0, scale)
        cycle = math.cos(2 * math.pi * (hour - warmest) / 24)
        # pH climbs while plants have light (8:00-20:00) and falls in the dark.
        light = math.sin(math.pi * (hour - 8) / 12) if 8 <= hour < 20 else -math.sin(math.pi * ((hour - 20) % 24) / 12)
        value = {"temperature": base_t + amp_t * cycle + weather + drift["temperature"],
                 "ph": base_p + amp_p * light + drift["ph"], "clarity": 94 + drift["clarity"]}
        since = t - start
        if since > 0:
            settle = 1 - math.exp(-since / 14400)
            if name == "heater_weak":  # Shows mostly at night, when the room is cold.
                value["temperature"] -= size * settle * (0.35 + 0.65 * (1 - cycle) / 2)
            elif name == "heater_too_high":
                value["temperature"] += size * settle
            elif name == "light_left_on" and not 8 <= hour < 20:
                value["ph"] += (amp_p + 0.25) * settle * -light
            elif name == "ph_level_drop":
                value["ph"] -= size * settle
            elif name == "filter_partly_blocked":
                value["clarity"] -= size * (1 - math.exp(-since / 43200))
            elif name == "ph_slow_drift":
                value["ph"] -= size * since / 86400
        if name == "one_odd_day_in_history" and day == odd_day:
            value["temperature"] -= 2
        # A weekly water change is part of a healthy tank's life.
        poured = t - (odd_day * 86400 + 10 * 3600) % (7 * 86400)
        if poured > 0:
            value["temperature"] -= 1.2 * math.exp(-(poured % (7 * 86400)) / 5400)
        for m in series:
            series[m].append((float(t), value[m] + rng.gauss(0, NOISE[m])))
    return series, start


def first_and_count(series, start, method):
    """Per metric: when the change was first reported, and the number of separate reports."""
    result = {}
    for metric, points in series.items():
        low, high = LIMITS[metric]
        slots, times, active = slot_medians(points), [], False
        for t in range(LEARN_DAYS * 86400, len(points) * STEP_S, SLOT_S):
            index = t // STEP_S
            recent = points[index - 12:index]
            if method == "limits":
                on = not low <= median(v for _, v in recent) <= high
            else:
                on = usual_now(metric, slots, recent, t, METHODS[method]).direction is not None
            if on and not active:
                times.append(t)
            active = on
        result[metric] = times
    return result


def run(job):
    name, seed = job
    series, start = simulate(name, seed)
    metric = CASES[name]
    rows = {}
    for method in ("limits", *METHODS):
        reports = first_and_count(series, start, method)
        hits = [t for t in reports[metric] if t > start] if metric else []
        wrong = sum(len(times) for m, times in reports.items() if m != metric)
        wrong += len([t for t in reports[metric] if t <= start]) if metric else 0
        rows[method] = ((hits[0] - start) / 3600 if hits else None, wrong)
    return name, rows


def evaluate(seeds, first=FIRST_SEED):
    table = {name: {m: [] for m in ("limits", *METHODS)} for name in CASES}
    with ProcessPoolExecutor() as pool:
        for name, rows in pool.map(run, [(n, first + s) for n in CASES for s in range(seeds)], chunksize=4):
            for method, row in rows.items():
                table[name][method].append(row)
    return table


def report(table, seeds) -> str:
    methods = ("limits", *METHODS)
    lines = ["# Học nhịp riêng của từng bể: kết quả trên dữ liệu giả lập", "",
             f"{seeds} bể mỗi tình huống, {LEARN_DAYS} ngày học và khoảng {TEST_DAYS + 1} ngày theo dõi. Dữ liệu giả lập, chưa phải bể thật.",
             "`limits`: chỉ dùng ngưỡng cố định. `flat`: học mức chung, không phân biệt giờ. `rhythm`: học theo từng giờ trong ngày.", "",
             "## Phát hiện thay đổi (số bể phát hiện được, trung vị số giờ sau khi thay đổi bắt đầu)", "",
             "| Tình huống | " + " | ".join(methods) + " |", "| --- |" + " ---: |" * len(methods)]
    total = {m: 0 for m in methods}
    for name in [n for n, metric in CASES.items() if metric]:
        cells = []
        for m in methods:
            delays = [d for d, _ in table[name][m] if d is not None]
            total[m] += len(delays)
            cells.append(f"{len(delays)}/{seeds}" + (f" ({median(delays):.1f} giờ)" if delays else ""))
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    changed = seeds * sum(1 for metric in CASES.values() if metric)
    lines += ["| **Tổng** | " + " | ".join(f"**{total[m]}/{changed}**" for m in methods) + " |", "",
              "## Báo nhầm (số lần báo khi không có gì thay đổi, trên toàn bộ các bể)", "",
              "| Tình huống | " + " | ".join(methods) + " |", "| --- |" + " ---: |" * len(methods)]
    for name in CASES:
        lines.append(f"| {name} | " + " | ".join(str(sum(w for _, w in table[name][m])) for m in methods) + " |")
    weeks = seeds * len(CASES) * (TEST_DAYS + 1) / 7
    lines += ["| **Mỗi bể mỗi tuần** | " + " | ".join(
        f"**{sum(w for n in CASES for _, w in table[n][m]) / weeks:.2f}**" for m in methods) + " |", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=30)
    parser.add_argument("--first", type=int, default=FIRST_SEED)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    text = report(evaluate(args.seeds, args.first), args.seeds)
    print(text)
    if args.out:
        (args.out / "tank_rhythm.md").write_text(text, encoding="utf-8")
