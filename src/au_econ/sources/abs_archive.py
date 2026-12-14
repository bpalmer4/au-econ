"""Frozen copies of ABS data not available as time series, kept in the repository's data folder.

The Modellers' Database (1364.0.15.003) has been discontinued; its labour market history
before the monthly Labour Force Survey is kept as a CSV taken from the final edition.
The CPI weights at each link quarter since 1998 come from the ABS weighting-pattern workbooks.
"""

from functools import cache

import pandas as pd

from au_econ.paths import DATA_DIR

MDB_LABOUR_FILE = DATA_DIR / "abs_1364_labour_1959_1979.csv"
MDB_LABOUR_COLUMNS = ("labour_force", "unemployed")
MDB_LABOUR_UNITS = "000"
CPI_WEIGHTS_FILE = DATA_DIR / "abs_cpi_weights_1998_2025.csv"
CPI_WEIGHTS_LABEL = "weights"  # the ABS name of each weighting pattern, not a weight


@cache
def _mdb_labour() -> pd.DataFrame:
    """Read the frozen Modellers' Database labour counts (cached; not for mutation)."""
    frame = pd.read_csv(MDB_LABOUR_FILE, comment="#", index_col="quarter")
    frame.index = pd.PeriodIndex(frame.index, freq="Q-DEC")
    missing = [column for column in MDB_LABOUR_COLUMNS if column not in frame.columns]
    if missing or frame.empty or frame.isna().any().any():
        raise ValueError(f"{MDB_LABOUR_FILE.name}: missing columns {missing}, empty or with gaps")
    return frame


def get_mdb_labour() -> tuple[pd.DataFrame, str]:
    """Return the final-edition Modellers' Database labour force and unemployed, SA, 1959Q3 to 1979Q1.

    Returns (frame with columns labour_force and unemployed, units).
    """
    return _mdb_labour().copy(), MDB_LABOUR_UNITS


@cache
def _cpi_weights() -> pd.DataFrame:
    """Read the CPI link-quarter weights (cached; not for mutation)."""
    frame = pd.read_csv(CPI_WEIGHTS_FILE, comment="#", index_col="link")
    frame.index = pd.PeriodIndex(frame.index, freq="Q-DEC")
    frame = frame.drop(columns=CPI_WEIGHTS_LABEL)
    if frame.empty or frame.isna().any().any() or not frame.index.is_monotonic_increasing:
        raise ValueError(f"{CPI_WEIGHTS_FILE.name}: empty, with gaps, or link quarters out of order")
    return frame


def get_cpi_weights() -> pd.DataFrame:
    """Return CPI weights, eight capital cities: per cent of the All groups CPI in each link quarter.

    Rows are link quarters (the weights apply from the next quarter); columns are named as the
    6401.0 index series.
    """
    return _cpi_weights().copy()
