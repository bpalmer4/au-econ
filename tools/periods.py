"""When a tool's chart starts: a span back from now (6w, 3mo, 2y) or a first day (2026-01-01)."""

import re
import sys

import pandas as pd

PERIOD_OFFSETS = {
    "d": lambda n: pd.DateOffset(days=n),
    "w": lambda n: pd.DateOffset(weeks=n),
    "mo": lambda n: pd.DateOffset(months=n),
    "y": lambda n: pd.DateOffset(years=n),
}
PERIOD_PATTERN = re.compile(r"(\d+)(d|w|mo|y)")
DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")  # a period given as the chart's first day


def is_period(text: str) -> bool:
    """Return whether text is a span (a number and a unit) or a date."""
    return PERIOD_PATTERN.fullmatch(text) is not None or DATE_PATTERN.fullmatch(text) is not None


def chart_start(period: str) -> tuple[pd.Timestamp, bool]:
    """Return when a chart over period starts, and whether period was a date; exit with a message if neither.

    A span counts back from now; a date starts at its midnight.
    """
    match = PERIOD_PATTERN.fullmatch(period)
    if match is not None:
        return pd.Timestamp.now() - PERIOD_OFFSETS[match.group(2)](int(match.group(1))), False
    if DATE_PATTERN.fullmatch(period) is None:
        sys.exit(f"Period {period} is not a number and a unit (d, w, mo, y), e.g. 6w, nor a date, e.g. 2026-01-01")
    try:
        start = pd.Timestamp(period)
    except ValueError:
        sys.exit(f"Period {period} is not a valid date")
    if start > pd.Timestamp.now():
        sys.exit(f"Period {period} is in the future")
    return start, True
