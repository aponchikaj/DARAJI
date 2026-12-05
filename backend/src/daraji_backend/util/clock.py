"""One clock for the agent and the policy: dates the user means are Tbilisi dates."""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

TBILISI = ZoneInfo("Asia/Tbilisi")
WEEKDAYS_KA = ("ორშაბათი", "სამშაბათი", "ოთხშაბათი", "ხუთშაბათი", "პარასკევი", "შაბათი", "კვირა")
WEEKDAYS_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def now_tbilisi(now: datetime | None = None) -> datetime:
    """now (aware, any zone) or the current time, in Asia/Tbilisi."""
    return (now or datetime.now(UTC)).astimezone(TBILISI)


def today_tbilisi(now: datetime | None = None) -> date:
    return now_tbilisi(now).date()


def weekday_ka(d: date) -> str:
    return WEEKDAYS_KA[d.weekday()]


def weekday_en(d: date) -> str:
    return WEEKDAYS_EN[d.weekday()]
