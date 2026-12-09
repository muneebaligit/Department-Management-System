"""
constants.py
Timetable layout shared by the database queries (validation) and the UI (grid), and the clock the whole
app uses (Pakistan time).
"""

from datetime import datetime, timedelta, timezone

# Pakistan time is UTC+5 all year. The server may sit in another time zone (a hosted app is usually on
# UTC), so lectures, dates and time stamps never use the server's own clock.
PKT = timezone(timedelta(hours=5))
TIME_FORMAT = "%I:%M %p"


def pk_now() -> datetime:
    """The current time in Pakistan, as a plain datetime (like the timetable times, without a time zone)."""
    return datetime.now(PKT).replace(tzinfo=None)


def parse_time(text: str) -> datetime:
    """'08:30 AM' -> a datetime (only its time part means anything). Raises ValueError if it is not a time."""
    return datetime.strptime(text, TIME_FORMAT)


DAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]

# Columns of the printed timetable (aSc): class periods + the prayer break.
# The "prayer" slot is only a visual column; classes never span across it.
TT_SLOTS = [
    ("08:30 AM", "09:30 AM"),
    ("09:30 AM", "10:30 AM"),
    ("10:30 AM", "11:30 AM"),
    ("11:30 AM", "12:30 PM"),
    ("12:30 PM", "01:30 PM"),
    "prayer",
    ("02:00 PM", "03:00 PM"),
    ("03:00 PM", "04:00 PM"),
    ("04:00 PM", "05:00 PM"),
]

CLASS_SLOTS = [s for s in TT_SLOTS if s != "prayer"]
START_TIMES = [s[0] for s in CLASS_SLOTS]
END_TIMES = [s[1] for s in CLASS_SLOTS]
PRAYER_START = "01:30 PM"

def spreadsheet_safe(value):
    """Text starting with = + - @ gets a leading ' so Excel never runs it as a formula."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value