"""Rule-based explanations. Each suggestion states the observation behind it; none is a diagnosis."""
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.domain.cause import Verdict
from app.domain.water_analysis import Analysis, Event, MetricAnalysis

NAMES = {"temperature": "Nhiệt độ", "ph": "pH", "clarity": "Độ trong"}
ISSUES = {
    "noisy": "Số đo dao động mạnh hơn hẳn lúc trước, thường do dây hoặc đầu nối lỏng.",
    "frozen": "Tín hiệu đứng yên hoàn toàn, đầu dò có thể không còn đo thật.",
    "unsettled": "Số đo đang đổi nhanh hơn nước bể thật, thường do đầu dò vừa được cắm hoặc nhấc ra và chưa ổn định.",
    "moved": "Chỉ riêng chỉ số này nhảy đột ngột, có thể đầu dò bị dịch chuyển, bám bẩn hoặc mới hiệu chuẩn.",
}
CARE = {"water_change": "thay nước", "heater_adjust": "chỉnh máy sưởi", "clean_probe": "vệ sinh đầu dò",
        "recalibrate": "hiệu chuẩn lại", "feeding_change": "đổi lượng thức ăn", "filter_clean": "vệ sinh lọc",
        "other": "việc khác"}
GRADUAL = {
    ("temperature", "up"): ("Máy sưởi chạy liên tục hoặc phòng đang nóng lên",
                            "Xem đèn máy sưởi có tắt khi đủ nhiệt không, và tránh nắng chiếu vào bể."),
    ("temperature", "down"): ("Máy sưởi không chạy hoặc phòng đang lạnh đi",
                              "Xem máy sưởi có điện không. Rút điện máy sưởi trước khi cho tay vào bể, rồi xem nó còn ngập trong nước không."),
    ("ph", "down"): ("Chất thải và thức ăn thừa tích tụ, hoặc nước ít chất đệm",
                     "Hút cặn, giảm lượng thức ăn. Nếu thay nước, thay từng phần nhỏ để pH không đổi đột ngột."),
    ("ph", "up"): ("Nước mới có pH cao, đá hoặc san hô tan ra, hoặc cây quang hợp mạnh ban ngày",
                   "Đo pH nước máy đã để lắng và xem pH có hạ lại vào ban đêm không."),
    ("clarity", "down"): ("Lọc yếu dần, nhiều cặn, hoặc mặt đầu dò bám bẩn",
                          "Lau nhẹ đầu dò trước. Nếu nước vẫn đục thì kiểm tra bông lọc và lượng thức ăn."),
}

SUDDEN = {
    ("temperature", "down"): ("Vừa thêm nước lạnh, máy sưởi mất điện, hoặc đầu dò bị nhấc khỏi nước",
                              "Xem đầu dò còn ngập trong nước không. Kiểm tra máy sưởi và nguồn điện."),
    ("temperature", "up"): ("Vừa thêm nước ấm, máy sưởi không tự ngắt, hoặc đầu dò chạm vào máy sưởi",
                            "Xem máy sưởi có tắt khi đủ nhiệt không. Nếu nước vẫn nóng lên thì rút điện máy sưởi."),
    ("ph", "down"): ("Vừa thêm nước hoặc hóa chất, CO2 tăng, hoặc đầu dò pH bị dịch chuyển",
                     "Xem vừa cho gì vào bể không và đầu dò còn ngập không. Chưa nên tự chỉnh pH ngay."),
    ("ph", "up"): ("Vừa thêm nước hoặc hóa chất, hoặc đầu dò pH bị dịch chuyển",
                   "Xem vừa cho gì vào bể không và đầu dò còn ngập không. Chưa nên tự chỉnh pH ngay."),
    ("clarity", "down"): ("Cặn bị khuấy lên, cho ăn nhiều, hoặc bọt khí bám vào đầu dò",
                          "Nhìn nước bằng mắt trước. Nếu nước vẫn trong thì lau nhẹ đầu dò."),
}

