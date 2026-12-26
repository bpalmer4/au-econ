"""ABS data: catalogues through readabs, and the CPI expenditure hierarchy through sdmxabs.

sdmxabs is used for the CPI hierarchy only, and only here. Data cubes (workbooks that are
not time-series tables, so readabs does not read them) are found on their release pages
and downloaded through http_cache.
"""

import io
import re
from dataclasses import dataclass
from datetime import timedelta
from functools import cache
from html import unescape
from typing import TYPE_CHECKING, Unpack
from urllib.parse import unquote, urljoin

import pandas as pd
import readabs as ra
import sdmxabs as sa
from readabs.get_abs_links import get_abs_links

from au_econ.sources.http_cache import RECENT_MAX_AGE, HttpError, get_file, get_recent

if TYPE_CHECKING:
    from collections.abc import Callable

    from pandas import DataFrame
    from readabs import ReadArgs

RECENT = "2020-12-01"  # default start for recent-period charts

ABS_SITE = "https://www.abs.gov.au"
HEADERS = {"User-Agent": "Mozilla/5.0"}
TIMEOUT = 30  # seconds
WORKBOOK_LINK = re.compile(r'href="([^"]*\.xlsx?(?:&[^"]*)?)"', re.IGNORECASE)  # archive links run on past ".xls&"

# CPI expenditure hierarchy: the SDMX INDEX codelist of the CPI data structure
CPI_STRUCTURE, CPI_DIMENSION = "CPI", "INDEX"
CPI_LEVELS = {0: "aggregate", 1: "group", 2: "sub-group", 3: "class"}
CPI_ROOT = "All groups CPI"

# pivot-table data cubes (e.g. 6202.0 LMS1-5): long-form workbooks, not time-series tables
PIVOT_DATA_SHEET = "Data 1"  # suffix of the data sheet's name
PIVOT_PERIOD = "month"  # the header row's first cell names the period: "Month", "Mid-quarter month"
PIVOT_MEASURE = "('000)"  # measure columns end with their unit

# Labour Force rotation groups: a table in each monthly release's commentary (not in any workbook)
LFS_RELEASE_PAGE = f"{ABS_SITE}/statistics/labour/employment-and-unemployment/labour-force-australia/"
ROTATION_FIRST = pd.Period("2020-07", freq="M")  # the first release with the table
ROTATION_KEY = "rotation"  # in the table's column headings
ROTATION_MEASURES = (  # (row label keyword, measure), checked in order: full-time before employment
    ("unemployment", "Unemployment rate"),
    ("participation", "Participation rate"),
    ("full-time", "Full-time employment to population ratio"),
    ("employ", "Employment to population ratio"),  # one release spells it "employement"
)
REPLACED, INCOMING, OUTGOING, ESTIMATE = "Replaced", "Incoming", "Outgoing", "Estimate"

# Leading Indicator of Net Overseas Migration: in the tables of an ABS article (not in any workbook)
NOM_INDICATOR_PAGE = f"{ABS_SITE}/articles/introducing-leading-indicator-net-overseas-migration"
NOM_INDICATOR = "Leading Indicator of NOM"
NOM_ANNUAL_COLUMN = "Final NOM"  # only the annual table has this column beside the indicator


@dataclass(frozen=True)
class AbsRelease:
    """One ABS catalogue: its tables, metadata, source label and a recent start date."""

    data: dict[str, DataFrame]
    meta: DataFrame
    source: str
    recent: str


def fetch_release(cat: str, **kwargs: Unpack[ReadArgs]) -> AbsRelease:
    """Fetch an ABS catalogue (e.g. "6302.0"); raise if nothing comes back.

    Keyword arguments go to readabs.read_abs_cat, e.g. get_zip=False, get_excel=True
    for a catalogue the ABS publishes without a complete zip file.
    """
    data, meta = ra.read_abs_cat(cat, **kwargs)
    if not data or meta.empty:
        raise ValueError(f"ABS {cat}: no data returned")
    return AbsRelease(data=data, meta=meta, source=f"ABS: {cat}", recent=RECENT)


def latest_data_cube_url(release_page: str, cube: str) -> str:
    """Return the URL of a data cube workbook (e.g. "34070DO004") linked from an ABS latest-release page.

    The page is read every run; the cached copy is used if the ABS cannot be reached.
    """
    cube_link = re.compile(rf'href="([^"]*/{cube}_[^"/]*\.xlsx)"')
    page = get_recent(release_page, None, "abs", timedelta(0), TIMEOUT, headers=HEADERS, must_match=cube_link)
    links = sorted(set(cube_link.findall(page.decode("utf-8", errors="replace"))))
    if len(links) != 1:
        raise ValueError(f"ABS {cube}: expected one workbook link at {release_page}, found {links}")
    link = links[0]
    if not isinstance(link, str):
        raise TypeError("Expected a str")
    return urljoin(ABS_SITE, link)


def get_data_cube(url: str) -> bytes:
    """Return an ABS data cube workbook (not a time-series table, so not readabs), cached on disk.

    The cached copy is used if the ABS cannot be reached.
    """
    return get_file(url, prefix="abs")


