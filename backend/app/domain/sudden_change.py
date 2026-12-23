"""Find a fast change within minutes, long before a limit is crossed.

Pure functions, no database: ingest and the offline evaluation both call detect().

1. Level now = median of the last 50 seconds, so a bubble or a short knock changes nothing.
2. Compare it with the level 3, 6, 10, 15 and 60 minutes ago. A water change shows at 3 minutes,
   a broken heater in a cold room within the hour.
3. The change must be large for the metric and well above this probe's own noise.
4. The levels up to 15 minutes ago must agree. A probe lifted out and put back returns to its old value,
   which differs from 3 minutes ago but not from 15, so it is not reported a second time.
"""
from dataclasses import dataclass, field
from statistics import median

Point = tuple[float, float]


@dataclass(frozen=True)
class SuddenConfig:
    recent_s: float = 50
    held_s: float = 80
    min_recent: int = 5
    lags_s: tuple[int, ...] = (180, 360, 600, 900, 3600)
    agree_up_to_s: int = 900  # An hour ago the water may have been on its way up or down.
    around_s: float = 30
    min_around: int = 3
    # Less history than this is a probe that was just plugged in and is still settling.
    min_history_s: int = 360
    # Smallest change worth a message. Slower changes belong to the forecast.
    change: dict[str, float] = field(default_factory=lambda: {"temperature": 1.0, "ph": 0.3, "clarity": 12.0})
    noise_ratio: float = 5.0
    agree: float = 0.5
    settled: float = 0.3


DEFAULT_SUDDEN = SuddenConfig()
SPAN_S = max(DEFAULT_SUDDEN.lags_s) + DEFAULT_SUDDEN.around_s


@dataclass(frozen=True)
class Change:
    before: float
    after: float
    seconds: int
    gradual: bool  # Still moving steadily, so the time to a limit can be estimated

    @property
    def direction(self) -> str:
        return "up" if self.after > self.before else "down"

    def seconds_to(self, limit: float | None) -> float | None:
        if limit is None or not self.gradual:
            return None
        left = (limit - self.after) / (self.after - self.before) * self.seconds
        return left if left > 0 else None


def level_now(points: list[Point], now: float, config: SuddenConfig = DEFAULT_SUDDEN) -> float | None:
    values = [v for t, v in points if 0 <= now - t <= config.recent_s]
    return median(values) if len(values) >= config.min_recent else None


def _levels(points: list[Point], now: float, config: SuddenConfig) -> dict[int, float]:
    levels = {}
    for lag in config.lags_s:
        values = [v for t, v in points if abs(now - lag - t) <= config.around_s]
        if len(values) >= config.min_around:
            levels[lag] = median(values)
    return levels


def detect(metric: str, points: list[Point], now: float, config: SuddenConfig = DEFAULT_SUDDEN) -> Change | None:
    """Points are (seconds, value) in time order."""
    level, levels = level_now(points, now, config), _levels(points, now, config)
    if level is None or not levels or max(levels) < config.min_history_s:
        return None
    jitter = median(abs(b - a) for (_, a), (_, b) in zip(points, points[1:]))
    needed = max(config.change[metric], config.noise_ratio * jitter)
    for lag, before in levels.items():
        delta = level - before
        if abs(delta) < needed or (metric == "clarity" and delta > 0):  # Clearer water is good news.
            continue
        if any((level - older) * (1 if delta > 0 else -1) < config.agree * needed
               for other, older in levels.items() if lag < other <= config.agree_up_to_s):
            return None
        middle = [v for t, v in points if abs(now - lag / 2 - t) <= config.around_s]
        share = (median(middle) - before) / delta if len(middle) >= config.min_around else 0
        gradual = 0.25 <= share <= 0.75
        if not gradual:  # Tank water cannot jump, a touched probe can: such a change has to last longer.
            held = [v for t, v in points if 0 <= now - t <= config.held_s]
            if abs(median(held) - before) < needed:
                return None
        return Change(before, level, lag, gradual)
    return None


def is_settled(metric: str, points: list[Point], now: float, before: float | None,
               config: SuddenConfig = DEFAULT_SUDDEN) -> bool:
    """The level stopped moving, or went back to where it was."""
    level, near = level_now(points, now, config), config.settled * config.change[metric]
    if level is None:
        return False
    if before is not None and abs(level - before) <= near:
        return True
    levels = _levels(points, now, config)
    return all(lag in levels and abs(level - levels[lag]) <= near for lag in config.lags_s[:2])
