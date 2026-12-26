"""APRA: quarterly authorised deposit-taking institution (ADI) statistics workbooks, from apra.gov.au.

Each quarter's workbook has a new file name, so it is found by its file name on the
statistics page, which is read every run, then downloaded. Both go through http_cache,
so the cached copies are used if APRA cannot be reached.

APRA sheets put series labels in column A and quarter-end dates across one row. A label
with no data is a section heading, and a blank row ends the section; read_sheet keys each
series by (section, label), because labels such as "Non-performing" repeat in a sheet.
"""

import io
import re
from datetime import datetime, timedelta
from urllib.parse import unquote

import pandas as pd

from au_econ.sources.http_cache import BROWSER_HEADERS, get_file, get_recent

PREFIX = "apra"
TIMEOUT = 60  # seconds
SITE = "https://www.apra.gov.au"
STATISTICS_PAGE = f"{SITE}/quarterly-authorised-deposit-taking-institution-statistics"
PERFORMANCE_STEM = "Quarterly authorised deposit-taking institution performance"
# "statistics" sets the current workbook apart from the "property exposures - Historical data" one
PROPERTY_EXPOSURES_STEM = "Quarterly authorised deposit-taking institution property exposures statistics"
LINK = re.compile(r'href="(/system/files/[^"]+\.xlsx)"')


def _workbook_url(name_start: str) -> str:
    """Return the one workbook link on the statistics page whose file name starts name_start."""
    page = get_recent(
        STATISTICS_PAGE, None, PREFIX, timedelta(0), TIMEOUT, headers=BROWSER_HEADERS, must_match=LINK
    )
    html = page.decode("utf-8", errors="replace")
    links = sorted(
        {link for link in LINK.findall(html) if unquote(link.rsplit("/", 1)[-1]).startswith(name_start)}
    )
    if len(links) != 1:
        raise ValueError(f"APRA {STATISTICS_PAGE}: expected one {name_start!r} workbook link, found {links}")
    link = links[0]
    if not isinstance(link, str):
        raise TypeError("Expected a str")
    return SITE + link


def get_workbook(name_start: str) -> bytes:
    """Return the latest workbook whose file name starts name_start (PERFORMANCE_STEM, PROPERTY_EXPOSURES_STEM)."""
    url = _workbook_url(name_start)
    print(f"APRA workbook: {unquote(url.rsplit('/', 1)[-1])}")
    return get_file(url, prefix=PREFIX, timeout=TIMEOUT, headers=BROWSER_HEADERS, fallback=True)


def read_sheet(workbook: bytes, sheet: str) -> pd.DataFrame:
    """Return one sheet as a frame: a quarterly PeriodIndex, and (section, label) columns.

    A (section, label) pair can repeat (APRA splits some rows twice under one heading);
    every repeat is kept, so the caller can check that the series it wants is unique.
    """
    grid = pd.read_excel(io.BytesIO(workbook), sheet_name=sheet, header=None).to_numpy().tolist()
    date_row = next((i for i, cells in enumerate(grid) if any(isinstance(cell, datetime) for cell in cells)), None)
    if date_row is None:
        raise ValueError(f"APRA sheet {sheet}: no row of dates found")
    positions = [j for j, cell in enumerate(grid[date_row]) if isinstance(cell, datetime)]
    periods = pd.PeriodIndex([pd.Period(cell, freq="Q") for cell in grid[date_row] if isinstance(cell, datetime)])

    keys: list[tuple[str, str]] = []
    rows: list[pd.Series] = []
    section = ""
    for cells in grid[date_row + 1 :]:
        label = cells[0]
        if not isinstance(label, str) or not label.strip():
            section = ""
            continue
        # non-numeric cells, such as APRA's "*" for a confidential value, become missing
        values = pd.to_numeric(pd.Series([cells[j] for j in positions], index=periods), errors="coerce")
        if values.isna().all():
            section = label.strip()
            continue
        keys.append((section, label.strip()))
        rows.append(values)
    if not rows:
        raise ValueError(f"APRA sheet {sheet}: no data rows found")
    return pd.concat(rows, axis=1, keys=pd.MultiIndex.from_tuples(keys, names=["section", "label"]))
