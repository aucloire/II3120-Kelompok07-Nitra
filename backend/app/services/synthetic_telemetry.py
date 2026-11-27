"""Deterministic, illustrative water-quality transitions, not a physical model."""

import math
from datetime import datetime, timedelta
from decimal import Decimal

INTERVAL = timedelta(minutes=5)
HISTORY_LENGTH = 2016
MAX_CATCH_UP = 12
MODES = ("automatic", "stable", "decline", "hold", "recover")
CYCLE_LENGTH = 100


def _approach(value: float, goal: float, rate: float) -> float:
    return value + max(-rate, min(rate, goal - value))


def next_values(values: dict[str, Decimal], mode: str, step: int, stamp: datetime) -> dict[str, Decimal]:
    if mode not in MODES:
        raise ValueError("Unknown synthetic scenario")
    if mode == "hold":
        return dict(values)
    automatic = mode == "automatic"
    if automatic:
        phase = step % CYCLE_LENGTH
        mode = ("stable" if phase < 20 else "decline" if phase < 52
                else "hold" if phase < 62 else "recover")
    if mode == "hold":
        return dict(values)
    angle = 2 * math.pi * (stamp.timestamp() % 86400) / 86400
    target = {"stable": 6.2 + 0.13 * math.sin(angle), "decline": 2.9, "recover": 6.3}[mode]
    # Automatic cycles stay near training regimes. Presenter-selected transitions
    # reuse the existing local demonstration rates without changing the real clock.
    rate = ({"decline": 0.12, "recover": 0.18, "stable": 0.10} if automatic
            else {"decline": 0.30, "recover": 0.40, "stable": 0.10})[mode]
    out = {
        "DO": _approach(float(values["DO"]), target, rate),
        "PH": _approach(float(values["PH"]), 7.65 + 0.18 * math.sin(angle), 0.025),
        "TEMPERATURE": _approach(float(values["TEMPERATURE"]), 28.0 + 0.8 * math.sin(angle - 0.8), 0.075),
    }
    return {code: Decimal(f"{value:.3f}") for code, value in out.items()}


def due_times(origin: datetime, now: datetime, *, resume_pending: bool, changed_at: datetime) -> list[datetime]:
    if origin > now:
        raise ValueError("Latest observation is in the future")
    due = (now - origin) // INTERVAL
    if not due:
        return []
    if resume_pending:
        # Do not synthesize a reading at any timestamp inside an explicit pause.
        candidate = origin + INTERVAL
        return [candidate if due == 1 and candidate >= changed_at else now]
    if due > MAX_CATCH_UP:
        # Bound work, preserve a visible historical gap and restart a fresh grid.
        return [now - INTERVAL * i for i in reversed(range(MAX_CATCH_UP))]
    return [origin + INTERVAL * i for i in range(1, due + 1)]
