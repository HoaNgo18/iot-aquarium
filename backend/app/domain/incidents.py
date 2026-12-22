"""Incident presentation and immutable threshold snapshots."""
def category(alert_type):
    if alert_type == "offline": return "connectivity"
    if alert_type.startswith("sensor_error"): return "sensor"
    return "water"

def metric_for(alert_type):
    return {"temperature":"temperature_c", "ph":"ph", "turbidity":"turbidity_pct", "clarity":"clarity_pct",
            "forecast_temperature":"temperature_c", "forecast_ph":"ph", "forecast_clarity":"clarity_pct",
            "sensor_error_temperature":"temperature_c", "sensor_error_ph":"ph", "sensor_error_clarity":"clarity_pct"}.get(alert_type)

def excursion(value,low,high):
    return max((low-value) if low is not None else 0, (value-high) if high is not None else 0, 0)
