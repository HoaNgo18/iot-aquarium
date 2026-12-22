"""Turn raw samples into trend forecasts and sensor-reliability findings.

Pure functions, no database: the API, the background early-warning job and the offline
evaluation all call analyze(). Input order does not matter, samples are sorted by measured
time first, so data uploaded late after a network outage gives the same answer.

Pipeline
1. Bin medians (5 or 15 minutes) remove isolated spikes.
2. Step detection separates sudden changes (water change, moved probe) from slow trends.
   A trend is only fitted on data after the last step.
3. Noise and frozen-signal checks decide whether a probe can be trusted.
4. Theil-Sen slope with a Mann-Kendall test finds the trend. The time to the limit comes from
   every line or heating/cooling curve that fits the data. A warning needs all of them to
   reach the limit, so a curve that levels off stays quiet.
"""
from bisect import bisect_left
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import exp, isfinite, log, sqrt
from statistics import median

METRICS = ("temperature", "ph", "clarity")


@dataclass(frozen=True)
class Sample:
    at: datetime
    temperature: float | None = None
    ph: float | None = None
    clarity: float | None = None
    ph_mv: float | None = None
    turbidity_mv: float | None = None


@dataclass(frozen=True)
class Window:
    length_s: int
    bin_s: int
    horizon_s: int


@dataclass(frozen=True)
class AnalysisConfig:
    # Two hours ahead. On the tuning seeds, three hours gained 20-40 minutes but also warned about
    # tanks that were only warming up to their set point or following the daily cycle.
    windows: tuple[Window, ...] = (Window(5400, 300, 7200), Window(21600, 900, 7200))
    min_bins: int = 8
    min_coverage: float = 0.6
    # Mann-Kendall z. 3.0 instead of 1.96: bins are autocorrelated and tested repeatedly.
    z_min: float = 3.0
    # Smallest change over the window that is worth reporting, well above probe noise.
    min_change: dict[str, float] = field(default_factory=lambda: {"temperature": 0.3, "ph": 0.1, "clarity": 4.0})
    step: dict[str, float] = field(default_factory=lambda: {"temperature": 0.6, "ph": 0.25, "clarity": 8.0})
    step_concentration: float = 0.7
    step_match_s: int = 900
    noise_floor: dict[str, float] = field(default_factory=lambda: {"temperature": 0.15, "ph": 0.08, "clarity": 3.0})
    noise_ratio: float = 4.0
    frozen_s: int = 900
    frozen_min_samples: int = 10
    fresh_s: int = 900
    # Per hour. A home tank cannot change faster than this, a probe that was just put in water can.
    max_rate: dict[str, float] = field(default_factory=lambda: {"temperature": 6.0, "ph": 1.0})
    segment_on_step: bool = True
    check_leveling: bool = True
    curve_taus_s: tuple[int, ...] = (28800, 14400, 7200, 3600)


DEFAULT_CONFIG = AnalysisConfig()


@dataclass(frozen=True)
class Limits:
    temperature: tuple[float | None, float | None]
    ph: tuple[float | None, float | None]
    clarity: tuple[float | None, float | None]


@dataclass(frozen=True)
class Forecast:
    limit: float
    direction: str  # "up" | "down"
    eta_s: float
    eta_low_s: float
    eta_high_s: float
    window_s: int


@dataclass(frozen=True)
class Step:
    metric: str
    at: datetime
    before: float
    after: float


@dataclass(frozen=True)
class Event:
    kind: str  # "multi" | "single"
    at: datetime
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class MetricAnalysis:
    current: float | None
    slope_per_hour: float | None
    trend: str  # "up" | "down" | "stable" | "unknown"
    outside: bool
    forecast: Forecast | None
    issues: tuple[str, ...]  # "noisy" | "frozen" | "moved" | "unsettled"

    @property
    def reliable(self) -> bool:
        return not self.issues


@dataclass(frozen=True)
class Analysis:
    at: datetime | None
    coverage: float
    metrics: dict[str, MetricAnalysis]
    events: tuple[Event, ...]


