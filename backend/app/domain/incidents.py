"""Incident presentation and immutable threshold snapshots."""
def category(alert_type):
    if alert_type == "offline": return "connectivity"
    if alert_type.startswith("sensor_error"): return "sensor"
    return "water"

EARLY = ("forecast_", "unusual_", "sudden_")  # Raised before a limit is crossed


def water_metric(alert_type):
    """temperature, ph or clarity for any water alert, early or not."""
    for prefix in EARLY:
        alert_type = alert_type.removeprefix(prefix)
    return "clarity" if alert_type == "turbidity" else alert_type


def metric_for(alert_type):
    return {"temperature":"temperature_c", "ph":"ph", "turbidity":"turbidity_pct", "clarity":"clarity_pct",
            "forecast_temperature":"temperature_c", "forecast_ph":"ph", "forecast_clarity":"clarity_pct",
            "unusual_temperature":"temperature_c", "unusual_ph":"ph", "unusual_clarity":"clarity_pct",
            "sudden_temperature":"temperature_c", "sudden_ph":"ph", "sudden_clarity":"clarity_pct",
            "sensor_error_temperature":"temperature_c", "sensor_error_ph":"ph", "sensor_error_clarity":"clarity_pct"}.get(alert_type)

def excursion(value,low,high):
    return max((low-value) if low is not None else 0, (value-high) if high is not None else 0, 0)


SUDDEN_DELAY_SECONDS = 15  # Probes react at different speeds: wait a moment and tell all of them in one message.
SENSOR_DELAY_SECONDS = 60  # A probe being moved loses a reading or two. Skipped if it recovers by then.


def notify_delay_seconds(alert_type: str, offline_delay: float) -> float:
    """How long Telegram and Web Push wait before telling about a new alert."""
    if alert_type == "offline":
        return offline_delay  # A short Wi-Fi drop ends before the message is sent.
    if alert_type.startswith("sudden_"):
        return SUDDEN_DELAY_SECONDS
    return SENSOR_DELAY_SECONDS if category(alert_type) == "sensor" else 0
