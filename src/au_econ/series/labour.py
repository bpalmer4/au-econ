"""Labour market series wanted by more than one module: the long-run unemployment rate and counts.

get_unemployment_rate() splices one monthly rate back to 1950 from three segments, highest
priority first: the published Labour Force Survey rate (6202.0, monthly from February 1978),
the ABS Modellers' Database rate (1364.0.15.003, discontinued; quarterly counts from a frozen
copy of the final edition turned into a rate and interpolated to monthly, from 1959Q3), and a
backcast from the CES registered unemployment rate (RBA Occasional Paper 8 table 4.15), fitted
to the survey over 1960-1970. Rebasing is off: these are rates, not index levels.

get_labour_force_counts() returns quarterly labour force and unemployed from 1959Q3: survey
quarterly averages, linked over the frozen Modellers' Database counts with rebase=True (counts
are levels), so a level difference at the 1978 junction does not show up as growth.

The pre-survey segment is an estimate, not an observation: a straight line fitted over ten
years of overlap and applied to earlier years. get_unemployment_backcast_stats() returns the
fit diagnostics, and get_unemployment_splice_report() the ra.splice() audit; read them
before leaning on the 1950s. There is a real two-month gap at 1959-07/08 between the
backcast and the Modellers' Database, which the splice leaves rather than interpolating.
"""

import io
from functools import cache

import numpy as np
import pandas as pd
import readabs as ra
from readabs import metacol as mc

from au_econ.sources.abs_archive import get_mdb_labour
from au_econ.sources.http_cache import get_file

# --- segments
LFS_CATALOGUE, LFS_TABLE = "6202.0", "62020001"
LFS_SELECTOR = {
    LFS_TABLE: mc.table,
    "Unemployment rate ;  Persons ;": mc.did,
    "Seasonally Adjusted": mc.stype,
    "Percent": mc.unit,
}
LFS_COUNTS = {  # column name: survey description; both SA, in '000 like the frozen counts
    "labour_force": "Labour force total ;  Persons ;",
    "unemployed": "Unemployed total ;  Persons ;",
}
MONTHS_PER_QUARTER = 3

# RBA Occasional Paper 8, table 4.15 (Unemployment). Column 38 is the CES registered
# unemployment rate; column 0 is the financial year, labelled by its end year. Data start on
# row 9. Table note (b): the CES count is taken at the end of June each year.
OP8_URL = "https://www.rba.gov.au/statistics/xls/op8/4-15.xls"
OP8_SHEET = "4.15"
OP8_CACHE_PREFIX = "rba_op8"
OP8_FIRST_DATA_ROW = 9
OP8_YEAR_COL, OP8_CES_RATE_COL = 0, 38

JUNE = 6
CALIBRATION_YEARS = (1960, 1970)  # financial years used to fit the CES-to-survey relationship
UNITS, STYPE = "Percent", "Seasonally Adjusted"


@cache
def _ces_rate() -> pd.Series:
    """CES registered unemployment rate at end-June each year, on June months (cached; not for mutation).

    Registered unemployment is not the survey concept: it counts people who signed on with
    the CES seeking full-time work.
    """
    content = get_file(OP8_URL, prefix=OP8_CACHE_PREFIX)
    raw = pd.read_excel(io.BytesIO(content), sheet_name=OP8_SHEET, header=None)
    table = raw.loc[OP8_FIRST_DATA_ROW:, [OP8_YEAR_COL, OP8_CES_RATE_COL]].copy()
    table.columns = ["year", "rate"]
    # the year column also holds footnote markers and trailing note text
    table["year"] = pd.to_numeric(table["year"].astype(str).str.extract(r"(\d{4})")[0], errors="coerce")
    table["rate"] = pd.to_numeric(table["rate"], errors="coerce")
    table = table.dropna()
    if table.empty:
        raise ValueError(f"No CES unemployment data found in {OP8_URL}")
    index = pd.PeriodIndex([pd.Period(year=int(y), month=JUNE, freq="M") for y in table["year"]], freq="M")
    return pd.Series(table["rate"].to_numpy(), index=index, name="CES registered")


@cache
def _modellers_rate() -> pd.Series:
    """Monthly unemployment rate from the frozen Modellers' Database counts, 1959Q3 to 1979Q1 (cached).

    The database published quarterly seasonally adjusted counts rather than the rate, so the
    rate is computed from them, then interpolated to monthly. The survey was itself
    quarterly until February 1978, so the monthly detail is filled in, not surveyed.
    """
    counts, _units = get_mdb_labour()
    quarterly = (counts["unemployed"] / counts["labour_force"] * 100).dropna()
    return ra.qtly_to_monthly(quarterly).rename("Modellers' Database")


@cache
def _lfs_rate() -> pd.Series:
    """Monthly LFS unemployment rate, seasonally adjusted, as published (cached; not for mutation)."""
    data, meta = ra.read_abs_cat(LFS_CATALOGUE, single_excel_only=LFS_TABLE, verbose=False)
    return ra.select_one(data, meta, LFS_SELECTOR).dropna().rename("Labour Force Survey")


