"""Annual headline and core consumer price inflation across OECD members and partners.

Recent ranges, world context, country groups, and Australia, the United States and Germany
since 1980, for each measure; and the core price level
since each of December 2019 and June 2022, in world context and for the Anglosphere.
"""

# --- dependencies
import time
from dataclasses import dataclass
from typing import Any

import pandas as pd
import readabs as ra
from mgplot import finalise_plot, line_plot_finalise

from au_econ.charting.international import (
    COUNTRY_GROUPS,
    MEAN_MEDIAN,
    country_group_charts,
    range_chart,
    recent_ranges,
    world_context_axes,
)
from au_econ.sources import oecd

# --- module contract
RELEASE = ("oecd-cpi",)
TOPICS = ("international",)
TITLE = "Consumer Price Inflation"

# --- constants
DATAFLOWS = (  # COICOP 2018 first: its series win where both have a country; unversioned: the latest
    "OECD.SDD.TPS,DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL,",
    "OECD.SDD.TPS,DSD_PRICES@DF_PRICES_ALL,",
)
KEY = "{area}.{freq}.N.CPI.{unit}.{code}.N.{transform}"  # an empty area is every area
GROWTH = {"unit": "PA", "transform": "GY"}  # year-on-year growth, per cent
LEVEL = {"unit": "IX", "transform": "_Z"}  # index level
FREQUENCIES = ("M", "Q")  # monthly first
MONTHLY_DATAFLOW = DATAFLOWS[1]  # has Australia's monthly CPI; COICOP 2018 still treats it as quarterly
AUSTRALIA = "Australia"
NEW_ZEALAND = "New Zealand"  # still reports quarterly
START = "2019-05"
LONG_RUN_START = "1980-01"
LONG_RUN = ("Australia", "United States", "Germany")  # the long-run chart's countries, in legend order
BASES = (pd.Period("2019-12", freq="M"), pd.Period("2022-06", freq="M"))  # index levels charted from 100 here
BASE_FORMAT = "%b %Y"
ANGLOSPHERE = "anglosphere"  # the COUNTRY_GROUPS group for the six-nation index chart
LINE_WIDTH, HIGHLIGHT_WIDTH = 2.0, 3.0  # Australia's line is the thicker
WEB_DELAY = 2  # seconds between requests, to be gentle on the OECD server
SOURCE = "OECD: Prices"
EXCLUDE = ("Turkey", "Russia", "Argentina")  # rampant inflation (Turkey, Argentina); Russia not updating
TARGET = {"ymin": 2, "ymax": 3, "color": "#dddddd", "label": "2-3% inflation target", "zorder": -1}
RANGE_MONTHS = (13, 25, 37, 49)


@dataclass(frozen=True)
class Measure:
    """An OECD CPI measure: its expenditure code, and how its charts are labelled."""

    name: str  # in chart titles
    code: str  # OECD expenditure code
    lheader: str  # what the measure is; empty for headline


HEADLINE = Measure("Headline", "_T", "")
CORE = Measure("Core", "_TXCP01_NRG", "Core = CPI excluding food and energy")
MEASURES = (HEADLINE, CORE)


# --- data
@dataclass(frozen=True)
class Inflation:
    """Monthly OECD CPI data, one column per country label."""

    tables: tuple[tuple[Measure, pd.DataFrame], ...]  # annual inflation (per cent), for each measure
    core_index: pd.DataFrame  # core price level, as published (2015 = 100)
    long_run: tuple[tuple[Measure, pd.DataFrame], ...]  # annual inflation from LONG_RUN_START, LONG_RUN only


def _fetch_table(code: str, *, level: bool, start: str = START) -> pd.DataFrame:
    """Return one CPI series for each country from start: annual growth, or the index level if level.

    Quarterly reporters sit at the quarter end. Australia's monthly CPI is spliced over its
    quarterly history; for an index level the history is rescaled to the monthly series, since
    the two come from different classifications.
    """
    series = LEVEL if level else GROWTH
    combined: pd.DataFrame | None = None
    for dataflow in DATAFLOWS:
        for freq in FREQUENCIES:
            table = oecd.get_table(dataflow, KEY.format(area="", freq=freq, code=code, **series), start)
            table.index = pd.PeriodIndex(table.index, freq="M")
            if freq == "Q":
                table = oecd.quarterly_to_monthly(table)
            combined = oecd.combine(combined, table)
            time.sleep(WEB_DELAY)
    if combined is None:
        raise ValueError(f"OECD {code} {series}: nothing fetched")
    combined = oecd.national_only(combined)

    # move quarterly reporters from the mid-quarter month, where the OECD places them, to the quarter end
    aus, nzl = oecd.COUNTRIES[AUSTRALIA], oecd.COUNTRIES[NEW_ZEALAND]
    combined[[aus, nzl]] = combined[[aus, nzl]].shift(1)

    monthly = oecd.get_table(MONTHLY_DATAFLOW, KEY.format(area=aus, freq="M", code=code, **series), start)
    monthly.index = pd.PeriodIndex(monthly.index, freq="M")
    spliced, report = ra.splice([monthly[aus], combined[aus].dropna()], rebase=level)
    combined[aus] = spliced.reindex(combined.index)
    print(f"Spliced AUS monthly data ({monthly.index.min()} to {monthly.index.max()}) over its quarterly history:")
    print(report.to_string())
    print(combined[[aus, nzl]].tail(12))
    oecd.report_missing(combined)
    return combined.rename(columns=oecd.LABELS)


