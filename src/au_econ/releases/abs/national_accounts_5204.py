"""Australian System of National Accounts (5204.0): annual growth and market-sector productivity.

Financial years ending 30 June.
"""

# --- dependencies
from typing import Any

import mgplot as mg
import pandas as pd
import readabs as ra
from readabs import metacol as mc

from au_econ.sources.abs import AbsRelease, fetch_release

# --- module contract
RELEASE = ("5204", "asna")
TOPICS = ("economy",)
TITLE = "Annual National Accounts"

# --- constants
CATALOGUE = "5204.0"
KEY_AGGREGATES = "5204001_Key_National_Aggregates"
PRODUCTIVITY = "5204013_Productivity"
FINANCIAL_YEAR = "Financial Year ending 30 June"
GROWTH_DIDS = (
    "GROSS DOMESTIC PRODUCT: Chain volume measures - Percentage changes ;",
    "GDP per capita: Chain volume measures - Percentage changes ;",
    "Gross value added market sector: Chain volume measures - Percentage changes ;",
    "Net domestic product: Chain volume measures - Percentage changes ;",
    "Real gross domestic income: Volume measures - Percentage changes ;",
    "Real gross national income: Volume measures - Percentage changes ;",
    "Real net national disposable income: Volume measures - Percentage changes ;",
    "Real net national disposable income per capita: Volume measures - Percentage changes ;",
)
PRODUCTIVITY_SELECTOR = {PRODUCTIVITY: mc.table, "Percent": mc.unit, "Quality|Capital": mc.did}  # 3 of 5 series
BAR_WIDTH = 0.66
FACTOR_INCOME = "5204046_Factor_Income_By_Industry"
GVA_BY_INDUSTRY = "5204005_GVA_by_Industry"
SURPLUS_AND_GVA = {  # {label: (table, description)}, current prices
    "surplus": (FACTOR_INCOME, "ALL INDUSTRIES ;  Gross operating surplus and gross mixed income ;"),
    "mining surplus": (FACTOR_INCOME, "Mining ;  Gross operating surplus and gross mixed income ;"),
    "dwellings surplus": (FACTOR_INCOME, "Ownership of dwellings ;  Gross operating surplus ;"),
    "gva": (GVA_BY_INDUSTRY, "All industries ;  Current prices ;"),
    "mining gva": (GVA_BY_INDUSTRY, "Mining (B) ;  Current prices ;"),
    "dwellings gva": (GVA_BY_INDUSTRY, "Ownership of dwellings ;  Current prices ;"),
}
INCOME_FROM_GDP = "5204006_Income_from_GDP"
PROFITS_AND_INCOME = {  # {label: (table, description)}, current prices
    "profits": (INCOME_FROM_GDP, "Total corporations ;  Gross operating surplus ;"),
    "mining surplus": SURPLUS_AND_GVA["mining surplus"],
    "income": (INCOME_FROM_GDP, "Total factor income ;"),
    "mining income": (FACTOR_INCOME, "Mining ;  Total factor income ;"),
}
MILLIONS = "$ Millions"
PERCENT = 100


# --- data
def fetch() -> AbsRelease:
    """Fetch the release once; every chart function receives it."""
    return fetch_release(CATALOGUE)


# --- helpers
def _dollar_series(release: AbsRelease, specs: dict[str, tuple[str, str]]) -> dict[str, pd.Series]:
    """Return each labelled (table, description) series, all of them in $ millions."""
    parts = {}
    for label, (table, did) in specs.items():
        _table, series_id, units = ra.find_abs_id(
            release.meta, {table: mc.table, did: mc.did}, exact_match=True, verbose=False
        )
        if units != MILLIONS:
            raise ValueError(f"Expected {MILLIONS} for {did}, got {units}")
        series = release.data[table][series_id].dropna()
        if series.empty:
            raise ValueError(f"No data for {did}")
        parts[label] = series
    return parts


