"""Learn what is usual for one tank at each time of day, and notice when it stops being usual.

Fixed limits are the same for every tank. A tank that always sits at 26 °C at night and is 24 °C
tonight is still inside 22-30 °C, yet something changed. Pure functions, no database.

1. Half-hour medians of the last seven days, at the same time of day (one slot either side).
2. Expected value: the median over those days, so one odd day does not move it.
3. Allowed deviation: how far each past day was from the median of the other days. A tank in a
   room with changing weather gets a wider band than a tank with a steady heater.
4. Unusual: one full hour outside the band, always on the same side.
"""
from dataclasses import dataclass, field
from statistics import median

SLOT_S = 1800
SLOTS_PER_DAY = 86400 // SLOT_S


@dataclass(frozen=True)
class RhythmConfig:
    days: int = 7
    min_days: int = 4
    day_coverage: float = 0.5
    # Smallest deviation worth telling someone about, well above probe noise.
    min_change: dict[str, float] = field(default_factory=lambda: {"temperature": 0.8, "ph": 0.2, "clarity": 8.0})
    quantile: float = 0.9
    margin: float = 2.0
    recent_bin_s: int = 900
    recent_bins: int = 4
    by_time_of_day: bool = True  # False only in the evaluation, to measure what the daily profile adds.


DEFAULT_RHYTHM = RhythmConfig()


@dataclass(frozen=True)
class Usual:
    days: int  # Usable days so far
    ready: bool
    expected: float | None = None
    low: float | None = None
    high: float | None = None
    direction: str | None = None  # "up" | "down" when unusual now


def slot_medians(points: list[tuple[float, float]]) -> dict[int, float]:
    """(epoch seconds, value) to a median per half-hour slot."""
    slots: dict[int, list[float]] = {}
    for t, value in points:
        slots.setdefault(int(t // SLOT_S), []).append(value)
    return {slot: median(values) for slot, values in slots.items()}


def _day(slots: dict[int, float], last: int, back: int) -> dict[int, float]:
    """Slots of the 24 hours that end `back` days before `last`, keyed by time of day."""
    end = last - back * SLOTS_PER_DAY
    return {n % SLOTS_PER_DAY: slots[n] for n in range(end - SLOTS_PER_DAY + 1, end + 1) if n in slots}


def _centre(days: list[dict[int, float]], slot: int, config: RhythmConfig) -> float | None:
    if not config.by_time_of_day:
        values = [v for day in days for v in day.values()]
    else:
        values = [day[s % SLOTS_PER_DAY] for day in days for s in (slot - 1, slot, slot + 1) if s % SLOTS_PER_DAY in day]
    return median(values) if values else None


def usual_now(metric: str, slots: dict[int, float], recent: list[tuple[float, float]], now: float,
              config: RhythmConfig = DEFAULT_RHYTHM) -> Usual:
    """`slots` may include today; only slots at least 24 hours old describe what is usual."""
    last = int(now // SLOT_S)
    days = [day for back in range(1, config.days + 1)
            if len(day := _day(slots, last, back)) >= config.day_coverage * SLOTS_PER_DAY]
    if len(days) < config.min_days:
        return Usual(len(days), False)

    typical = []
    for i, day in enumerate(days):
        others = days[:i] + days[i + 1:]
        level = None if config.by_time_of_day else _centre(others, 0, config)
        gaps = sorted(abs(v - c) for slot, v in day.items()
                      if (c := level if level is not None else _centre(others, slot, config)) is not None)
        typical.append(gaps[int(config.quantile * (len(gaps) - 1))])
    # With enough days, one abnormal day must not widen the band.
    typical.sort()
    spread = typical[-2] if len(typical) >= 5 else typical[-1]
    allowed = max(config.min_change[metric], config.margin * spread)

    expected = _centre(days, last % SLOTS_PER_DAY, config)
    if expected is None:
        return Usual(len(days), False)
    bins: dict[int, list[float]] = {}
    for t, value in recent:
        index = int((now - t) // config.recent_bin_s)
        if 0 <= index < config.recent_bins:
            bins.setdefault(index, []).append(value)
    sides = set()
    for index in range(config.recent_bins):
        centre = _centre(days, int((now - (index + 0.5) * config.recent_bin_s) // SLOT_S) % SLOTS_PER_DAY, config)
        if index not in bins or centre is None:
            sides.add(None)
            continue
        gap = median(bins[index]) - centre
        sides.add("up" if gap > allowed else "down" if gap < -allowed else None)
    return Usual(len(days), True, expected, expected - allowed, expected + allowed,
                 next(iter(sides)) if len(sides) == 1 else None)