def bin_medians(points: list[tuple[float, float]], bin_s: int, end: float, length_s: float) -> list[tuple[float, float]]:
    """Median of each bin, aligned to `end` so the newest bin is always complete."""
    bins: dict[int, list[float]] = {}
    for t, value in points:
        index = int((end - t) // bin_s)
        if 0 <= index and end - t < length_s:
            bins.setdefault(index, []).append(value)
    return [(end - (index + 0.5) * bin_s, median(values)) for index, values in sorted(bins.items(), reverse=True)]


def theil_sen(points: list[tuple[float, float]]) -> tuple[float, float]:
    """Median pairwise slope and the tie-corrected Mann-Kendall z."""
    slopes = sorted((y2 - y1) / (x2 - x1)
                    for i, (x1, y1) in enumerate(points) for x2, y2 in points[i + 1:])
    n = len(points)
    score = sum((s > 0) - (s < 0) for s in slopes)
    ties: dict[float, int] = {}
    for _, y in points:
        ties[y] = ties.get(y, 0) + 1
    variance = (n * (n - 1) * (2 * n + 5) - sum(t * (t - 1) * (2 * t + 5) for t in ties.values())) / 18
    if variance <= 0:
        return 0.0, 0.0
    z = (score - (score > 0) + (score < 0)) / sqrt(variance)
    return median(slopes), z


def find_steps(metric: str, bins: list[tuple[float, float]], bin_s: int, config: AnalysisConfig) -> list[tuple[float, float, float]]:
    """Sudden level changes as (time, before, after). A ramp has no concentrated jump."""
    found: list[tuple[float, float, float, float]] = []
    for i in range(3, len(bins) - 4):
        group = bins[i - 3:i + 5]
        if group[-1][0] - group[0][0] > 8.5 * bin_s:
            continue  # An outage inside the group: the change may have been gradual.
        before = median(v for _, v in group[:3])
        after = median(v for _, v in group[5:])
        delta = after - before
        if abs(delta) < config.step[metric]:
            continue
        jump = max(abs(group[k + 2][1] - group[k][1]) for k in range(2, 5))
        spread = max(max(v for _, v in part) - min(v for _, v in part) for part in (group[:3], group[5:]))
        if jump < config.step_concentration * abs(delta) or spread > 0.5 * abs(delta):
            continue
        # The jump sits between the two bins with the largest difference.
        k = max(range(2, 5), key=lambda j: abs(group[j + 1][1] - group[j][1]))
        found.append(((group[k][0] + group[k + 1][0]) / 2, before, after, abs(delta)))
    # Neighbouring positions describe the same step: keep the largest one.
    steps: list[tuple[float, float, float, float]] = []
    for item in found:
        if steps and item[0] - steps[-1][0] <= 4 * bin_s:
            if item[3] > steps[-1][3]:
                steps[-1] = item
        else:
            steps.append(item)
    return [item[:3] for item in steps]


def is_noisy(metric: str, points: list[tuple[float, float]], end: float, config: AnalysisConfig) -> bool:
    """Sample-to-sample jitter in the last 30 minutes against the hours before."""
    recent, earlier = [], []
    for (t1, v1), (t2, v2) in zip(points, points[1:]):
        if t2 - t1 <= 120:
            (recent if end - t2 < 1800 else earlier).append(abs(v2 - v1))
    if len(recent) < 10 or len(earlier) < 30:
        return False
    jitter = median(recent)
    return jitter >= config.noise_floor[metric] and jitter >= config.noise_ratio * max(median(earlier), 1e-9)


def is_frozen(points: list[tuple[float, float]], end: float, config: AnalysisConfig) -> bool:
    """An ADC voltage always flickers. Exactly the same reading for a long time means a dead signal."""
    recent = [(t, v) for t, v in points if end - t <= config.frozen_s]
    return (len(recent) >= config.frozen_min_samples and recent[-1][0] - recent[0][0] >= 0.8 * config.frozen_s
            and len({v for _, v in recent}) == 1)


def _covered(bins: list[tuple[float, float]], bin_s: int, config: AnalysisConfig) -> bool:
    if len(bins) < config.min_bins:
        return False
    return len(bins) >= config.min_coverage * ((bins[-1][0] - bins[0][0]) / bin_s + 1)


def fit_trend(metric: str, points: list[tuple[float, float]], end: float, window: Window,
              config: AnalysisConfig) -> tuple[float, list[tuple[float, float]]] | None:
    """(slope per second, bins) when the trend is statistically and practically significant."""
    bins = bin_medians(points, window.bin_s, end, window.length_s)
    if not _covered(bins, window.bin_s, config) or end - bins[-1][0] > 2 * window.bin_s:
        return None
    slope, z = theil_sen(bins)
    if abs(z) < config.z_min or abs(slope) * (bins[-1][0] - bins[0][0]) < config.min_change[metric]:
        return None
    # The recent part describes where the water is heading now.
    recent = theil_sen(bins[len(bins) // 3:])[0]
    return (recent, bins) if recent * slope > 0 else None


def time_to_limit(bins: list[tuple[float, float]], level: float, limit: float,
                  config: AnalysisConfig) -> tuple[float, float, float] | None:
    """(best, shortest, longest) seconds to the limit over every curve that fits the data.

    Heating and cooling follow y = a + b * exp(-t / tau), a straight line is the case of a very
    long tau. Any curve within the 95% likelihood region is plausible. If one of them levels off
    before the limit, the data cannot support a warning yet.
    """
    recent = bins[len(bins) // 3:]
    start = recent[0][0]
    fits = []
    for tau in (None, *config.curve_taus_s) if config.check_leveling else (None,):
        xs = [t - start if tau is None else 1 - exp(-(t - start) / tau) for t, _ in recent]
        ys = [v for _, v in recent]
        mean_x, mean_y = sum(xs) / len(xs), sum(ys) / len(ys)
        b = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / sum((x - mean_x) ** 2 for x in xs)
        error = sum((y - mean_y - b * (x - mean_x)) ** 2 for x, y in zip(xs, ys))
        fits.append((error, tau, b))
    fits.sort(key=lambda item: item[0])
    allowed = fits[0][0] * (1 + 3.84 / max(1, len(recent) - 3)) + 1e-12
    distance = limit - level
    times = []
    for error, tau, b in fits:
        if error > allowed:
            break
        if b * distance <= 0:
            return None
        if tau is None:
            times.append(distance / b)
            continue
        remaining = b * exp(-(recent[-1][0] - start) / tau)
        if abs(remaining) <= abs(distance):
            return None
        times.append(-tau * log(1 - distance / remaining))
    return times[0], min(times), max(times)


def forecast_metric(trends: list[tuple[float, list[tuple[float, float]]] | None], level: float,
                    limits: tuple[float | None, float | None], config: AnalysisConfig) -> Forecast | None:
    best = None
    for window, trend in zip(config.windows, trends):
        if trend is None:
            continue
        slope, bins = trend
        limit = limits[1] if slope > 0 else limits[0]
        times = None if limit is None else time_to_limit(bins, level, limit, config)
        if times is None or times[0] > window.horizon_s or (best and best.eta_s <= times[0]):
            continue
        best = Forecast(limit, "up" if slope > 0 else "down", *times, window.length_s)
    return best


def analyze(samples: Iterable[Sample], limits: Limits, config: AnalysisConfig = DEFAULT_CONFIG) -> Analysis:
    ordered = sorted(samples, key=lambda s: s.at)
    if not ordered:
        return Analysis(None, 0.0, {m: MetricAnalysis(None, None, "unknown", False, None, ()) for m in METRICS}, ())
    start = ordered[0].at
    end = (ordered[-1].at - start).total_seconds() + 1e-3
    short = config.windows[0]

    def series(name: str) -> list[tuple[float, float]]:
        return [((s.at - start).total_seconds(), v) for s in ordered
                if (v := getattr(s, name)) is not None and isfinite(v)]

    raw = {metric: series(metric) for metric in METRICS}
    signals = {"ph": series("ph_mv"), "clarity": series("turbidity_mv")}
    steps: list[Step] = []
    for metric in METRICS:
        bins = bin_medians(raw[metric], short.bin_s, end, end + short.bin_s)
        steps += [Step(metric, start + timedelta(seconds=t), before, after)
                  for t, before, after in find_steps(metric, bins, short.bin_s, config)]
    events = _group_steps(steps, config)

    results = {}
    for metric in METRICS:
        points = raw[metric]
        fresh = bool(points) and end - points[-1][0] <= config.fresh_s
        own_steps = [s for s in steps if s.metric == metric]
        if config.segment_on_step and own_steps:
            # Skip two bins: the transition itself is not a trend.
            resume = (own_steps[-1].at - start).total_seconds() + 2 * short.bin_s
            points = points[bisect_left(points, (resume, float("-inf"))):]
        issues = []
        if fresh and is_noisy(metric, raw[metric], end, config):
            issues.append("noisy")
        if fresh and is_frozen(signals.get(metric, []), end, config):
            issues.append("frozen")
        if any(e.kind == "single" and e.steps[0].metric == metric and metric != "temperature"
               and (ordered[-1].at - e.at).total_seconds() <= 21600 for e in events):
            issues.append("moved")
        if not fresh or not points:
            results[metric] = MetricAnalysis(None, None, "unknown", False, None, tuple(issues))
            continue
        level = median(v for t, v in points if points[-1][0] - t <= short.bin_s)
        low, high = getattr(limits, metric)
        outside = (low is not None and level < low) or (high is not None and level > high)
        trends = [fit_trend(metric, points, end, window, config) for window in config.windows]
        known = [_covered(bin_medians(points, w.bin_s, end, w.length_s), w.bin_s, config) for w in config.windows]
        slope = next((t[0] for t in trends if t), None)
        if slope is not None and abs(slope) * 3600 > config.max_rate.get(metric, float("inf")):
            issues.append("unsettled")
        trend = "unknown" if not any(known) else "stable" if slope is None else "up" if slope > 0 else "down"
        forecast = None
        if not issues and not outside:
            forecast = forecast_metric(trends, level, (low, high), config)
        results[metric] = MetricAnalysis(level, None if slope is None else slope * 3600, trend, outside,
                                         forecast, tuple(issues))

    recent = [(s.at - start).total_seconds() for s in ordered]
    span = min(end, config.windows[-1].length_s)
    slots = {int((end - t) // short.bin_s) for t in recent if end - t < span}
    return Analysis(ordered[-1].at, min(1.0, len(slots) / max(1, span / short.bin_s)), results, events)


def _group_steps(steps: list[Step], config: AnalysisConfig) -> tuple[Event, ...]:
    groups: list[list[Step]] = []
    for step in sorted(steps, key=lambda s: s.at):
        if groups and (step.at - groups[-1][0].at).total_seconds() <= config.step_match_s:
            groups[-1].append(step)
        else:
            groups.append([step])
    return tuple(Event("multi" if len({s.metric for s in group}) > 1 else "single", group[0].at, tuple(group))
                 for group in groups)
