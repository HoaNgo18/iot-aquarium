"""Open a forecast warning only when it repeats, and keep it through short dropouts."""
from dataclasses import dataclass, replace
from datetime import datetime

CONFIRM_S = 300  # Two consecutive evaluations, five minutes apart
CLEAR_S = 1200


@dataclass(frozen=True)
class WarningState:
    active: bool = False
    pending_since: datetime | None = None
    clearing_since: datetime | None = None


def advance_warning(state: WarningState, predicted: bool, at: datetime) -> tuple[WarningState, str | None]:
    if predicted == state.active:
        return replace(state, pending_since=None, clearing_since=None), None
    since = (state.clearing_since if state.active else state.pending_since) or at
    if (at - since).total_seconds() >= (CLEAR_S if state.active else CONFIRM_S):
        return WarningState(active=predicted), "opened" if predicted else "closed"
    return (replace(state, clearing_since=since) if state.active else replace(state, pending_since=since)), None
