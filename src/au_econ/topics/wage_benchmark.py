"""Wage growth against what 2.5% inflation plus productivity growth would allow.

Employers can raise pay by expected inflation plus productivity growth without squeezing
margins or pushing up prices. The benchmark here takes the RBA's 2.5% target for expected
inflation and the trend in GDP per hour worked for productivity; wage growth persistently
above it is cost pressure on prices. Two versions: private-sector wages, which are set in
the labour market, and all sectors, which adds the public sector's administered pay. Each
is drawn twice: with the productivity trend's COVID swing flattened, and without.
"""

# --- dependencies
from dataclasses import dataclass

import mgplot as mg
import pandas as pd

from au_econ.series.labour import get_unemployment_rate
from au_econ.series.prices import get_wage_index
from au_econ.series.productivity import (
    COVID_FLAT_FROM,
    COVID_FLAT_TO,
    TREND_HENDERSON_TERMS,
    TREND_YEARS,
    get_productivity_trend,
)

# --- module contract
RELEASE = ("wage-benchmark",)
TOPICS = ("wages", "economy")
TITLE = "Wage Benchmark"

# --- constants
INFLATION_TARGET = 2.5  # midpoint of the RBA's 2-3% target band
QUARTERS_PER_YEAR = 4
PERCENT = 100
SOURCE = "ABS: 5206.0, 6202.0, 6345.0"
BENCHMARK = f"{INFLATION_TARGET}% target + productivity trend ({TREND_HENDERSON_TERMS}-term Henderson)"
TREND_NOTE = f"Productivity trend: GDP per hour worked, {TREND_YEARS}-year CAGR, Henderson smoothed; "
LHEADERS = {  # flatten_covid: left header
    True: f"{TREND_NOTE}COVID swing flattened {COVID_FLAT_FROM}-{COVID_FLAT_TO}",
    False: f"{TREND_NOTE}no COVID adjustment",
}
TITLE_SUFFIXES = {True: "", False: ": No COVID Adjustment"}  # flatten_covid: added to the chart title
SECTORS = {"private": "WPI private", "public": "WPI public", "all": "WPI"}


# --- data
@dataclass(frozen=True)
class BenchmarkData:
    """WPI growth by sector, the benchmark (by flatten_covid) and each sector's unemployment correlation."""

    growth: pd.DataFrame  # columns "private", "public", "all"
    benchmarks: dict[bool, pd.Series]  # flatten_covid: benchmark
    correlation: dict[str, float]  # annual WPI growth against the unemployment rate
    window: tuple[pd.Period, pd.Period]


def fetch() -> BenchmarkData:
    """Fetch WPI by sector, the productivity trend and the unemployment rate."""
    by_sector = {}
    for sector, measure in SECTORS.items():  # through-the-year growth, matched on the period index
        index = get_wage_index(measure)[0]
        year_earlier = index.copy()
        year_earlier.index = pd.PeriodIndex(index.index).shift(QUARTERS_PER_YEAR)
        by_sector[sector] = ((index / year_earlier - 1) * PERCENT).dropna()
    growth = pd.DataFrame(by_sector)
    if growth.dropna().empty:
        raise ValueError("No WPI growth to chart")
    benchmarks = {}
    for flatten_covid in LHEADERS:
        trend, _units = get_productivity_trend(flatten_covid=flatten_covid)
        compounded = ((1 + INFLATION_TARGET / PERCENT) * (1 + trend / PERCENT) - 1) * PERCENT
        benchmarks[flatten_covid] = compounded.reindex(growth.index).rename(BENCHMARK)

    monthly, _units, _stype = get_unemployment_rate()
    unemployment = monthly.groupby(pd.PeriodIndex(monthly.index).asfreq("Q")).mean()
    paired = growth.join(unemployment.rename("unemployment"), how="inner").dropna()
    correlation = {sector: float(paired[sector].corr(paired["unemployment"])) for sector in SECTORS}
    return BenchmarkData(growth, benchmarks, correlation, (paired.index[0], paired.index[-1]))


# --- helpers
def _plot(data: BenchmarkData, sector: str, *, title: str, label: str, flatten_covid: bool) -> None:
    frame = pd.DataFrame({label: data.growth[sector], BENCHMARK: data.benchmarks[flatten_covid]}).dropna()
    start, end = data.window
    r = data.correlation
    correlation_note = (  # private pay tracks unemployment more closely than public
        f"Private pay tracks unemployment more closely (corr. {r['private']:.2f} vs "
        f"{r['public']:.2f} public, {start.year}-{end.year}). "
    )
    ax = mg.fill_between_plot(frame[[BENCHMARK, label]], alpha=0.2, label="Wages above or below the benchmark")
    mg.line_plot(frame, ax=ax, style=["-", "--"], annotate=True, rounding=1)
    mg.finalise_plot(
        ax,
        title=f"{title}{TITLE_SUFFIXES[flatten_covid]}",
        ylabel="Per cent per year",
        legend={"loc": "best", "fontsize": "small"},
        lheader=LHEADERS[flatten_covid],
        lfooter=f"Australia. Seasonally adjusted. {correlation_note}",
        rfooter=SOURCE,
    )


# --- charts
def private_sector(data: BenchmarkData) -> None:
    """Private-sector WPI growth against 2.5% plus the productivity trend, with and without COVID adjustment."""
    for flatten_covid in LHEADERS:
        _plot(
            data,
            "private",
            title="Private Wages Against 2.5% Inflation Plus Productivity",
            label="Private-sector WPI growth",
            flatten_covid=flatten_covid,
        )


def all_sectors(data: BenchmarkData) -> None:
    """All-sectors WPI growth against 2.5% plus the productivity trend, with and without COVID adjustment."""
    for flatten_covid in LHEADERS:
        _plot(
            data,
            "all",
            title="All Wages Against 2.5% Inflation Plus Productivity",
            label="WPI growth, private and public",
            flatten_covid=flatten_covid,
        )


# --- table of contents, in run order
CHARTS = (
    (private_sector, ()),
    (all_sectors, ()),
)
