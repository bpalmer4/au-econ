"""Frozen copies of discontinued ABS data, kept in the repository's data folder.

The Modellers' Database (1364.0.15.003) has been discontinued; its labour market history
before the monthly Labour Force Survey is kept as a CSV taken from the final edition.
"""

from functools import cache

import pandas as pd

from au_econ.paths import DATA_DIR

MDB_LABOUR_FILE = DATA_DIR / "abs_1364_labour_1959_1979.csv"
MDB_LABOUR_COLUMNS = ("labour_force", "unemployed")
MDB_LABOUR_UNITS = "000"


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
