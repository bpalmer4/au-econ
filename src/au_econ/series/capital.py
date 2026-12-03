"""The corporations' net capital stock, quarterly, and the depreciation rate it implies.

The ABS publishes the net capital stock annually, at end-June (5204.0, by sector, chain volume
measures). Within each financial year the quarterly path is the opening stock plus cumulative
corporate investment (5206.0: private non-dwelling construction, machinery and equipment,
intellectual property products, and public corporations), less the year's depreciation spread
evenly over its quarters, so each June lands on the published stock. The year's depreciation is
derived, not assumed: opening stock plus the year's investment less closing stock. As a share of
the opening stock it has risen from about 3 per cent in the 1960s to over 7 per cent, as
investment shifted toward short-lived assets. After the last published June the path carries
forward the last year's rate, until the next annual release.
"""

from functools import cache
from itertools import pairwise

import numpy as np
import pandas as pd
import readabs as ra
from readabs import metacol as mc

from au_econ.series.gdp import get_table

STOCK_CATALOGUE, STOCK_TABLE = "5204.0", "5204057_Capital_Stock_By_Sector"
STOCK_DIDS = (
    "Non-financial corporations ;  End-year net capital stock: Chain volume measures ;",
    "Financial corporations ;  End-year net capital stock: Chain volume measures ;",
)
VOLUME_MEASURES = "5206002_Expenditure_Volume_Measures"
CORPORATE_GFCF_DIDS = (  # each runs from 1959Q3; private business investment as a total starts 1985Q3
    "Private ;  Gross fixed capital formation - Non-dwelling construction - Total ;",
    "Private ;  Gross fixed capital formation - Machinery and equipment - Total ;",
    "Private ;  Gross fixed capital formation - Intellectual property products ;",
    "Public corporations ;  Gross fixed capital formation ;",
)
SA = "Seasonally Adjusted"
QUARTERS_PER_YEAR = 4
JUNE_QUARTER = 2
PERCENT = 100
RATE_UNITS = "Per cent of opening stock"


@cache
def _capital() -> tuple[pd.Series, str, pd.Series]:
    """Build the quarterly stock and the yearly depreciation rate (cached; not for mutation)."""
    stock_data, stock_meta = ra.read_abs_cat(STOCK_CATALOGUE, single_excel_only=STOCK_TABLE, verbose=False)
    sectors = ra.select([(stock_data, stock_meta, {STOCK_TABLE: mc.table, did: mc.did}) for did in STOCK_DIDS])
    annual = pd.concat(sectors, axis=1).sum(axis=1, min_count=len(sectors)).dropna()
    junes = pd.PeriodIndex(
        [pd.Period(year=period.year, quarter=JUNE_QUARTER, freq="Q-DEC") for period in annual.index], freq="Q-DEC"
    )
    data, meta = get_table(VOLUME_MEASURES)
    flows = ra.select(
        [(data, meta, {VOLUME_MEASURES: mc.table, did: mc.did, SA: mc.stype}) for did in CORPORATE_GFCF_DIDS]
    )
    investment = pd.concat(flows, axis=1).sum(axis=1, min_count=len(flows)).dropna()
    if annual.empty or investment.empty:
        raise ValueError("No capital stock (5204.0) or corporate investment (5206.0) data")

    paths = [pd.Series(annual.to_numpy()[:1], index=junes[:1])]
    rates: dict[pd.Period, float] = {}
    steps = np.arange(1, QUARTERS_PER_YEAR + 1) / QUARTERS_PER_YEAR
    for (opening, closing), (start, end) in zip(pairwise(junes), pairwise(annual.to_numpy()), strict=True):
        cumulative = investment.loc[opening + 1 : closing].cumsum()
        if len(cumulative) != QUARTERS_PER_YEAR:
            raise ValueError(f"Corporate investment does not cover {opening + 1} to {closing}")
        depreciation = start + cumulative.iloc[-1] - end
        paths.append(start + cumulative - depreciation * steps)
        rates[closing.asfreq("Y-JUN")] = depreciation / start * PERCENT
    rate = pd.Series(rates, name="Depreciation rate")
    rate.index = pd.PeriodIndex(rate.index, freq="Y-JUN")

    stock = pd.concat(paths)
    level, quarterly_rate = stock.iloc[-1], rate.iloc[-1] / PERCENT / QUARTERS_PER_YEAR
    for quarter in investment.index[investment.index > stock.index[-1]]:
        level = level * (1 - quarterly_rate) + investment[quarter]
        stock[quarter] = level
    return stock.rename("Net capital stock"), str(sectors[0].attrs["unit"]), rate


def get_capital_stock() -> tuple[pd.Series, str, str]:
    """Return the corporations' net capital stock, quarterly, chain volume measures: (series, units, type)."""
    stock, units, _rate = _capital()
    return stock.copy(), units, SA


def get_depreciation_rate() -> tuple[pd.Series, str]:
    """Return the corporations' depreciation rate by financial year, derived from 5204.0 and 5206.0.

    Each year's depreciation is opening stock plus the year's investment less closing stock,
    as a percentage of the opening stock. Returns (series, units).
    """
    _stock, _units, rate = _capital()
    return rate.copy(), RATE_UNITS
