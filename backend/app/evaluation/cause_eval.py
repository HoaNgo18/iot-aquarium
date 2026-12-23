"""How often is the right cause chosen? Synthetic trials, answered 1, 5 and 20 minutes after the change.

python -m app.evaluation.cause_eval --seeds 100 --out ../docs/results
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import math
from pathlib import Path
import random

from app.domain.cause import CAUSES, PROBE, decide, observe
from app.domain.sudden_change import DEFAULT_SUDDEN, detect

STEP_S, START_S, FIRST_SEED = 5, 1200, 20270401
NOISE = {"temperature": 0.05, "ph": 0.03, "clarity": 1.5}
NAMES = {"water_change": "Thay nước", "lifted": "Đầu dò bị nhấc ra", "loose": "Dây lỏng", "dirty": "Đầu dò bám bẩn, bọt khí",
         "water": "Nước đổi thật"}
AFTER = (0, 240, 1140)  # Seconds after the alert


def simulate(cause: str, seed: int):
    """Shapes come from how the parts behave, and are drawn wide on purpose. They do not use the table in domain/cause.py."""
    rng = random.Random(f"{cause}-{seed}")
    base = {"temperature": rng.uniform(25, 27), "ph": rng.uniform(7, 7.4), "clarity": rng.uniform(85, 98)}
    sign = lambda: rng.choice((-1, 1))
    metric, gone, size, take = rng.choice(list(base)), rng.uniform(180, 1200), {}, rng.uniform(60, 360)
    shake = {m: 1.0 for m in base}
    if cause == "water_change":
        size = {"temperature": sign() * rng.uniform(0.8, 3), "ph": sign() * rng.uniform(0.15, 0.6), "clarity": -rng.uniform(0, 18)}
        shake["clarity"] = rng.uniform(1, 2.5)
    elif cause == "lifted":
        size = {"temperature": -rng.uniform(1, 6), "ph": sign() * rng.uniform(0.3, 1.5), "clarity": sign() * rng.uniform(5, 40)}
        shake = {"temperature": 1.0, "ph": rng.uniform(1, 6), "clarity": rng.uniform(1, 3)}
    elif cause == "loose":
        size = {metric: sign() * rng.uniform(2, 6) * DEFAULT_SUDDEN.change[metric]}
    elif cause == "dirty":
        metric, take = "clarity", rng.uniform(5, 90)
        size, shake["clarity"] = {"clarity": -rng.uniform(14, 40)}, rng.uniform(1, 4)
    else:
        size = {metric: {"temperature": sign() * rng.uniform(1.2, 3), "ph": sign() * rng.uniform(0.35, 0.8),
                         "clarity": -rng.uniform(15, 35)}[metric]}
        take = {"temperature": rng.uniform(1200, 2400), "ph": rng.uniform(60, 480), "clarity": rng.uniform(60, 300)}[metric]
        shake["clarity"] = rng.uniform(1, 3) if metric == "clarity" else 1
    lag = {"temperature": rng.uniform(40, 200), "ph": rng.uniform(5, 40), "clarity": 2}  # Probe response when moved into air
    touch = rng.uniform(0.3, 0.8)  # Share of the time a loose wire has contact
    series = {m: [] for m in base}
    for t in range(0, START_S + 3600, STEP_S):
        since = t - START_S
        for m in base:
            value, spread = base[m], NOISE[m]
            if since > 0 and m in size:
                spread *= shake[m]
                if cause == "lifted":
                    held = 1 - math.exp(-min(since, gone) / lag[m])
                    value += size[m] * (held if since <= gone else held * math.exp(-(since - gone) / 20))
                    spread = spread if since <= gone else NOISE[m]
                elif cause == "loose":
                    contact = rng.random()
                    if contact > touch + 0.5 * (1 - touch):
                        series[m].append((float(t), None))
                        continue
                    value += size[m] * rng.uniform(0.3, 1.2) if contact > touch * 0.6 else 0
                else:
                    value += size[m] * min(1, since / take)
            series[m].append((float(t), value + rng.gauss(0, spread)))
    return series


def run(job):
    cause, seed = job
    series = simulate(cause, seed)
    known = {m: [(t, v) for t, v in points if v is not None] for m, points in series.items()}
    for now in range(START_S, START_S + 3000, 2 * STEP_S):
        for metric, points in known.items():
            change = detect(metric, [p for p in points if now - 960 <= p[0] <= now], float(now))
            if change:
                began = now - change.seconds
                answers = [decide(metric, observe(metric, {m: [p for p in s if p[0] <= now + later] for m, s in series.items()},
                                                  DEFAULT_SUDDEN.change, began, now + later)) for later in AFTER]
                return cause, answers
    return cause, None


def report(results, seeds: int) -> str:
    lines = [f"# Chọn nguyên nhân: nước hay đầu dò · {seeds} lần mỗi loại", "",
             "Dữ liệu giả lập, hình dạng tín hiệu là giả định. Cần thay bằng kết quả thử trên chậu nước thật.", "",
             "| Lúc trả lời | Đúng nguyên nhân | Đúng nước hay đầu dò | Khi hệ thống nói chắc | Đúng khi nói chắc |", "|---|---|---|---|---|"]
    found = [(cause, answers) for cause, answers in results if answers]
    share = lambda part, whole: f"{100 * part / max(1, whole):.0f}%"
    for i, name in enumerate(("Ngay khi báo", "Sau 4 phút", "Sau 19 phút")):
        rows = [(cause, answers[i]) for cause, answers in found]
        sure = [(c, v) for c, v in rows if v.sure]
        side = lambda items: sum((c in PROBE) == v.is_probe for c, v in items)
        lines.append(f"| {name} | {share(sum(c == v.cause for c, v in rows), len(rows))} | {share(side(rows), len(rows))} | "
                     f"{share(len(sure), len(rows))} | {share(side(sure), len(sure))} |")
    lines += ["", f"Bắt được {len(found)}/{len(results)} sự việc.", "", "## Trả lời sau 19 phút, theo từng loại", "",
              "| Thực tế | " + " | ".join(NAMES[c] for c in CAUSES) + " |", "|---|" + "---|" * len(CAUSES)]
    for cause in CAUSES:
        count = Counter(answers[-1].cause for c, answers in found if c == cause)
        lines.append(f"| {NAMES[cause]} | " + " | ".join(str(count[c]) for c in CAUSES) + " |")
    return "\n".join([*lines, ""])


def evaluate(seeds: int):
    with ProcessPoolExecutor() as pool:
        return list(pool.map(run, [(c, FIRST_SEED + i) for c in CAUSES for i in range(seeds)], chunksize=10))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=100)
    parser.add_argument("--out", type=Path)
    options = parser.parse_args()
    text = report(evaluate(options.seeds), options.seeds)
    print(text)
    if options.out:
        (options.out / "cause.md").write_text(text, encoding="utf-8")
