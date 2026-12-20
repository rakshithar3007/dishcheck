"""Configurable time-of-day meal slot resolution and restaurant schedule checks."""

from __future__ import annotations

from datetime import datetime, time, timezone
from typing import Any
from zoneinfo import ZoneInfo

DEFAULT_TIMEZONE = "Asia/Kolkata"

# Configurable time-slot boundaries in local restaurant time: (slot_name, start_hh_mm, end_hh_mm)
# Note: late_night wraps past midnight (22:30 -> 06:00).
TIME_SLOT_BOUNDARIES: list[tuple[str, tuple[int, int], tuple[int, int]]] = [
    ("breakfast", (6, 0), (11, 30)),
    ("lunch", (11, 30), (15, 30)),
    ("afternoon", (15, 30), (18, 30)),
    ("dinner", (18, 30), (22, 30)),
    ("late_night", (22, 30), (6, 0)),
]

SLOT_LABELS: dict[str, str] = {
    "breakfast": "Breakfast",
    "lunch": "Lunch",
    "afternoon": "Afternoon Tea & Snacks",
    "dinner": "Dinner",
    "late_night": "Late Night",
    "snacks": "Afternoon Tea & Snacks",
}

SLOT_DEFAULT_CATEGORIES: dict[str, list[str]] = {
    "breakfast": ["starter", "drinks"],
    "lunch": ["starter", "main_course", "bread", "drinks"],
    "afternoon": ["starter", "drinks", "dessert"],
    "snacks": ["starter", "drinks", "dessert"],
    "dinner": ["starter", "main_course", "bread", "dessert", "drinks"],
    "late_night": ["starter", "drinks"],
}


def to_restaurant_local_time(
    now: datetime | None = None,
    timezone_name: str = DEFAULT_TIMEZONE,
) -> datetime:
    """Convert an optional datetime (or current UTC time) to the restaurant's local timezone."""
    try:
        tz = ZoneInfo(timezone_name or DEFAULT_TIMEZONE)
    except Exception:
        tz = ZoneInfo(DEFAULT_TIMEZONE)

    if now is None:
        return datetime.now(timezone.utc).astimezone(tz)
    if now.tzinfo is None:
        return now.replace(tzinfo=tz)
    return now.astimezone(tz)


def resolve_meal_time_slot(
    now: datetime | None = None,
    timezone_name: str = DEFAULT_TIMEZONE,
) -> str:
    """Map the current (or injected) time to breakfast, lunch, afternoon, dinner, or late_night."""
    local_dt = to_restaurant_local_time(now, timezone_name)
    current = local_dt.time()

    for slot, start_hm, end_hm in TIME_SLOT_BOUNDARIES:
        start_t = time(start_hm[0], start_hm[1])
        end_t = time(end_hm[0], end_hm[1])
        if start_t < end_t:
            if start_t <= current < end_t:
                return slot
        else:
            # Wraps past midnight (e.g. 22:30 -> 06:00)
            if current >= start_t or current < end_t:
                return slot
    return "dinner"


def _parse_hhmm(val: str) -> time | None:
    parts = str(val or "").strip().split(":")
    if len(parts) != 2:
        return None
    try:
        return time(int(parts[0]), int(parts[1]))
    except ValueError:
        return None


def is_kitchen_open(
    schedule: dict[str, Any] | None,
    now: datetime | None = None,
    timezone_name: str = DEFAULT_TIMEZONE,
) -> tuple[bool, str | None]:
    """Check Restaurant.schedule to see if the kitchen is currently open.

    If schedule is empty or lacks structured hours for today, returns (True, None)
    to avoid blocking restaurants without configured schedules.
    """
    if not schedule or not isinstance(schedule, dict):
        return True, None

    local_dt = to_restaurant_local_time(now, timezone_name)
    day_full = local_dt.strftime("%A").lower()
    day_short = local_dt.strftime("%a").lower()

    day_cfg = schedule.get(day_full) or schedule.get(day_short)
    if not isinstance(day_cfg, dict):
        return True, None

    if day_cfg.get("closed") is True or day_cfg.get("is_open") is False:
        return False, f"Sorry, the kitchen is closed on {local_dt.strftime('%A')}."

    open_t = _parse_hhmm(day_cfg.get("open", ""))
    close_t = _parse_hhmm(day_cfg.get("close", ""))
    if open_t is None or close_t is None:
        return True, None

    current = local_dt.time()
    in_hours = (open_t <= current < close_t) if open_t < close_t else (current >= open_t or current < close_t)
    if not in_hours:
        return (
            False,
            f"Sorry, the kitchen is currently closed (open {day_cfg.get('open')}–{day_cfg.get('close')}).",
        )
    return True, None


def default_categories_for_slot(slot: str) -> list[str]:
    """Return default course slots for a given meal time slot."""
    key = (slot or "dinner").strip().lower()
    return list(SLOT_DEFAULT_CATEGORIES.get(key, SLOT_DEFAULT_CATEGORIES["dinner"]))


def slot_display_label(slot: str | None) -> str:
    """Return a human-friendly label for a meal time slot."""
    key = (slot or "meal").strip().lower()
    return SLOT_LABELS.get(key, key.replace("_", " ").title())