# --- charts
def headline_growth(release: AbsRelease) -> None:
    """Chart annual growth in GDP, GDP per capita, market-sector GVA, net domestic product and real incomes."""
    for did in GROWTH_DIDS:
        _table, series_id, _units = ra.find_abs_id(
            release.meta, {KEY_AGGREGATES: mc.table, did: mc.did}, verbose=False
        )
        mg.line_plot_finalise(
            release.data[KEY_AGGREGATES][series_id],
            title=did.replace(" - Percentage changes ;", "").replace("GROSS DOMESTIC PRODUCT", "GDP"),
            ylabel="Percentage Change Year on Year",
            xlabel=FINANCIAL_YEAR,
            y0=True,
            annotate=True,
            rounding=1,
            rfooter=release.source,
            lfooter="Australia. Original series. ",
        )


def ms_productivity(release: AbsRelease) -> None:
    """Chart market-sector productivity growth (labour, capital, multifactor) as bars and as lines."""
    rows = ra.search_abs_meta(release.meta, PRODUCTIVITY_SELECTOR, regex=True)
    data = release.data[PRODUCTIVITY][rows[mc.id]]
    data.index.name = "Year"
    data.columns = rows[mc.did].str.replace(": Percentage changes ;", "")
    common: dict[str, Any] = {
        "title": "Productivity Growth in the Market Sector",
        "ylabel": "Percent Change Year on Year",
        "xlabel": FINANCIAL_YEAR,
        "y0": True,
        "rfooter": release.source,
        "lfooter": "Australia. Original series. ",
    }
    mg.bar_plot_finalise(data, tag="bar", width=BAR_WIDTH, **common)
    mg.line_plot_finalise(data, tag="line", **common)


def profit_share(release: AbsRelease) -> None:
    """Chart gross operating surplus and mixed income as a share of GVA: all, excluding mining, and dwellings."""
    parts = _dollar_series(release, SURPLUS_AND_GVA)
    surplus, gva = parts["surplus"], parts["gva"]
    ex_mining_surplus = surplus - parts["mining surplus"]
    ex_mining_gva = gva - parts["mining gva"]
    shares = (
        pd.DataFrame(
            {
                "All industries": surplus / gva,
                "Excluding mining": ex_mining_surplus / ex_mining_gva,
                "Excluding mining and dwellings": (ex_mining_surplus - parts["dwellings surplus"])
                / (ex_mining_gva - parts["dwellings gva"]),
            }
        )
        .mul(PERCENT)
        .dropna()
    )
    if shares.empty:
        raise ValueError("No overlapping years for surplus and GVA")
    mg.line_plot_finalise(
        shares,
        title="Gross Operating Surplus and Mixed Income: Share of GVA",
        ylabel="Per cent of GVA",
        xlabel=FINANCIAL_YEAR,
        annotate=True,
        rounding=1,
        legend=True,
        lheader="Each exclusion removes the sector from both surplus and GVA.",
        rfooter=release.source,
        lfooter=(
            "Australia. Original series. Current prices. GVA = gross value added. "
            "Mixed income is unincorporated business income. "
        ),
    )


def corporate_profit_share(release: AbsRelease) -> None:
    """Chart corporations' gross operating surplus as a share of total factor income: all, and excluding mining.

    Mining's surplus is not split between corporations and unincorporated businesses, so all
    of it is taken off corporate profits.
    """
    parts = _dollar_series(release, PROFITS_AND_INCOME)
    profits, income = parts["profits"], parts["income"]
    shares = (
        pd.DataFrame(
            {
                "All industries": profits / income,
                "Excluding mining": (profits - parts["mining surplus"]) / (income - parts["mining income"]),
            }
        )
        .mul(PERCENT)
        .dropna()
    )
    if shares.empty:
        raise ValueError("No overlapping years for profits and total factor income")
    mg.line_plot_finalise(
        shares,
        title="Profit Share of Total Factor Income",
        ylabel="Per cent of total factor income",
        xlabel=FINANCIAL_YEAR,
        annotate=True,
        rounding=1,
        legend=True,
        lheader="Mining is removed from both profits and income; all mining surplus treated as corporate.",
        rfooter=release.source,
        lfooter="Australia. Original series. Current prices. Profits: corporations' gross operating surplus. ",
    )


# --- table of contents, in run order
CHARTS = (
    (headline_growth, ()),
    (ms_productivity, ()),
    (profit_share, ()),
    (corporate_profit_share, ()),
)
