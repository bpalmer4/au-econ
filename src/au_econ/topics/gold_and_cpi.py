"""The gold price in Australian dollars (World Bank, at the RBA's exchange rate) against the CPI (6401.0)."""

# --- dependencies
import mgplot as mg
import pandas as pd
from matplotlib.ticker import NullFormatter, StrMethodFormatter

from au_econ.series.prices import get_cpi
from au_econ.series.rates import get_aud_usd_monthly_average
from au_econ.sources import worldbank

# --- module contract
RELEASE = ("gold-cpi",)
TOPICS = ("commodities", "prices")
TITLE = "Gold and the CPI"

# --- constants
START = pd.Period("1983Q4", freq="Q")  # the Australian dollar floated in December 1983
COMMODITY = "Gold"  # the Pink Sheet's label
GOLD, CPI = "Gold price (A$)", "CPI"
MONTHS_PER_QUARTER = 3
BASE = 100
LOG_YTICKS = (100, 200, 400, 800, 1600)


# --- data
def fetch() -> pd.DataFrame:
    """Fetch the quarterly average A$ gold price and the quarterly headline CPI, from START."""
    prices, _units = worldbank.get_commodity_prices()
    aud_usd, _averaged_from = get_aud_usd_monthly_average()
    monthly = (prices[COMMODITY].dropna().astype(float) / aud_usd).dropna()
    months = monthly.index
    if not isinstance(months, pd.PeriodIndex):
        raise TypeError("Expected a monthly PeriodIndex")
    quarters = monthly.groupby(months.asfreq("Q"))
    gold = quarters.mean()[quarters.count() == MONTHS_PER_QUARTER]  # full quarters only
    cpi, _cpi_units, _stype = get_cpi("headline")
    frame = pd.DataFrame({GOLD: gold, CPI: cpi}).dropna().loc[START:]
    if frame.empty or frame.index[0] != START:
        raise ValueError(f"Gold and the CPI do not both have data from {START}")
    return frame


# --- charts
def gold_v_cpi(frame: pd.DataFrame) -> None:
    """Chart the A$ gold price against the CPI, both indexed to START, on a log scale."""
    axes = mg.line_plot(frame / frame.iloc[0] * BASE, annotate=True, rounding=0)
    axes.set_yscale("log")  # resets the locators, so set the ticks after this
    axes.set_yticks(LOG_YTICKS)
    axes.yaxis.set_major_formatter(StrMethodFormatter("{x:g}"))
    axes.yaxis.set_minor_formatter(NullFormatter())
    mg.finalise_plot(
        axes,
        title="Gold Price and the CPI",
        ylabel=f"Index ({START} = {BASE}, log scale)",
        legend={"loc": "best", "fontsize": "x-small"},
        lfooter="Australia. Original series. CPI: Consumer Price Index. Gold: quarterly average in AUD. ",
        rfooter="ABS: 6401.0; RBA: F11, F11.1; World Bank: Pink Sheet",
    )


# --- table of contents, in run order
CHARTS = ((gold_v_cpi, ()),)
