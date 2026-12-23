"""Compare fast-change alerts with limit alerts on labelled synthetic tanks.

python -m app.evaluation.sudden_eval --seeds 30 --out ../docs/results
"""
import argparse
import math
import random
from bisect import bisect_left
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import median

from app.domain.sudden_change import DEFAULT_SUDDEN, SPAN_S, detect

STEP_S, START_S, LENGTH_S = 5, 7200, 14400
LIMITS = {"temperature": (22.0, 30.0), "ph": (6.5, 7.8), "clarity": (70.0, None)}
CONFIRM_S = {"temperature": 60, "ph": 60, "clarity": 1800}  # The limit rules in use today
NOISE = {"temperature": 0.05, "ph": 0.03, "clarity": 1.5}
FIRST_SEED = 20270201
# name: (label, metric, size of the change, seconds it takes). The size varies by 25% between runs.
EVENTS = {
    "cold_water": ("Thêm nước lạnh, giảm khoảng 2 °C trong 2 phút", "temperature", -2.0, 120),
    "heater_stuck": ("Máy sưởi không ngắt, tăng khoảng 4 °C mỗi giờ", "temperature", 4.0, 3600),
    "heater_off": ("Mất sưởi ở phòng lạnh, giảm khoảng 2 °C mỗi giờ", "temperature", -2.0, 3600),
    "ph_shift": ("Thêm nước hoặc hóa chất, pH đổi khoảng 0,6 trong 5 phút", "ph", -0.6, 300),
    "stirred": ("Cặn bị khuấy lên, độ trong giảm khoảng 25% trong 3 phút", "clarity", -25.0, 180),
}
CALM = {
    "normal": "Bình thường, có nhịp ngày đêm và máy sưởi bật tắt",
    "blips": "Bọt khí hoặc chạm vào đầu dò, mỗi lần 5 đến 20 giây",
    "noisy": "Đầu dò nhiễu gấp 4 lần",
}


def simulate(name: str, seed: int, length: int = LENGTH_S):
    rng = random.Random(f"{name}-{seed}")
    base = {"temperature": rng.uniform(25, 27), "ph": rng.uniform(7.0, 7.4), "clarity": rng.uniform(88, 98)}
    phase, period, swing = rng.uniform(0, 6.28), rng.uniform(1200, 2400), rng.uniform(0.1, 0.25)
    noise = 4 if name == "noisy" else 1
    size = rng.uniform(0.75, 1.25)
    blips = [(rng.uniform(0, length), rng.uniform(5, 20)) for _ in range(length // 1800)] if name == "blips" else []
    series = {metric: [] for metric in base}
    for t in range(0, length, STEP_S):
        day = math.sin(2 * math.pi * t / 86400 + phase)
        value = {"temperature": base["temperature"] + 0.8 * day + swing * math.sin(2 * math.pi * t / period),
                 "ph": base["ph"] + 0.12 * day, "clarity": base["clarity"] + 1.5 * day}
        if name in EVENTS:
            _, metric, change, seconds = EVENTS[name]
            value[metric] += change * size * min(1, max(0, t - START_S) / seconds)
        off = any(a <= t < a + d for a, d in blips)
        for metric in base:
            blip = {"temperature": -3, "ph": -1.5, "clarity": -40}[metric] if off else 0
            series[metric].append((float(t), value[metric] + blip + rng.gauss(0, NOISE[metric] * noise)))
    return series


def fast_change(metric, points):
    """Times of new alerts. Quiet for an hour after each, like an open alert plus its recovery."""
    times, found, quiet = [t for t, _ in points], [], 0.0
    for t in times[::2]:
        if t >= quiet and detect(metric, points[bisect_left(times, t - SPAN_S):bisect_left(times, t) + 1], t):
            found.append(t)
            quiet = t + 3600
    return found


def limit_alert(metric, points):
    low, high = LIMITS[metric]
    found, since, active = [], None, False
    for t, value in points:
        if (low is not None and value < low) or (high is not None and value > high):
            since = t if since is None else since
            if not active and t - since >= CONFIRM_S[metric]:
                active = True
                found.append(t)
        else:
            since, active = None, False
    return found


def one_step(metric, points):
    """The simplest idea: compare each reading with the one before."""
    found, quiet = [], 0.0
    for (_, a), (t, b) in zip(points, points[1:]):
        if t >= quiet and abs(b - a) >= DEFAULT_SUDDEN.change[metric]:
            found.append(t)
            quiet = t + 3600
    return found


METHODS = {"Thay đổi nhanh": fast_change, "Chỉ dùng ngưỡng": limit_alert, "So hai mẫu liền nhau": one_step}


def run(job):
    name, seed = job
    series = simulate(name, seed, LENGTH_S if name in EVENTS else 86400 // 2)
    return name, {method: {metric: rule(metric, points) for metric, points in series.items()} for method, rule in METHODS.items()}


def report(results, seeds) -> str:
    lines = [f"# Phát hiện thay đổi nhanh · {seeds} lần mỗi tình huống", "",
             "Dữ liệu giả lập, mẫu 5 giây, sự việc xảy ra ở giờ thứ 2. Chưa phải kết quả trên bể thật.", "",
             "## Bắt được bao nhiêu, sau bao lâu", "",
             "| Tình huống | " + " | ".join(METHODS) + " |", "|---|" + "---|" * len(METHODS)]
    for name, (label, metric, _, _) in EVENTS.items():
        cells = []
        for method in METHODS:
            delays = [next((t - START_S for t in r[method][metric] if t >= START_S), None) for r in results[name]]
            hits = [d for d in delays if d is not None]
            cells.append(f"{len(hits)}/{len(delays)}" + (f", {median(hits) / 60:.1f} phút".replace(".", ",") if hits else ""))
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines += ["", "## Báo nhầm khi không có chuyện gì (12 giờ mỗi lần)", "",
              "| Tình huống | " + " | ".join(METHODS) + " |", "|---|" + "---|" * len(METHODS)]
    for name, label in CALM.items():
        cells = [f"{sum(len(times) for r in results[name] for times in r[method].values())} lần trong {seeds * 12} giờ" for method in METHODS]
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    before = {method: sum(t < START_S for n in EVENTS for r in results[n] for times in r[method].values() for t in times) for method in METHODS}
    lines += ["", "Báo nhầm trước khi sự việc xảy ra: " + ", ".join(f"{m} {n} lần" for m, n in before.items()) + ".", ""]
    return "\n".join(lines)


def evaluate(seeds: int):
    jobs = [(name, FIRST_SEED + i) for name in (*EVENTS, *CALM) for i in range(seeds)]
    results = {name: [] for name in (*EVENTS, *CALM)}
    with ProcessPoolExecutor() as pool:
        for name, found in pool.map(run, jobs, chunksize=2):
            results[name].append(found)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=30)
    parser.add_argument("--out", type=Path)
    options = parser.parse_args()
    text = report(evaluate(options.seeds), options.seeds)
    print(text)
    if options.out:
        options.out.mkdir(parents=True, exist_ok=True)
        (options.out / "sudden_change.md").write_text(text, encoding="utf-8")