CAUSES = {
    "water_change": ("vừa thay hoặc thêm nước",
                     "Nếu đúng, ghi vào nhật ký để bể hiểu thay đổi này. Nếu không, xem đầu dò còn ngập trong nước không."),
    "lifted": ("đầu dò bị nhấc khỏi nước hoặc bị chạm vào", "Đặt đầu dò ngập lại trong nước. Chưa cần xử lý nước."),
    "loose": ("dây đầu dò bị lỏng", "Cắm chặt lại dây. Đo lại trước khi xử lý nước."),
    "dirty": ("bọt khí hoặc cặn bám vào đầu dò", "Nhìn nước bằng mắt trước. Nếu nước vẫn trong thì lau nhẹ đầu dò."),
}
WATER = {
    ("temperature", "down"): ("nước lạnh đi thật, có thể máy sưởi mất điện",
                              "Xem máy sưởi có điện không. Rút điện máy sưởi trước khi cho tay vào bể."),
    ("temperature", "up"): ("nước nóng lên thật, có thể máy sưởi không tự ngắt",
                            "Xem máy sưởi có tắt khi đủ nhiệt không. Nếu nước vẫn nóng lên thì rút điện máy sưởi."),
    ("ph", "down"): ("pH của nước giảm thật", "Xem vừa cho gì vào bể không. Chưa nên tự chỉnh pH ngay."),
    ("ph", "up"): ("pH của nước tăng thật", "Xem vừa cho gì vào bể không. Chưa nên tự chỉnh pH ngay."),
    ("clarity", "down"): ("nước đục lên thật", "Xem cặn có bị khuấy lên không. Kiểm tra bông lọc và lượng thức ăn."),
}


@dataclass(frozen=True)
class CareAction:
    action: str
    at: datetime


@dataclass(frozen=True)
class Suggestion:
    cause: str
    evidence: str
    check: str


def decimal(value: float, digits: int) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def amount(metric: str, value: float) -> str:
    if metric == "temperature":
        return f"{decimal(value, 1)} °C"
    return decimal(value, 2) if metric == "ph" else f"{decimal(value, 0)}%"


def duration(seconds: float) -> str:
    minutes = max(5, 5 * round(seconds / 300))
    if minutes < 60:
        return f"{minutes} phút"
    hours, rest = divmod(minutes, 60)
    return f"{hours} giờ {rest} phút" if rest else f"{hours} giờ"


def rate(metric: str, slope_per_hour: float) -> str:
    size = abs(slope_per_hour)
    text = f"{decimal(size, 1)} °C" if metric == "temperature" else decimal(size, 2) if metric == "ph" else f"{decimal(size, 1)}%"
    return f"{'tăng' if slope_per_hour > 0 else 'giảm'} {text} mỗi giờ"


def forecast_text(metric: str, item: MetricAnalysis) -> str:
    forecast = item.forecast
    verb = "vượt" if forecast.direction == "up" else "xuống dưới"
    return f"{NAMES[metric]} có thể {verb} {amount(metric, forecast.limit)} sau khoảng {duration(forecast.eta_s)}."


def matching_care(event: Event, care: list[CareAction]) -> CareAction | None:
    near = [c for c in care if abs(c.at - event.at) <= timedelta(minutes=45)]
    return min(near, key=lambda c: abs(c.at - event.at)) if near else None


def probe_text(metric: str, issue: str, event: Event | None) -> str:
    """What was seen and what to do, in one line for the web and Telegram."""
    if issue == "moved" and event:
        step = event.steps[0]
        side = "lên" if step.after > step.before else "xuống"
        return f"{NAMES[metric]} vừa nhảy từ {amount(metric, step.before)} {side} {amount(metric, step.after)}, nên xem lại đầu dò"
    name = NAMES[metric] if metric == "ph" else NAMES[metric].lower()
    return {
        "noisy": f"Số đo {name} dao động mạnh, nên cắm chặt lại dây đầu dò",
        "frozen": f"Tín hiệu {name} đứng yên hoàn toàn, nên kiểm tra đầu dò",
        "unsettled": f"Số đo {name} chưa ổn định, để yên đầu dò thêm 15 phút",
    }.get(issue, f"Nên kiểm tra đầu dò {name}")


def event_text(event: Event, care: list[CareAction]) -> str:
    changes = ", ".join(f"{NAMES[s.metric]} {amount(s.metric, s.before)} → {amount(s.metric, s.after)}" for s in event.steps)
    match = matching_care(event, care)
    if match:
        return f"{changes}. Khớp với lần {CARE[match.action]} bạn đã ghi."
    if event.kind == "multi":
        return f"{changes}. Nhiều chỉ số đổi cùng lúc, giống khi thay nước hoặc nhấc đầu dò."
    return f"{changes}. Chỉ một chỉ số đổi đột ngột."


