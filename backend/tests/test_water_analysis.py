from datetime import datetime, timedelta, timezone
import math
import random

import pytest

from app.domain.advice import CareAction, event_text, suggestions
from app.domain.early_warning import WarningState, advance_warning
from app.domain.water_analysis import Limits, Sample, analyze, find_steps, theil_sen, DEFAULT_CONFIG

START = datetime(2027, 1, 1, tzinfo=timezone.utc)
LIMITS = Limits((22, 30), (6.5, 8.5), (70, None))


def tank(hours=6, *, temperature=lambda h: 27.0, ph=lambda h: 7.3, clarity=lambda h: 94.0, step_s=30, noise=1.0, seed=1):
    rng = random.Random(seed)
    rows = []
    for t in range(0, int(hours * 3600), step_s):
        h = t / 3600
        p = ph(h) + rng.gauss(0, 0.03 * noise)
        c = clarity(h) + rng.gauss(0, noise)
        rows.append(Sample(START + timedelta(seconds=t), temperature(h) + rng.gauss(0, 0.05 * noise), p, c, 1200 + 170 * (p - 7), 14 * c))
    return rows


def test_trend_statistics_match_known_line_and_ignore_an_outlier():
    slope, z = theil_sen([(x, 2 * x) for x in range(10)])
    assert slope == 2 and z == pytest.approx(44 / math.sqrt(125))
    assert theil_sen([(x, 2 * x if x != 4 else 100) for x in range(10)])[0] == pytest.approx(2, abs=0.1)
    assert theil_sen([(x, 5) for x in range(10)]) == (0, 0)


def test_forecast_time_matches_a_steady_decline():
    # pH reaches 6.5 after 8 h. The data ends at 7 h.
    result = analyze(tank(7, ph=lambda h: 7.3 - 0.1 * h), LIMITS).metrics["ph"]
    assert result.trend == "down" and result.slope_per_hour == pytest.approx(-0.1, abs=0.03)
    assert result.forecast.limit == 6.5
    assert result.forecast.eta_s == pytest.approx(3600, rel=0.35)
    assert result.forecast.eta_low_s <= result.forecast.eta_s <= result.forecast.eta_high_s


def test_curve_that_settles_below_the_limit_does_not_warn():
    result = analyze(tank(6, temperature=lambda h: 26 + 3 * (1 - math.exp(-h / 1.5))), LIMITS)
    assert result.metrics["temperature"].forecast is None


def test_order_and_late_samples_do_not_change_the_result():
    rows = tank(7, ph=lambda h: 7.3 - 0.1 * h)
    shuffled = rows[:300] + rows[500:] + rows[300:500]
    assert analyze(shuffled, LIMITS) == analyze(rows, LIMITS)


def test_isolated_spikes_are_ignored():
    rows = tank()
    rows[100:101] = [Sample(rows[100].at, 85.0, 3.0, 10.0, 500, 200)]
    result = analyze(rows, LIMITS)
    assert not result.events and all(m.reliable and m.forecast is None for m in result.metrics.values())


def test_water_change_is_one_event_and_not_a_trend():
    result = analyze(tank(temperature=lambda h: 27 if h < 4 else 25, ph=lambda h: 7 if h < 4 else 7.5), LIMITS)
    assert [e.kind for e in result.events] == ["multi"]
    assert abs((result.events[0].at - START).total_seconds() - 4 * 3600) <= 600
    assert all(m.reliable and m.forecast is None for m in result.metrics.values())
    text = event_text(result.events[0], [CareAction("water_change", START + timedelta(hours=4, minutes=10))])
    assert "thay nước bạn đã ghi" in text


def test_ramp_is_not_a_step():
    bins = [(i * 300.0, 27 + 0.25 * i) for i in range(24)]
    assert find_steps("temperature", bins, 300, DEFAULT_CONFIG) == []


@pytest.mark.parametrize("issue", ["noisy", "frozen", "moved"])
def test_sensor_faults_block_the_forecast(issue):
    rng = random.Random(3)
    rows = []
    for row in tank(6):
        h = (row.at - START).total_seconds() / 3600
        if h >= 4:
            ph = {"noisy": row.ph + rng.gauss(0, 0.3), "frozen": 7.31, "moved": row.ph - 0.6}[issue]
            row = Sample(row.at, row.temperature, ph, row.clarity, 1200 + 170 * (ph - 7), row.turbidity_mv)
        rows.append(row)
    result = analyze(rows, LIMITS)
    assert issue in result.metrics["ph"].issues and result.metrics["ph"].forecast is None
    assert result.metrics["temperature"].reliable
    assert "ầu dò" in suggestions("ph", "down", result, [])[0].cause


def test_empty_short_and_null_input():
    assert analyze([], LIMITS).at is None
    result = analyze([Sample(START + timedelta(seconds=30 * i), 27.0) for i in range(20)], LIMITS)
    assert result.metrics["temperature"].trend == "unknown" and result.metrics["ph"].current is None


def test_offline_logging_at_one_minute_still_forecasts():
    result = analyze(tank(7, ph=lambda h: 7.3 - 0.1 * h, step_s=60), LIMITS)
    assert result.metrics["ph"].forecast is not None


def test_warning_needs_repetition_and_survives_short_dropouts():
    state, events = WarningState(), []
    for minute, predicted in [(0, True), (5, False), (10, True), (15, True), (20, False), (30, True), (35, False), (45, False), (55, False)]:
        state, event = advance_warning(state, predicted, START + timedelta(minutes=minute))
        events.append(event)
    assert events == [None, None, None, "opened", None, None, None, None, "closed"]