def release_workbook(page: str, *, frozen: bool) -> bytes:
    """Return the one Excel workbook linked from an ABS release page, current site or AUSSTATS archive.

    frozen: a past release, whose page and workbook never change, so both are cached for good.
    Otherwise the page is read every run and the workbook kept until the ABS reports a newer one;
    the cached copies are used if the ABS cannot be reached.
    """
    max_age = None if frozen else timedelta(0)
    html = get_recent(page, None, "abs", max_age, headers=HEADERS, must_match=WORKBOOK_LINK)
    links = sorted({unescape(link) for link in WORKBOOK_LINK.findall(html.decode("utf-8", errors="replace"))})
    if len(links) != 1:
        raise ValueError(f"ABS: expected one workbook link at {page}, found {links}")
    url = urljoin(ABS_SITE, links[0])
    return get_recent(url, None, "abs", None, headers=HEADERS) if frozen else get_data_cube(url)


def landing_page_workbook(page: str, matches: Callable[[str], bool]) -> bytes:
    """Return the first .xlsx linked from an ABS page whose file name (URL-decoded) matches, cached on disk.

    Finding the file from the page keeps working as the ABS moves files into new dated folders.
    """
    links = get_abs_links(page).get(".xlsx", [])
    url = next((link for link in links if matches(unquote(link.rsplit("/", 1)[-1]))), None)
    if url is None:
        raise ValueError(f"ABS: no matching workbook at {page}")
    return get_data_cube(url)


@cache
def _pivot_cube(cat: str, cube: str) -> pd.DataFrame:
    """Read a pivot-table data cube's data sheet into long form (cached; not for mutation)."""
    sheets = ra.grab_abs_url(cat=cat, single_excel_only=cube, verbose=False)
    sheet = next((frame for name, frame in sheets.items() if name.endswith(PIVOT_DATA_SHEET)), None)
    if sheet is None:
        raise ValueError(f"ABS {cat} {cube}: no '{PIVOT_DATA_SHEET}' sheet")
    header_rows = [
        row for row, cell in enumerate(sheet.iloc[:, 0]) if isinstance(cell, str) and PIVOT_PERIOD in cell.lower()
    ]
    if not header_rows:
        raise ValueError(f"ABS {cat} {cube}: no header row naming the period")
    header = header_rows[0]
    frame = sheet.iloc[header + 1 :].copy()
    frame.columns = pd.Index(sheet.iloc[header])
    frame = frame.dropna(axis="columns", how="all")
    period = frame.columns[0]
    dates = pd.to_datetime(frame[period], errors="coerce")
    frame = frame[dates.notna()]  # drops blank and footnote rows below the data
    frame[period] = pd.PeriodIndex(dates[dates.notna()], freq="M")
    for column in frame.columns:
        if isinstance(column, str) and column.endswith(PIVOT_MEASURE):
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    if frame.empty:
        raise ValueError(f"ABS {cat} {cube}: no data rows")
    return frame.reset_index(drop=True)


def get_pivot_cube(cat: str, cube: str) -> pd.DataFrame:
    """Return an ABS pivot-table data cube (e.g. 6202.0 "LMS2") as a long table, one row per cell.

    Pivot cubes are not time-series spreadsheets, so read_abs_cat cannot read them. The
    columns are the cube's own: the period first (monthly Periods), then its dimensions
    (e.g. "Sex", "Age"), then its measures, numeric (e.g. "Employed full-time ('000)").
    A copy, so the caller may change it.
    """
    return _pivot_cube(cat, cube).copy()


@dataclass(frozen=True)
class CpiItem:
    """One item in the CPI expenditure hierarchy."""

    name: str
    level: str  # "aggregate", "group", "sub-group" or "class"
    parent: str | None  # the parent's code


@cache
def _cpi_hierarchy() -> dict[str, CpiItem]:
    """Return the CPI expenditure hierarchy keyed by SDMX code (cached for the run).

    Keyed by code, not name: the ABS reuses a name for a sub-group and its only class
    (e.g. "Tobacco", "Rents").
    """
    codelist = sa.code_list_for(CPI_STRUCTURE, CPI_DIMENSION)
    if not codelist:
        raise ValueError("CPI hierarchy: empty SDMX codelist")

    def depth(code: str) -> int:
        level, current = 0, code
        while "parent" in codelist.get(current, {}):
            level += 1
            current = codelist[current]["parent"]
        return level

    hierarchy: dict[str, CpiItem] = {}
    for code, info in codelist.items():
        level = depth(code)
        parent = info.get("parent")
        hierarchy[str(code)] = CpiItem(
            name=info["name"],
            level=CPI_LEVELS.get(level, f"level-{level}"),
            parent=str(parent) if parent else None,
        )
    return hierarchy