def _reasons(seen: dict[str, bool]) -> str:
    """The observations behind a verdict, in one sentence."""
    texts = [text for name, value, text in (
        ("together", True, "nhiều chỉ số đổi cùng lúc"), ("together", False, "chỉ một chỉ số đổi"),
        ("gaps", True, "có lúc không đọc được số đo"),
        ("abrupt", True, "số đo nhảy trong vài giây"), ("abrupt", False, "số đo đổi từ từ"),
        ("shaky", True, "dao động mạnh hơn trước"), ("returned", True, "rồi trở về như cũ")) if seen.get(name) is value]
    text = ", ".join(texts)
    return f"{text[0].upper()}{text[1:]}." if text else ""


def sudden_suggestion(metric: str, direction: str, evidence: str, others: list[str], care: CareAction | None,
                      verdict: Verdict | None = None) -> Suggestion:
    """The change is minutes old, so the evidence is which probes moved together and what the owner logged."""
    if care:
        return Suggestion(f"Do lần {CARE[care.action]} gần đây", evidence, "Theo dõi thêm 1 đến 2 giờ xem số đo có ổn định lại không.")
    if verdict is not None and verdict.sure:
        cause, check = CAUSES.get(verdict.cause) or WATER[metric, direction]
        return Suggestion(f"Nhiều khả năng {cause}", _reasons(verdict.seen) or evidence, check)
    if others:
        names = " và ".join(NAMES[m] if m == "ph" else NAMES[m].lower() for m in others)
        return Suggestion("Vừa thay nước hoặc các đầu dò bị nhấc khỏi nước", f"{evidence} {names[0].upper() if names[0] != 'p' else 'p'}{names[1:]} cũng đổi cùng lúc.",
                          "Xem các đầu dò còn ngập trong nước không. Nếu vừa thay nước, hãy ghi vào nhật ký.")
    cause, check = SUDDEN[metric, direction]
    return Suggestion(cause, evidence, check)


def suggestions(metric: str, direction: str, analysis: Analysis, care: list[CareAction],
                common_cause: bool = True) -> list[Suggestion]:
    """Most specific evidence first. common_cause: fall back to a usual cause when the data shows none."""
    item = analysis.metrics[metric]
    found = []
    if "noisy" in item.issues or "frozen" in item.issues:
        issue = "noisy" if "noisy" in item.issues else "frozen"
        found.append(Suggestion("Đầu dò hoặc dây nối có vấn đề", ISSUES[issue],
                                "Cắm chặt lại dây, lau đầu dò, rồi đo lại trước khi xử lý nước."))
    elif "unsettled" in item.issues:
        found.append(Suggestion("Đầu dò chưa ổn định", ISSUES["unsettled"],
                                "Để yên đầu dò trong nước 15 đến 30 phút rồi xem lại số đo, trước khi xử lý nước."))
    doubtful = bool(found)
    for event in reversed(analysis.events):
        if not any(s.metric == metric for s in event.steps):
            continue
        match = matching_care(event, care)
        if match:
            found.append(Suggestion(f"Do lần {CARE[match.action]} gần đây", event_text(event, care),
                                    "Theo dõi thêm 1 đến 2 giờ xem số đo có ổn định lại không."))
        elif event.kind == "multi":
            found.append(Suggestion("Vừa thay nước hoặc đầu dò bị nhấc khỏi nước", event_text(event, care),
                                    "Xem các đầu dò còn ngập trong nước không. Nếu vừa thay nước, hãy ghi vào nhật ký."))
        else:
            found.append(Suggestion("Đầu dò bị dịch chuyển hoặc có tác động đột ngột", event_text(event, care),
                                    "Kiểm tra vị trí đầu dò trước, sau đó mới xét đến nước."))
        break
    if doubtful:
        return found  # Do not explain the water with numbers that cannot be trusted.
    if (metric, direction) in GRADUAL and (item.slope_per_hour or 0) * (1 if direction == "up" else -1) > 0:
        cause, check = GRADUAL[metric, direction]
        found.append(Suggestion(cause, f"{NAMES[metric]} đang {rate(metric, item.slope_per_hour)}.", check))
    if common_cause and not found and (metric, direction) in GRADUAL:
        cause, check = GRADUAL[metric, direction]
        found.append(Suggestion(cause, "Chưa thấy dấu hiệu riêng trong số đo. Đây là nguyên nhân thường gặp.", check))
    return found
