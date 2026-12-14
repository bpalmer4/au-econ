"""Contributions to annual CPI inflation from food, energy, transport and shelter, since 1999.

Each contribution comes from the quarterly index numbers and the ABS weight at each link
quarter (sources.abs_archive). The series starts a year after the 1998 link, the first with
new dwellings in the CPI.
"""

# --- dependencies
from itertools import pairwise

import mgplot as mg
import pandas as pd
import readabs as ra
from readabs import metacol as mc

from au_econ.charting.footers import data_to
from au_econ.charting.windows import QUARTERS_PER_YEAR
from au_econ.sources.abs_archive import get_cpi_weights
lazy from au_econ.sources.abs import AbsRelease

# --- constants
QUARTERLY_TABLE = "6401018"
ALL_GROUPS = "All groups CPI"
FOOD = "Food and non-alcoholic beverages"
TRANSPORT, FUEL = "Transport", "Automotive fuel"
ELECTRICITY, GAS = "Electricity", "Gas and other household fuels"
RENTS, NEW_DWELLINGS = "Rents", "New dwelling purchase by owner-occupiers"
RFOOTER = "ABS: 6401.0, 6431.0"
LFOOTER = (
    "Australia. Original series. Energy: fuel, electricity, gas. Transport excludes fuel. "
    "Shelter: rents, new dwellings. "
)


# --- helpers
def _contributions(index: pd.DataFrame, weights: pd.DataFrame) -> pd.DataFrame:
    """Return each component's contribution to annual All groups growth, in percentage points.

    A component's share of the All groups CPI in a quarter is its weight at the latest link,
    updated for its price change relative to the All groups CPI since. The chained CPI changes
    basket at each link, so a year with a link inside it is split there: each part's growth is
    weighted by the share at the part's start and scaled by All groups growth before that part.
    """
    links = weights.index
    items = list(weights.columns)
    all_groups = index[ALL_GROUPS]
    rows: dict[pd.Period, pd.Series] = {}
    for quarter in index.index[index.index >= links[0] + QUARTERS_PER_YEAR]:
        base = quarter - QUARTERS_PER_YEAR
        bounds = [base, *(link for link in links if base < link < quarter), quarter]
        total = pd.Series(0.0, index=items)
        for start, end in pairwise(bounds):
            link = links[links <= start][-1]
            relative = (index.loc[start, items] / index.loc[link, items]) / (all_groups[start] / all_groups[link])
            growth = index.loc[end, items] / index.loc[start, items] - 1
            total += all_groups[start] / all_groups[base] * weights.loc[link] * relative * growth
        rows[quarter] = total
    return pd.DataFrame.from_dict(rows, orient="index")


# --- charts
def inflation_drivers(release: AbsRelease) -> None:
    """Contributions of food, energy, transport and shelter to annual CPI inflation, with the headline rate."""
    weights = get_cpi_weights()
    columns: dict[str, pd.Series] = {}
    for name in (ALL_GROUPS, *weights.columns):
        rows = ra.search_abs_meta(
            release.meta,
            {QUARTERLY_TABLE: mc.table, f"Index Numbers ;  {name} ;  Australia ;": mc.did},
            exact_match=True,
        )
        if rows.empty:
            raise ValueError(f"No quarterly index for {name!r} in {QUARTERLY_TABLE}")
        # Rents and new dwellings are each both a sub-group and a class: the same series
        columns[name] = release.data[QUARTERLY_TABLE][rows[mc.id].iloc[0]]
    index = pd.DataFrame(columns).dropna()
    if weights.index[0] not in index.index:
        raise ValueError(f"Quarterly index starts {index.index[0]}, after the first link {weights.index[0]}")

    parts = _contributions(index, weights)
    headline = ra.percent_change(index[ALL_GROUPS], QUARTERS_PER_YEAR).reindex(parts.index)
    headline.name = "Annual CPI inflation"
    drivers = pd.DataFrame(
        {
            "Food": parts[FOOD],
            "Energy": parts[FUEL] + parts[ELECTRICITY] + parts[GAS],
            "Transport": parts[TRANSPORT] - parts[FUEL],
            "Shelter": parts[RENTS] + parts[NEW_DWELLINGS],
        }
    )
    drivers["Other"] = headline - drivers.sum(axis=1)

    ax = mg.bar_plot(drivers, stacked=True, width=1.0, annotate=False)
    mg.line_plot(headline, ax=ax, color="black", annotate=True, rounding=1)
    mg.finalise_plot(
        ax,
        title="CPI Inflation: Major Drivers",
        ylabel="Percentage points (y/y)",
        y0=True,
        legend={"loc": "upper left", "fontsize": "x-small", "ncol": 3},
        rfooter=RFOOTER,
        lfooter=f"{LFOOTER}{data_to(drivers)}",
    )


# --- table of contents, in run order
CHARTS = ((inflation_drivers, ()),)