def cpi_names(level: str, root: str = CPI_ROOT) -> list[str]:
    """Return the names at one level of the CPI hierarchy (e.g. "class") that sit under root."""
    hierarchy = _cpi_hierarchy()

    def under_root(code: str) -> bool:
        current = hierarchy[code].parent
        while current is not None and current in hierarchy:
            if hierarchy[current].name == root:
                return True
            current = hierarchy[current].parent
        return False

    return [item.name for code, item in hierarchy.items() if item.level == level and under_root(code)]


def _rotation_table(url: str, page: bytes, month: pd.Period) -> pd.DataFrame:
    """Parse one release page's rotation group table: rows are groups, columns measures, in per cent."""
    found = [
        table
        for table in pd.read_html(io.StringIO(page.decode()))
        if ROTATION_KEY in " ".join(map(str, table.columns)).lower()
    ]
    if len(found) != 1:
        raise ValueError(f"ABS {url}: expected one rotation group table, found {len(found)}")
    table = found[0].set_index(found[0].columns[0])

    # columns by heading: "<Month> incoming rotation group", "<previous month> outgoing ...", "... estimate"
    month_name = month.strftime("%B").lower()
    groups: dict[str, str] = {}
    for heading in map(str, table.columns):
        text = heading.lower()
        if "estimate" in text:
            groups[heading] = ESTIMATE
        elif "incoming" in text:
            groups[heading] = INCOMING
        elif "outgoing" in text:
            groups[heading] = OUTGOING if text.startswith(month_name) else REPLACED
        else:
            raise ValueError(f"ABS {url}: unexpected rotation group heading {heading!r}")
    measures: dict[str, str] = {}
    for label in map(str, table.index):
        measure = next((name for key, name in ROTATION_MEASURES if key in label.lower()), None)
        if measure is None:
            raise ValueError(f"ABS {url}: unexpected rotation group row {label!r}")
        measures[label] = measure
    if len(set(groups.values())) != len(groups) or len(set(measures.values())) != len(measures):
        raise ValueError(f"ABS {url}: repeated rotation groups or measures: {groups}, {measures}")
    values = table.rename(index=measures, columns=groups).T.rename_axis(columns=None)
    shares = values.apply(lambda column: column.astype(str).str.rstrip("%").astype(float))
    if not isinstance(shares, pd.DataFrame):
        raise TypeError("Expected a DataFrame")
    return shares


@cache
def _rotation_groups() -> pd.DataFrame:
    """Read the rotation group table from every Labour Force release since July 2020 (cached; not for mutation)."""
    latest = pd.Period.now("M") - 1  # the latest release month that may be out
    tables: dict[pd.Period, pd.DataFrame] = {}
    for month in pd.period_range(ROTATION_FIRST, latest, freq="M"):
        url = f"{LFS_RELEASE_PAGE}{month.strftime('%b-%Y').lower()}"
        try:
            page = get_recent(url, None, "abs-lfs", None, headers=HEADERS)  # a past release never changes
        except HttpError:
            if month == latest:  # not published yet
                break
            raise
        tables[month] = _rotation_table(url, page, month)
    if not tables:
        raise ValueError("ABS: no Labour Force rotation group tables")
    return pd.concat(tables, names=["Month", "Group"])


def get_rotation_groups() -> pd.DataFrame:
    """Return the Labour Force rotation group table for every month since July 2020: Original, per cent.

    Indexed by (Month, Group). Group is REPLACED (the previous month's outgoing group, which the
    incoming group replaced), INCOMING, OUTGOING or ESTIMATE (the published estimate); the
    columns are the measures in ROTATION_MEASURES. A month lacks any group the ABS did not
    report: there was no outgoing group in July 2026, so August 2026 has no replaced group.
    """
    return _rotation_groups().copy()


@cache
def _nom_leading_indicator() -> pd.Series:
    """Read the annual Leading Indicator of NOM from the ABS article's table (cached; not for mutation)."""
    page = get_recent(NOM_INDICATOR_PAGE, None, "abs", RECENT_MAX_AGE, headers=HEADERS, fallback=True)
    found = [
        table
        for table in pd.read_html(io.StringIO(page.decode()))
        if {NOM_INDICATOR, NOM_ANNUAL_COLUMN} <= set(table.columns)
    ]
    if len(found) != 1:
        raise ValueError(f"ABS {NOM_INDICATOR_PAGE}: expected one annual NOM table, found {len(found)}")
    table = found[0]
    quarters = pd.PeriodIndex(pd.to_datetime(table.iloc[:, 0], format="%b %Y"), freq="Q-DEC")
    indicator = pd.Series(table[NOM_INDICATOR].to_numpy(dtype=float), index=quarters, name=NOM_INDICATOR).dropna()
    if indicator.empty:
        raise ValueError(f"ABS {NOM_INDICATOR_PAGE}: no {NOM_INDICATOR} values")
    return indicator


def get_nom_leading_indicator() -> pd.Series:
    """Return the ABS Leading Indicator of Net Overseas Migration: quarterly, persons over the year.

    The article of 17 December 2026 gives one quarter, 2026Q3. The ABS says the indicator becomes
    a regular quarterly product on 18 March 2027; this reads the article only.
    """
    return _nom_leading_indicator().copy()