@cache
def _labour_counts() -> tuple[pd.DataFrame, str, dict[str, pd.DataFrame]]:
    """Quarterly labour force and unemployed from 1959Q3 (cached; not for mutation): counts, units, reports.

    Survey quarterly averages (complete quarters only) take priority; the frozen Modellers'
    Database counts fill the years before, rebased onto the survey over their year of overlap.
    """
    data, meta = ra.read_abs_cat(LFS_CATALOGUE, single_excel_only=LFS_TABLE, verbose=False)
    frozen, units = get_mdb_labour()
    columns, reports = {}, {}
    for column, did in LFS_COUNTS.items():
        monthly = ra.select_one(
            data, meta, {LFS_TABLE: mc.table, did: mc.did, "Seasonally Adjusted": mc.stype, units: mc.unit}
        ).dropna()
        index = monthly.index
        if not isinstance(index, pd.PeriodIndex):
            raise TypeError(f"{did} must have a PeriodIndex, got {type(index).__name__}")
        by_quarter = monthly.groupby(index.asfreq("Q-DEC")).agg(["mean", "count"])
        survey = by_quarter.loc[by_quarter["count"] == MONTHS_PER_QUARTER, "mean"]
        columns[column], reports[column] = ra.splice([survey, frozen[column]], rebase=True, name=column)
    return pd.DataFrame(columns), units, reports


@cache
def _unemployment_rate() -> tuple[pd.Series, pd.DataFrame, dict[str, float]]:
    """Splice the rate, survey first (cached; not for mutation): rate, splice report, fit statistics.

    Before the Modellers' Database the survey rate is modelled from the CES rate: a straight
    line is fitted from the CES rate to the survey rate over CALIBRATION_YEARS, applied to the
    earlier CES years, and the annual June estimates are joined monthly without adding turns.
    """
    modellers, ces = _modellers_rate(), _ces_rate()
    index = modellers.index
    if not isinstance(index, pd.PeriodIndex):
        raise TypeError(f"modellers must have a PeriodIndex, got {type(index).__name__}")

    # pair the rates at June, inside the fitting window: the CES count is an end-June snapshot,
    # and fitting it against a financial-year average produces a spurious one-year lag
    june = modellers[index.month == JUNE]
    paired = pd.DataFrame({"survey": june, "ces": ces}).dropna()
    paired_index = paired.index
    if not isinstance(paired_index, pd.PeriodIndex):
        raise TypeError(f"paired must have a PeriodIndex, got {type(paired_index).__name__}")
    low, high = CALIBRATION_YEARS
    fitted = paired[(paired_index.year >= low) & (paired_index.year <= high)]
    if fitted.empty:
        raise ValueError(f"No overlapping June observations in {low}-{high} to calibrate on")

    slope, intercept = np.polyfit(fitted["ces"], fitted["survey"], 1)
    earlier = ces[ces.index < june.index[0]]
    estimate = slope * earlier + intercept
    span = pd.period_range(estimate.index[0], estimate.index[-1], freq=index.freqstr)
    modelled = estimate.reindex(span).interpolate(method="linear").rename("Modelled from CES")

    # the fit, and the CES range it is projected over
    resid = fitted["survey"] - (slope * fitted["ces"] + intercept)
    total = ((fitted["survey"] - fitted["survey"].mean()) ** 2).sum()
    stats = {
        "slope": float(slope),
        "intercept": float(intercept),
        "r2": float(1 - (resid**2).sum() / total),
        "resid_sd": float(resid.std(ddof=2)),
        "n": float(len(fitted)),
        "fitted_ces_min": float(fitted["ces"].min()),
        "fitted_ces_max": float(fitted["ces"].max()),
        "projected_ces_min": float(earlier.min()),
        "projected_ces_max": float(earlier.max()),
    }
    rate, report = ra.splice([_lfs_rate(), modellers, modelled], rebase=False, name="Unemployment rate")
    return rate, report, stats


def get_unemployment_rate() -> tuple[pd.Series, str, str]:
    """Return the monthly unemployment rate spliced back to 1950, as (series copy, units, series type)."""
    rate, _report, _stats = _unemployment_rate()
    return rate.copy(), UNITS, STYPE


def get_unemployment_splice_report() -> pd.DataFrame:
    """Return a copy of the ra.splice() audit report (the overlap junctions)."""
    _rate, report, _stats = _unemployment_rate()
    return report.copy()


def get_unemployment_backcast_stats() -> dict[str, float]:
    """Return the CES backcast fit statistics: slope, intercept, r2, resid_sd, n, and the CES ranges.

    The fitted CES range against the projected one is the pair that matters: the further the
    early CES values sit outside the fitted range, the more the 1950s are extrapolation.
    """
    _rate, _report, stats = _unemployment_rate()
    return dict(stats)


def get_labour_force_counts() -> tuple[pd.DataFrame, str, str]:
    """Return quarterly labour force and unemployed from 1959Q3, as (frame copy, units, series type).

    Columns: labour_force and unemployed, seasonally adjusted, in thousands.
    """
    counts, units, _reports = _labour_counts()
    return counts.copy(), units, STYPE


def get_labour_force_splice_reports() -> dict[str, pd.DataFrame]:
    """Return copies of the ra.splice() reports for the counts, by column (rebase factor and junction)."""
    _counts, _units, reports = _labour_counts()
    return {column: report.copy() for column, report in reports.items()}
