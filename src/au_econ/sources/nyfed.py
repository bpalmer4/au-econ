"""New York Fed: the ACM Treasury term premium, and the Global Supply Chain Pressure Index (GSCPI).

The ACM series are the Adrian-Crump-Moench term premium decomposition of the US Treasury
curve. Each is read from the Fed's workbook. The server sends no Last-Modified (a Last-Modified rule
would serve the first download forever), so the workbooks are cached for RECENT_MAX_AGE, with
the cached copy as a fallback when a download fails.
"""

import io

import pandas as pd

from au_econ.sources.http_cache import RECENT_MAX_AGE, get_recent

ACM_URL = "https://www.newyorkfed.org/medialibrary/media/research/data_indicators/ACMTermPremium.xls"
DAILY_SHEET = "ACM Daily"  # named: "ACM Monthly" comes first in the workbook
GSCPI_URL = "https://www.newyorkfed.org/medialibrary/research/interactives/gscpi/downloads/gscpi_data.xlsx"
GSCPI_SHEET = "GSCPI Monthly Data"  # named: "GSCPI Overview" comes first in the workbook
GSCPI_COLUMN = "GSCPI"
HLW_URL = (
    "https://www.newyorkfed.org/medialibrary/media/research/economists/williams/data/"
    "Holston_Laubach_Williams_current_estimates.xlsx"
)
HLW_SHEET = "HLW Estimates"
HLW_DATE_LABEL = "Date"  # heads the date column, on the economies row; the measures row is above it


def get_acm_daily() -> pd.DataFrame:
    """Return the ACM daily sheet (e.g. ACMRNY05, ACMRNY10), numeric, on a DatetimeIndex."""
    workbook = get_recent(ACM_URL, None, "nyfed", RECENT_MAX_AGE, fallback=True)
    frame = pd.read_excel(io.BytesIO(workbook), sheet_name=DAILY_SHEET)
    dates = pd.to_datetime(frame["DATE"], format="%d-%b-%Y", errors="coerce")  # anything else is a footer row
    frame = frame.loc[dates.notna()].copy()
    frame.index = pd.DatetimeIndex(dates.loc[dates.notna()])
    frame = frame.drop(columns="DATE").apply(pd.to_numeric, errors="coerce")
    if not isinstance(frame, pd.DataFrame):
        raise TypeError("Expected a DataFrame")
    if frame.empty:
        raise ValueError(f"The NY Fed {DAILY_SHEET} sheet holds no dated rows")
    return frame


def get_gscpi() -> pd.Series:
    """Return the GSCPI (standard deviations from its average), numeric, on a monthly PeriodIndex."""
    workbook = get_recent(GSCPI_URL, None, "nyfed", RECENT_MAX_AGE, fallback=True)
    frame = pd.read_excel(io.BytesIO(workbook), sheet_name=GSCPI_SHEET)
    dates = pd.to_datetime(frame["Date"], format="%d-%b-%Y", errors="coerce")  # anything else is a banner row
    values = pd.to_numeric(frame.loc[dates.notna(), GSCPI_COLUMN], errors="coerce")
    months = pd.PeriodIndex(dates.loc[dates.notna()], freq="M")
    series = pd.Series(values.to_numpy(), index=months, name=GSCPI_COLUMN).dropna()
    if series.empty:
        raise ValueError(f"The NY Fed {GSCPI_SHEET} sheet holds no dated rows")
    return series


def get_hlw() -> pd.DataFrame:
    """Return the Holston-Laubach-Williams estimates, columns (measure, economy), on a quarterly PeriodIndex.

    Measures are the sheet's own labels, e.g. "Natural Rate (r*)"; economies e.g. "US".
    """
    workbook = get_recent(HLW_URL, None, "nyfed", RECENT_MAX_AGE, fallback=True)
    sheet = pd.read_excel(io.BytesIO(workbook), sheet_name=HLW_SHEET, header=None)
    header = [row for row, label in enumerate(sheet.iloc[:, 0]) if label == HLW_DATE_LABEL]
    if len(header) != 1:
        raise ValueError(f"The NY Fed {HLW_SHEET} sheet has {len(header)} {HLW_DATE_LABEL!r} header rows, not one")
    economies = sheet.iloc[header[0], 1:]
    measures = sheet.iloc[header[0] - 1, 1:].ffill()  # each measure label heads its group of economies
    keep = economies.notna()  # the blank columns separate the groups
    body = sheet.iloc[header[0] + 1 :]
    dates = pd.to_datetime(body.iloc[:, 0], errors="coerce")  # anything else is a footer row
    frame = body.loc[dates.notna(), keep[keep].index].apply(pd.to_numeric, errors="coerce")
    if not isinstance(frame, pd.DataFrame):
        raise TypeError("Expected a DataFrame")
    frame.columns = pd.MultiIndex.from_arrays(
        [measures[keep].astype(str), economies[keep].astype(str)], names=["measure", "economy"]
    )
    frame.index = pd.PeriodIndex(dates[dates.notna()].to_numpy(), freq="Q")
    if frame.empty or measures[keep].isna().any():
        raise ValueError(f"The NY Fed {HLW_SHEET} sheet holds no dated rows, or a column without a measure")
    return frame