def fetch() -> Inflation:
    """Return annual headline and core CPI inflation, and the core price level, for each country."""
    tables = []
    for measure in MEASURES:
        print(f"\n{measure.name} inflation")
        tables.append((measure, _fetch_table(measure.code, level=False)))
    print(f"\n{CORE.name} index")
    core_index = _fetch_table(CORE.code, level=True)
    for base in BASES:
        if pd.isna(core_index[AUSTRALIA].get(base)):
            raise ValueError(f"OECD core index: no {AUSTRALIA} value at {base}")
    long_run = []
    for measure in MEASURES:
        print(f"\n{measure.name} inflation from {LONG_RUN_START}")
        table = _fetch_table(measure.code, level=False, start=LONG_RUN_START)[list(LONG_RUN)]
        if table.dropna(how="all").empty or str(table.first_valid_index()) != LONG_RUN_START:
            raise ValueError(f"OECD {measure.name} inflation: no data at {LONG_RUN_START}")
        long_run.append((measure, table))
    return Inflation(tuple(tables), core_index, tuple(long_run))


# --- charts
def inflation_ranges(inflation: Inflation) -> None:
    """Each country's range of annual inflation prints over recent windows, for each measure."""
    for measure, data in inflation.tables:
        for months in RANGE_MONTHS:
            range_chart(
                recent_ranges(data, months, exclude=EXCLUDE),
                months,
                title=f"OECD Annual {measure.name} Inflation Rates: previous {months} months",
                ylabel="Per cent",
                axhspan=TARGET,
                rfooter=SOURCE,
                lheader=measure.lheader,
            )


def _world_chart(
    data: pd.DataFrame, *, title: str, ylabel: str, lheader: str, axhspan: dict[str, Any] | None
) -> None:
    """Australia against every other country but EXCLUDE, with their mean and median."""
    ax = world_context_axes(data.drop(columns=[c for c in EXCLUDE if c in data.columns]))
    finalise_plot(
        ax,
        title=title,
        ylabel=ylabel,
        lfooter=(
            f"OECD monitored excluding: {', '.join(EXCLUDE)}. "
            f"Mean/median calculated when >{int(MEAN_MEDIAN * 100)}% of nations report."
        ),
        lheader=lheader,
        axhspan=axhspan,  # None draws nothing
        xlabel=None,
        y0=True,
        rfooter=SOURCE,
        legend={"loc": "best", "fontsize": "xx-small"},
    )


def inflation_world(inflation: Inflation) -> None:
    """Australia's annual inflation against every other country, with their mean and median, for each measure."""
    for measure, data in inflation.tables:
        _world_chart(
            data,
            title=f"Australian {measure.name.lower()} inflation in the world context",
            ylabel="Per cent per year",
            lheader=measure.lheader,
            axhspan=TARGET,
        )


def _since(level: pd.DataFrame, base: pd.Period) -> pd.DataFrame:
    """Return the index from base on, base = 100; countries without a base value dropped."""
    since = level[level.index >= base]
    return (since / since.iloc[0] * 100).dropna(how="all", axis=1)


def core_index_world(inflation: Inflation) -> None:
    """Australia's core price level against every other country, with their mean and median, from each base."""
    for base in BASES:
        _world_chart(
            _since(inflation.core_index, base),
            title=f"Australian core price level since {base.strftime(BASE_FORMAT)} in the world context",
            ylabel=f"Index ({base.strftime(BASE_FORMAT)} = 100)",
            lheader=CORE.lheader,
            axhspan=None,
        )


def core_index_anglosphere(inflation: Inflation) -> None:
    """Core price levels of the six Anglosphere nations from each base, Australia's line the thicker."""
    for base in BASES:
        data = _since(inflation.core_index, base)
        nations = [n for n in COUNTRY_GROUPS[ANGLOSPHERE] if n in data.columns]
        line_plot_finalise(
            data[nations],
            width=[HIGHLIGHT_WIDTH if n == AUSTRALIA else LINE_WIDTH for n in nations],
            annotate=True,
            title=f"Core price level since {base.strftime(BASE_FORMAT)}: Anglosphere nations",
            ylabel=f"Index ({base.strftime(BASE_FORMAT)} = 100)",
            xlabel=None,
            lheader=CORE.lheader,
            lfooter="Original series.",
            rfooter=SOURCE,
            legend=True,
        )


def inflation_groups(inflation: Inflation) -> None:
    """Annual inflation for each country group, for each measure."""
    for measure, data in inflation.tables:
        country_group_charts(
            data,
            title=f"Annual {measure.name} Consumer Price Inflation",
            ylabel="Per cent per Year",
            axhspan=TARGET,
            rfooter=SOURCE,
            lfooter="OECD monitored nations. Annual change, original series.",
            lheader=measure.lheader,
        )


def inflation_long_run(inflation: Inflation) -> None:
    """Annual inflation in Australia, the United States and Germany since 1980, for each measure."""
    for measure, data in inflation.long_run:
        line_plot_finalise(
            data,
            annotate=True,
            rounding=1,
            title=f"Annual {measure.name} Inflation: {', '.join(LONG_RUN[:-1])} and {LONG_RUN[-1]}",
            ylabel="Per cent per year",
            xlabel=None,
            axhspan=TARGET,
            y0=True,
            lheader=measure.lheader,
            lfooter="Original series. Germany is West Germany before 1991.",
            rfooter=SOURCE,
            legend={"loc": "best", "fontsize": "small"},
        )


# --- table of contents, in run order
CHARTS = (
    (inflation_ranges, ()),
    (inflation_world, ()),
    (inflation_groups, ()),
    (inflation_long_run, ()),
    (core_index_world, ()),
    (core_index_anglosphere, ()),
)
