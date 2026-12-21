"""APRA quarterly ADI statistics: the asset quality of all ADIs' loans, and of their housing loans.

All loans (Quarterly ADI Performance Statistics): shares of gross loans and advances that
are non-performing, and that are 90 or more days past due. APRA replaced its "impaired"
and "past due" measures with "non-performing" (credit risk standard APS 220) from the
first quarter it reports non-performing loans; before that quarter, non-performing is
impaired plus past due, and overdue is past due (well-secured loans 90+ days overdue,
which excludes impaired ones). A dotted line marks the change.

Housing loans (Quarterly ADI Property Exposures, from 2019): shares of residential
property credit outstanding that are non-performing, and that are 30-89 days past due
(loans 90+ days overdue are within non-performing).
"""

# --- dependencies
from dataclasses import dataclass

import pandas as pd
from mgplot import line_plot_finalise

from au_econ.charting.footers import data_to
from au_econ.sources import apra

# --- module contract
RELEASE = ("apra-adi",)
TOPICS = ("credit",)
TITLE = "ADI Performance"

# --- constants
ASSET_QUALITY_SHEET = "Tab 1d"  # all ADIs' asset quality
GROSS_LOANS = ("", "Gross loans and advances")
IMPAIRED = ("Impaired facilities", "Total Impaired facilities")
PAST_DUE = ("", "Past due items")
NON_PERFORMING = ("Credit exposures", "Non-performing")
PAST_DUE_90 = ("Credit exposures", "Of which: >=90 days past-due")
HOUSING_SHEET = "Tab 1b"  # all ADIs' residential property exposures
HOUSING_CREDIT = ("Credit outstanding", "Total credit oustanding")  # APRA's spelling
HOUSING_PAST_DUE_30_89 = ("", "Loans 30-89 days past due")
HOUSING_NON_PERFORMING = ("", "Non-performing loans")
PER_CENT = 100
SOURCE = "APRA: QADIPS"
HOUSING_SOURCE = "APRA: QPEX"
LFOOTER = "Australia. ADI = authorised deposit-taking institution. "
HOUSING_LHEADER = "Loans to households and self-managed super funds, secured by residential property"


@dataclass(frozen=True)
class AssetQuality:
    """All ADIs' quarterly loan quality, $ million, and the first quarter on APS 220 definitions."""

    gross_loans: pd.Series
    impaired: pd.Series
    past_due: pd.Series
    non_performing: pd.Series
    past_due_90: pd.Series
    aps220_start: pd.Period
    housing_credit: pd.Series
    housing_past_due_30_89: pd.Series
    housing_non_performing: pd.Series


# --- data
def _rows(workbook: bytes, sheet_name: str, keys: tuple[tuple[str, str], ...]) -> dict[tuple[str, str], pd.Series]:
    """Return the series for each (section, label) key in one sheet, checking each is there once, with data."""
    sheet = apra.read_sheet(workbook, sheet_name)
    sections, labels = sheet.columns.get_level_values("section"), sheet.columns.get_level_values("label")
    series = {}
    for key in keys:
        positions = [i for i, column in enumerate(zip(sections, labels, strict=True)) if column == key]
        if len(positions) != 1:
            raise ValueError(f"APRA {sheet_name}: expected one {key} row, found {len(positions)}")
        values = sheet.iloc[:, positions[0]].dropna()
        if values.empty:
            raise ValueError(f"APRA {sheet_name}: no data for {key}")
        series[key] = values
    return series


def fetch() -> AssetQuality:
    """Read the latest APRA ADI performance (all loans) and property exposures (housing) workbooks."""
    series = _rows(
        apra.get_workbook(apra.PERFORMANCE_STEM),
        ASSET_QUALITY_SHEET,
        (GROSS_LOANS, IMPAIRED, PAST_DUE, NON_PERFORMING, PAST_DUE_90),
    )
    housing = _rows(
        apra.get_workbook(apra.PROPERTY_EXPOSURES_STEM),
        HOUSING_SHEET,
        (HOUSING_CREDIT, HOUSING_PAST_DUE_30_89, HOUSING_NON_PERFORMING),
    )
    aps220_start = series[NON_PERFORMING].index[0]
    if series[IMPAIRED].index[-1] >= aps220_start:
        raise ValueError("APRA: impaired and non-performing loans overlap; the definitions break has moved")
    return AssetQuality(
        gross_loans=series[GROSS_LOANS],
        impaired=series[IMPAIRED],
        past_due=series[PAST_DUE],
        non_performing=series[NON_PERFORMING],
        past_due_90=series[PAST_DUE_90],
        aps220_start=aps220_start,
        housing_credit=housing[HOUSING_CREDIT],
        housing_past_due_30_89=housing[HOUSING_PAST_DUE_30_89],
        housing_non_performing=housing[HOUSING_NON_PERFORMING],
    )


# --- charts
def non_performing_loans(data: AssetQuality) -> None:
    """Chart the non-performing and 90+ days overdue shares of gross loans, joined across APS 220."""
    non_performing = data.non_performing.combine_first(data.impaired + data.past_due)
    overdue = data.past_due_90.combine_first(data.past_due)
    shares = pd.DataFrame(
        {
            "Non-performing": non_performing / data.gross_loans * PER_CENT,
            "90+ days past due": overdue / data.gross_loans * PER_CENT,
        }
    ).dropna(how="all")
    line_plot_finalise(
        shares,
        title="ADI Non-performing and Overdue Loans",
        ylabel="% of gross loans and advances",
        annotate=True,
        rounding=2,
        axvline={
            "x": data.aps220_start,
            "color": "grey",
            "linestyle": ":",
            "lw": 0.75,
            "label": f"APS 220 definitions from {data.aps220_start}",
        },
        legend=True,
        lheader=f"Before {data.aps220_start}: non-performing = impaired plus past due",
        lfooter=LFOOTER + f"Consolidated group. {data_to(shares)}",
        rfooter=SOURCE,
    )


def housing_loans(data: AssetQuality) -> None:
    """Chart the non-performing and 30-89 days overdue shares of ADI housing credit."""
    shares = pd.DataFrame(
        {
            "Non-performing": data.housing_non_performing / data.housing_credit * PER_CENT,
            "30-89 days past due": data.housing_past_due_30_89 / data.housing_credit * PER_CENT,
        }
    ).dropna(how="all")
    line_plot_finalise(
        shares,
        title="ADI Housing Loans: Non-performing and Overdue",
        ylabel="% of housing credit outstanding",
        annotate=True,
        rounding=2,
        legend=True,
        lheader=HOUSING_LHEADER,
        lfooter=LFOOTER + data_to(shares),
        rfooter=HOUSING_SOURCE,
    )


# --- table of contents, in run order
CHARTS = (
    (non_performing_loans, ()),
    (housing_loans, ()),
)
