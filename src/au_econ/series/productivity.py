"""Long-run labour productivity: GDP per hour worked, spliced back to 1966, and its trend growth.

Two segments: the published National Accounts index (5206.0 Key Aggregates, seasonally
adjusted, unchanged from 1978Q3) over a series derived by dividing seasonally adjusted chain
volume GDP by aggregate weekly hours worked from RBA Occasional Paper 8 table 4.12. Those
hours are an annual August snapshot interpolated to quarters, so the derived segment
contributes growth, not level: the splice rebases it onto the published index.

get_productivity_trend() is trend growth in that index with the COVID swing taken out:
composition lifted GDP per hour in 2020-22 (low-paid hours went first) and took it back.
The log index is joined by a straight line from 2019Q4 to 2022Q4, either side of the
rise above trend, where it stood at about the same level. The 2023 dip that follows is
left in: it is no larger than the quarterly noise before COVID or after it. The trend is
the compound annual growth rate between the bridged quarterly level at the end of a
trailing window and at its start, smoothed with a 9-term Henderson
moving average. The Henderson end weights mean the last four quarters revise as new data
arrive. covid_flattened_trend() applies the same
calculation to any quarterly productivity index. Both take flatten_covid=False to keep the
swing in, skipping the bridge.
"""

import io
from functools import cache

import numpy as np
import pandas as pd
import readabs as ra
from readabs import metacol as mc

from au_econ.analysis.henderson import hma
from au_econ.series.gdp import get_gdp, get_table
from au_econ.sources.http_cache import get_file

KEY_AGGREGATES = "5206001_Key_Aggregates"
PRODUCTIVITY_DID = "GDP per hour worked: Index ;"
SA = "Seasonally Adjusted"
INDEX_NUMBERS = "Index Numbers"

# RBA Occasional Paper 8, table 4.12 (Aggregate and Average Weekly Hours Worked). Column 0
# is the calendar year and column 32 the aggregate weekly hours of all employed persons.
# The survey is taken in August.
OP8_HOURS_URL = "https://www.rba.gov.au/statistics/xls/op8/4-12.xls"
OP8_HOURS_SHEET = "4.12"
OP8_HOURS_CACHE_PREFIX = "rba_op8_hours"
OP8_HOURS_YEAR_COL, OP8_HOURS_TOTAL_COL = 0, 32
AUGUST = 8

# --- trend growth
COVID_FLAT_FROM = "2019Q4"
COVID_FLAT_TO = "2022Q4"
TREND_YEARS = 5
TREND_HENDERSON_TERMS = 9  # smooths the bridged log level before the CAGR
QUARTERS_PER_YEAR = 4
LOG_POINTS = 100  # log x 100: changes read as per cent
PERCENT = 100
TREND_UNITS = "Per cent per year"


@cache
def _op8_hours() -> pd.Series:
    """Fetch aggregate weekly hours worked at August each year, on the quarter containing it (cached)."""
    content = get_file(OP8_HOURS_URL, prefix=OP8_HOURS_CACHE_PREFIX)
    raw = pd.read_excel(io.BytesIO(content), sheet_name=OP8_HOURS_SHEET, header=None)
    years = pd.to_numeric(raw[OP8_HOURS_YEAR_COL].astype(str).str.extract(r"^(\d{4})$")[0], errors="coerce")
    hours = pd.to_numeric(raw[OP8_HOURS_TOTAL_COL], errors="coerce")
    keep = years.notna() & hours.notna()
    if not keep.any():
        raise ValueError(f"No aggregate hours worked found in {OP8_HOURS_URL}")
    index = pd.PeriodIndex([pd.Period(year=int(y), month=AUGUST, freq="Q") for y in years[keep]], freq="Q")
    return pd.Series(hours[keep].to_numpy(), index=index, name="Aggregate weekly hours")


