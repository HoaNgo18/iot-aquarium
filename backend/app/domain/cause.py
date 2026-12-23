"""Decide whether the water changed or a probe did, from what the three probes did together.

Naive Bayes over a few yes/no observations. The table below states how often each observation is
expected for each cause. The numbers are first estimates from how the probes work, to be replaced
by counts from labelled trials. An observation that cannot be made yet is left out, so the answer
starts careful and gets firmer as minutes pass.
"""
from dataclasses import dataclass
from statistics import median

Point = tuple[float, float | None]  # None: the board reported, this probe did not

CAUSES = ("water_change", "lifted", "loose", "dirty", "water")
PROBE = {"lifted", "loose", "dirty"}
SURE = 0.75

# Before looking at the shape: how likely each cause is when this metric moved.
PRIOR = {
    "temperature": {"water_change": 0.3, "lifted": 0.3, "loose": 0.1, "dirty": 0.0, "water": 0.3},
    "ph": {"water_change": 0.3, "lifted": 0.25, "loose": 0.15, "dirty": 0.05, "water": 0.25},
    "clarity": {"water_change": 0.2, "lifted": 0.2, "loose": 0.1, "dirty": 0.25, "water": 0.25},
}
EXPECTED = {
    #            water_change, lifted, loose, dirty, water
    "together": (0.85, 0.90, 0.05, 0.05, 0.05),
    "abrupt": (0.10, 0.70, 0.70, 0.50, 0.05),  # Most of it within 20 seconds
    "shaky": (0.15, 0.60, 0.85, 0.35, 0.10),  # Much noisier than before
    "gaps": (0.02, 0.05, 0.60, 0.02, 0.02),
    "returned": (0.03, 0.75, 0.50, 0.25, 0.05),
}


@dataclass(frozen=True)
class Verdict:
    cause: str
    share: float
    runner_up: str
    seen: dict[str, bool]

    @property
    def sure(self) -> bool:
        return self.share >= SURE

    @property
    def is_probe(self) -> bool:
        return self.cause in PROBE


def _values(points: list[Point], start: float, end: float) -> list[float]:
    return [v for t, v in points if start <= t <= end and v is not None]


def _jitter(points: list[Point], start: float, end: float) -> float | None:
    values = _values(points, start, end)
    return median(abs(b - a) for a, b in zip(values, values[1:])) if len(values) >= 8 else None


def onset(points: list[Point], before: float, size: float, start: float) -> float | None:
    """When the reading left its old level: the first of three readings in a row beyond a quarter of the change."""
    known = [(t, v) for t, v in points if t >= start and v is not None]
    for (t, a), (_, b), (_, c) in zip(known, known[1:], known[2:]):
        if all(abs(v - before) >= size / 4 for v in (a, b, c)):
            return t
    return None


def observe(metric: str, series: dict[str, list[Point]], size: dict[str, float], began: float, now: float) -> dict[str, bool]:
    """`began`: a moment shortly before the change. `size`: the smallest change that matters, per metric."""
    seen: dict[str, bool] = {}
    points = series[metric]
    base = _values(points, began - 600, began)
    if len(base) < 8:
        return seen
    before = median(base)
    left = onset(points, before, size[metric], began)
    if left is None:
        return seen
    others = []
    for other in series:
        level = _values(series[other], began - 600, began)
        if other != metric and len(level) >= 8:
            # Half the size is enough here: the first probe already told that something happened.
            at = onset(series[other], median(level), 2 * size[other], began)
            others.append(at is not None and abs(at - left) <= 180)
    if any(others):
        seen["together"] = True
    elif others and now - left >= 60:
        seen["together"] = False

    after = _values(points, left, left + 180)
    if len(after) >= 5:
        moved = max(after, key=lambda v: abs(v - before)) - before
        early = _values(points, left, left + 20)
        seen["abrupt"] = bool(early) and abs(median(early) - before) >= 0.6 * abs(moved)
    calm, recent = _jitter(points, began - 600, began), _jitter(points, max(left + 20, now - 180), now)
    if calm is not None and recent is not None:
        seen["shaky"] = recent >= 2.5 * max(calm, size[metric] / 100)
    rows = [v for t, v in points if t >= left]
    if len(rows) >= 10:
        seen["gaps"] = sum(v is None for v in rows) >= 0.1 * len(rows)
    latest = _values(points, now - 50, now)
    if len(latest) >= 5 and now - left >= 60:
        if abs(median(latest) - before) <= 0.4 * size[metric]:
            seen["returned"] = True
        elif now - left >= 900:
            seen["returned"] = False
    return seen


def decide(metric: str, seen: dict[str, bool]) -> Verdict:
    weights = dict(PRIOR[metric])
    for name, value in seen.items():
        for cause, chance in zip(CAUSES, EXPECTED[name]):
            weights[cause] *= chance if value else 1 - chance
    total = sum(weights.values())
    first, second = sorted(weights, key=weights.get, reverse=True)[:2]
    return Verdict(first, weights[first] / total, second, seen)