@cache
def _productivity_index() -> tuple[pd.Series, pd.DataFrame]:
    """Splice GDP per hour worked back to 1966, with the splice report (cached; not for mutation)."""
    data, meta = get_table(KEY_AGGREGATES)
    published = ra.select_one(
        data, meta, {KEY_AGGREGATES: mc.table, PRODUCTIVITY_DID: mc.did, SA: mc.stype}
    ).dropna()
    # real GDP per aggregate weekly hour, on an arbitrary scale: the August hours are interpolated
    # (cubic) onto quarters; dividing seasonally adjusted GDP by unadjusted hours leaves a level
    # offset that the splice's rebase removes
    gdp, _units = get_gdp("CVM", "SA")
    hours = _op8_hours()
    quarters = pd.period_range(hours.index[0], hours.index[-1], freq="Q")
    gapped = hours.reindex(quarters)
    gapped.index = quarters.to_timestamp()
    filled = gapped.interpolate(method="cubic")
    filled.index = quarters
    derived = (gdp / filled).dropna().rename("Derived productivity")
    spliced, report = ra.splice([published, derived], rebase=True)
    return spliced.rename("GDP per hour worked"), report


def get_productivity_index() -> tuple[pd.Series, str, str]:
    """Return GDP per hour worked, quarterly from 1966, with its units and series type."""
    spliced, _report = _productivity_index()
    return spliced.copy(), INDEX_NUMBERS, SA


def get_productivity_splice_report() -> pd.DataFrame:
    """Return the ra.splice() audit report for get_productivity_index."""
    return _productivity_index()[1].copy()


def _log_level(index: pd.Series, *, flatten_covid: bool) -> pd.Series:
    """Return log x 100 of a quarterly index, gaps interpolated, COVID bridged if flatten_covid."""
    log_level = np.log(index) * LOG_POINTS
    if flatten_covid:
        start, end = pd.Period(COVID_FLAT_FROM, freq="Q"), pd.Period(COVID_FLAT_TO, freq="Q")
        log_level.loc[(log_level.index > start) & (log_level.index < end)] = np.nan
    flat = log_level.interpolate(method="linear", limit_area="inside").dropna()
    if not isinstance(flat, pd.Series):
        raise TypeError("Expected a Series")
    return flat


def covid_bridged_level(index: pd.Series) -> pd.Series:
    """Return a quarterly index with its log level joined by a straight line across the COVID swing."""
    level = np.exp(_log_level(index, flatten_covid=True) / LOG_POINTS)
    if not isinstance(level, pd.Series):
        raise TypeError("Expected a Series")
    return level


def covid_flattened_trend(
    index: pd.Series,
    years: int = TREND_YEARS,
    henderson_terms: int | None = TREND_HENDERSON_TERMS,
    *,
    flatten_covid: bool = True,
) -> pd.Series:
    """Return the CAGR of a quarterly index over a trailing window, COVID bridged unless flatten_covid is False.

    The CAGR is between quarterly levels, then smoothed with a Henderson moving average
    unless henderson_terms is None.
    """
    flat = _log_level(index, flatten_covid=flatten_covid)
    log_rate = flat.diff(years * QUARTERS_PER_YEAR) / years
    cagr = ((np.exp(log_rate / LOG_POINTS) - 1) * PERCENT).dropna()
    if not isinstance(cagr, pd.Series):
        raise TypeError("Expected a Series")
    return cagr if henderson_terms is None else hma(cagr, henderson_terms)


@cache
def _productivity_trend(years: int, *, flatten_covid: bool) -> pd.Series:
    """Trend growth in GDP per hour worked, COVID swing optionally flattened (cached; not for mutation)."""
    index, _units, _stype = get_productivity_index()
    return covid_flattened_trend(index, years, flatten_covid=flatten_covid).rename("Productivity trend")


def get_productivity_trend(years: int = TREND_YEARS, *, flatten_covid: bool = True) -> tuple[pd.Series, str]:
    """Return trend growth in GDP per hour worked, COVID swing flattened by default, as (series copy, units)."""
    return _productivity_trend(years, flatten_covid=flatten_covid).copy(), TREND_UNITS
