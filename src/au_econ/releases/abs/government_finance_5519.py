"""Government Finance Statistics, Australia (5519.0), quarterly: general government revenue, expenses and balances.

An Excel-only release, one workbook per quarter, each holding only the current financial
year's quarters (and, in a September release, the September quarter a year earlier). A long
history is stitched from every release since March 2005: each quarter comes from the latest
release that holds it. Releases to March 2019 are in the AUSSTATS archive (as 5519.0.55.001),
later ones on the current site. No quarterly GFS was published for June 2009 to June 2015, so
every long series has that gap. Original series, $ million, current prices.
"""

# --- dependencies
import io
import re
from dataclasses import dataclass

import mgplot as mg
import pandas as pd
import readabs as ra

from au_econ.charting.footers import SERIES_TYPE_NOTES
from au_econ.charting.windows import quarterly_plot_times
from au_econ.series.gdp import get_gdp
from au_econ.series.population import get_state_erp
from au_econ.sources.abs import release_workbook

# --- module contract
RELEASE = ("5519", "gfs-q")
TOPICS = ("government",)
TITLE = "Quarterly Government Finance Statistics"

# --- constants
RFOOTER = "ABS: 5519.0"
WITH_GDP_SOURCE = "ABS: 5206.0, 5519.0"
WITH_ERP_SOURCE = "ABS: 3101.0, 5519.0"

# where the releases are
SITE = "https://www.abs.gov.au/statistics/economy/government/government-finance-statistics-australia/"
LATEST = f"{SITE}latest-release"
ARCHIVE = "https://www.abs.gov.au/AUSSTATS/abs@.nsf/DetailsPage/5519.0.55.001{month}%20{year}?OpenDocument"
FIRST_RELEASE = pd.Period("2005Q1", freq="Q-DEC")
FIRST_ON_SITE = pd.Period("2019Q2", freq="Q-DEC")  # releases before this are in the archive
NOT_PUBLISHED = (pd.Period("2009Q2", freq="Q-DEC"), pd.Period("2016Q2", freq="Q-DEC"))  # no releases, inclusive
FIRST_BALANCE_SHEETS = pd.Period("2019Q3", freq="Q-DEC")  # the first release with debt rows in its balance sheets
RELEASE_MONTHS = {1: "mar", 2: "jun", 3: "sep", 4: "dec"}

# reading a workbook
TABLE_TITLE = re.compile(r"^Table \d+\.\s+(.*)$")
TITLE_ROWS = 8  # a table's title is in the first few rows of its first column
QUARTER_LABEL = re.compile(r"^(mar|jun|sep|dec)\w*\.?\s+(?:qtr|quarter)\s+(\d{4})", re.IGNORECASE)
FOOTNOTE_MARKS = re.compile(r"(\s*\([a-z]\))+$")  # "Taxation revenue (a)", "... chain volume (a) (b)"
CONNECTORS = {"less", "equals"}  # the words between the sections of a statement
TOTAL = "total"  # an unnamed subtotal (the layout to 2009); before a connector it totals its section
UNITS_MARK = "$m"
UNITS = "$ Millions"
IDENTITY_TOLERANCE = 3  # $m: each published figure is rounded

# tables, found by the start of their titles
ALL, CW, SL = "All levels", "Commonwealth", "State and local"
OPERATING = {
    ALL: "All Levels of Government, Operating Statement - General Government",
    CW: "Commonwealth Government, Operating Statement",
    SL: "Total State and Local, Operating Statement",
}
STATES = {  # each state's operating statement title starts with its name
    "NSW": "New South Wales",
    "Vic.": "Victoria",
    "Qld": "Queensland",
    "SA": "South Australia",
    "WA": "Western Australia",
    "Tas.": "Tasmania",
    "NT": "Northern Territory",
    "ACT": "Australian Capital Territory",
}
STATES_TOTAL = "States"
BALANCE_SHEETS = {CW: "Commonwealth Government, Balance Sheet", STATES_TOTAL: "Total State, Balance Sheet"}
KEY_MEASURES = "All Levels of Government, Key Measures"

# line items, as normalised by the reader
REVENUE, EXPENSES = "total gfs revenue", "total gfs expenses"
NET_OPERATING_BALANCE = "gfs net operating balance"
NET_ACQUISITION = "total net acquisition of non-financial assets"
NET_LENDING = "gfs net lending(+)/borrowing(-)"
TAX = "taxation revenue"
INTEREST = "other interest expenses"  # interest on borrowing; superannuation interest is a separate line
HEADLINE = {
    "Revenue": REVENUE,
    "Expenses": EXPENSES,
    "Net Operating Balance": NET_OPERATING_BALANCE,
    "Net Lending": NET_LENDING,
}
ASSETS, LIABILITIES = "assets", "liabilities"
DEBT_ASSETS = {"currency and deposits", "advances", "other loans and placements"}
DEBT_LIABILITIES = DEBT_ASSETS | {"debt securities"}
DEMAND = {
    "General Government Consumption": "general government final consumption expenditure",
    "General Government Investment": "general government gross fixed capital formation",
    "Total Public Investment": "total public gross fixed capital formation",
}
ANNUAL_GROWTH, QUARTERLY_GROWTH = "Annual growth", "Quarterly growth"

# charts
QUARTERS_PER_YEAR = 4
PERCENT = 100
MILLION = 1_000_000
ORIGINAL = f"Australia. {SERIES_TYPE_NOTES['Original']} "
CURRENT_PRICES = f"{ORIGINAL}Current prices. "
GAP_NOTE = "No data Jun Qtr 2009 to Jun Qtr 2015. "
ALL_LEVELS_NOTE = "All levels, consolidated. "
INTEREST_NOTE = "Excludes superannuation interest. State revenue includes Commonwealth grants. "
FOUR_QUARTERS = "/Year (four-quarter sum)"
LEGEND = {"loc": "best", "fontsize": "small"}
STATES_LEGEND = {"loc": "best", "ncol": 2, "fontsize": "x-small"}


# --- data
@dataclass(frozen=True)
class GfsQuarterly:
    """General government series stitched from every release, quarterly, gaps left as NaN.

    operating: one frame per sector (ALL, CW, SL and each state abbreviation), columns are
    line items, $m. net_debt: CW and STATES_TOTAL at the end of each quarter, $m.
    demand_growth: per DEMAND name, annual and quarterly growth in per cent.
    """

    operating: dict[str, pd.DataFrame]
    net_debt: pd.DataFrame
    demand_growth: dict[str, pd.DataFrame]


def _tables(workbook: bytes) -> dict[str, pd.DataFrame]:
    """Return each numbered table in a workbook, keyed by its title (the text after "Table N.")."""
    tables = {}
    for raw in pd.read_excel(io.BytesIO(workbook), sheet_name=None, header=None).values():
        for cell in raw.iloc[:TITLE_ROWS, 0]:
            match = TABLE_TITLE.match(" ".join(str(cell).split())) if isinstance(cell, str) else None
            if match:
                tables[match.group(1)] = raw
                break
    if not tables:
        raise ValueError("ABS 5519.0: no numbered tables in a workbook")
    return tables


def _find(tables: dict[str, pd.DataFrame], start: str) -> pd.DataFrame | None:
    """Return the table whose title starts with this text, or None when the release does not have it."""
    found = [raw for title, raw in tables.items() if title.startswith(start)]
    if len(found) > 1:
        raise ValueError(f"ABS 5519.0: {len(found)} tables titled {start!r}")
    return found[0] if found else None


def _quarter_columns(raw: pd.DataFrame) -> tuple[int, list[int], list[pd.Period]]:
    """Return a table's header row (the one of quarter labels), its quarter columns and their quarters."""
    header = next(
        (
            row
            for row in range(len(raw))
            if (cells := [c for c in raw.iloc[row, 1:] if pd.notna(c)])
            and all(isinstance(c, str) and QUARTER_LABEL.match(c.strip()) for c in cells)
        ),
        None,
    )
    if header is None:
        raise ValueError("ABS 5519.0: no row of quarter labels")
    if not any(
        isinstance(c, str) and c.strip() == UNITS_MARK for c in raw.iloc[: header + 2].to_numpy().flatten()
    ):
        raise ValueError(f"ABS 5519.0: a table not in {UNITS_MARK}")
    columns, quarters = [], []
    for column in range(1, raw.shape[1]):
        cell = raw.iloc[header, column]
        match = QUARTER_LABEL.match(cell.strip()) if isinstance(cell, str) else None
        if match:
            month, year = match.group(1).lower(), int(match.group(2))
            quarter = next(q for q, name in RELEASE_MONTHS.items() if name == month)
            columns.append(column)
            quarters.append(pd.Period(year=year, quarter=quarter, freq="Q-DEC"))
    return header, columns, quarters


def _rows(raw: pd.DataFrame) -> list[tuple[str, str, pd.Series]]:
    """Return each line of a statement as (section, label, values by quarter).

    Labels are lower case, without footnote marks. A section is named by the first heading
    (a line without values) at the start of the table or after "less" or "equals". An
    unnamed "Total" just before a connector is renamed for the section it totals.
    """
    header, columns, quarters = _quarter_columns(raw)
    lines = []
    for row in range(header + 1, len(raw)):
        cell = raw.iloc[row, 0]
        if not isinstance(cell, str) or not cell.strip():
            continue
        label = FOOTNOTE_MARKS.sub("", " ".join(cell.split())).casefold()
        values = pd.to_numeric(pd.Series(raw.iloc[row, columns].to_list(), index=quarters), errors="coerce")
        lines.append((label, values))
    out = []
    section, heading_due = "", True
    for n, (label, values) in enumerate(lines):
        if label in CONNECTORS:
            heading_due = True
            continue
        if values.isna().all():
            if heading_due and not label.startswith("$"):
                section, heading_due = label, False
            continue
        following = lines[n + 1][0] if n + 1 < len(lines) else ""
        out.append(
            (section, f"{TOTAL} {section}" if label == TOTAL and following in CONNECTORS else label, values)
        )
    return out


def _statement(raw: pd.DataFrame) -> pd.DataFrame:
    """Return a statement's named lines as a frame: line items by quarter (unnamed subtotals dropped)."""
    lines = {label: values for _section, label, values in _rows(raw) if label != TOTAL}
    return pd.DataFrame(lines).T


def _net_debt(raw: pd.DataFrame) -> pd.Series:
    """Return net debt from a balance sheet: deposits, advances, loans and securities owed, less those held."""
    rows = _rows(raw)
    owed = [values for section, label, values in rows if section == LIABILITIES and label in DEBT_LIABILITIES]
    held = [values for section, label, values in rows if section == ASSETS and label in DEBT_ASSETS]
    if len(owed) != len(DEBT_LIABILITIES) or len(held) != len(DEBT_ASSETS):
        raise ValueError("ABS 5519.0: a balance sheet without the expected debt lines")
    return sum(owed[1:], owed[0]) - sum(held[1:], held[0])


def _stitch(vintages: list[pd.DataFrame]) -> pd.DataFrame:
    """Combine releases, oldest first, each with items as rows and quarters as columns.

    Each quarter comes from the latest release with any value for it. Returns quarters by
    items over a full quarterly index, gaps as NaN.
    """
    columns: dict[pd.Period, pd.Series] = {}
    for frame in vintages:
        for quarter in frame.columns:
            if not isinstance(quarter, pd.Period):
                raise TypeError(f"ABS 5519.0: a column {quarter!r} that is not a quarter")
            if frame[quarter].notna().any():
                columns[quarter] = frame[quarter]
    out = pd.DataFrame(columns).T.sort_index()
    index = pd.PeriodIndex(out.index, freq="Q-DEC")
    out.index = index
    return out.reindex(pd.period_range(index.min(), index.max(), freq="Q-DEC")).astype(float)


def _check_identities(frame: pd.DataFrame, where: str) -> None:
    """Raise unless an operating statement adds up to its net operating balance and its net lending."""
    missing = {REVENUE, EXPENSES, NET_OPERATING_BALANCE, NET_ACQUISITION, NET_LENDING} - set(frame.index)
    if missing:
        raise KeyError(f"ABS 5519.0 {where}: missing {sorted(missing)}")
    lines = frame.T
    for gap in (
        lines[REVENUE] - lines[EXPENSES] - lines[NET_OPERATING_BALANCE],
        lines[NET_OPERATING_BALANCE] - lines[NET_ACQUISITION] - lines[NET_LENDING],
    ):
        if (gap.dropna().abs() > IDENTITY_TOLERANCE).any():
            raise ValueError(f"ABS 5519.0 {where}: a statement that does not add up:\n{gap}")


def _releases() -> list[tuple[pd.Period, dict[str, pd.DataFrame]]]:
    """Return every release's tables, oldest first, each with its quarter."""
    latest_tables = _tables(release_workbook(LATEST, frozen=False))
    latest_all = _find(latest_tables, OPERATING[ALL])
    if latest_all is None:
        raise ValueError("ABS 5519.0: the latest release has no all-levels operating statement")
    latest = _statement(latest_all).columns.max()
    if not isinstance(latest, pd.Period):
        raise TypeError("ABS 5519.0: the latest release's columns are not quarters")
    releases: list[tuple[pd.Period, dict[str, pd.DataFrame]]] = []
    for quarter in pd.period_range(FIRST_RELEASE, latest - 1, freq="Q-DEC"):
        if NOT_PUBLISHED[0] <= quarter <= NOT_PUBLISHED[1]:
            continue
        month = RELEASE_MONTHS[quarter.quarter]
        page = (
            ARCHIVE.format(month=month.title(), year=quarter.year)
            if quarter < FIRST_ON_SITE
            else f"{SITE}{month}-{quarter.year}"
        )
        releases.append((quarter, _tables(release_workbook(page, frozen=True))))
    releases.append((latest, latest_tables))
    return releases


def _operating(releases: list[tuple[pd.Period, dict[str, pd.DataFrame]]]) -> dict[str, pd.DataFrame]:
    """Stitch each sector's operating statements, skipping any that do not add up.

    A few archive tables have their labels a row out of line with their values. Such a table
    is skipped only when every quarter it holds comes from another release; otherwise this raises.
    """
    sectors = OPERATING | STATES
    vintages: dict[str, list[pd.DataFrame]] = {sector: [] for sector in sectors}
    skipped = []
    for release, tables in releases:
        for sector, start in sectors.items():
            raw = _find(tables, start)
            if raw is None:
                continue
            frame = _statement(raw)
            try:
                _check_identities(frame, f"{release} {sector}")
            except (KeyError, ValueError) as error:
                skipped.append((sector, frame, str(error).splitlines()[0]))
                continue
            vintages[sector].append(frame)
    if any(not frames for frames in vintages.values()):
        raise ValueError("ABS 5519.0: an operating statement missing from every release")
    stitched = {sector: _stitch(frames) for sector, frames in vintages.items()}
    for sector, frame, problem in skipped:
        held = frame.columns[frame.notna().any()]
        if stitched[sector][REVENUE].reindex(held).isna().any():
            raise ValueError(f"{problem}, and no other release replaces it")
        print(f"Skipped (another release replaces it): {problem}")
    return stitched


def fetch() -> GfsQuarterly:
    """Fetch every release since March 2005, check each operating statement adds up, and stitch them."""
    releases = _releases()
    debt: list[pd.DataFrame] = []
    growth: dict[str, list[pd.DataFrame]] = {ANNUAL_GROWTH: [], QUARTERLY_GROWTH: []}
    for release, tables in releases:
        if release >= FIRST_BALANCE_SHEETS:
            sheets = {key: _find(tables, start) for key, start in BALANCE_SHEETS.items()}
            debt.append(pd.DataFrame({key: _net_debt(raw) for key, raw in sheets.items() if raw is not None}).T)
        key_measures = _find(tables, KEY_MEASURES)
        if key_measures is not None:
            volumes = _statement(key_measures).loc[list(DEMAND.values())].T
            growth[ANNUAL_GROWTH].append(volumes.pct_change(QUARTERS_PER_YEAR, fill_method=None).T * PERCENT)
            growth[QUARTERLY_GROWTH].append(volumes.pct_change(1, fill_method=None).T * PERCENT)
    if not debt or not growth[ANNUAL_GROWTH]:
        raise ValueError("ABS 5519.0: balance sheets or key measures missing from every release")

    annual, quarterly = _stitch(growth[ANNUAL_GROWTH]), _stitch(growth[QUARTERLY_GROWTH])
    net_debt = _stitch(debt)
    if set(net_debt.columns) != set(BALANCE_SHEETS):
        raise ValueError("ABS 5519.0: a balance sheet missing from every release")
    return GfsQuarterly(
        operating=_operating(releases),
        net_debt=net_debt,
        demand_growth={
            name: pd.DataFrame({ANNUAL_GROWTH: annual[item], QUARTERLY_GROWTH: quarterly[item]}).dropna()
            for name, item in DEMAND.items()
        },
    )


# --- charts
def headlines(data: GfsQuarterly) -> None:
    """Chart revenue, expenses and the two balances for all levels of government.

    Four-quarter sums over the whole history, and each quarter over the recent window.
    """
    for name, item in HEADLINE.items():
        series = data.operating[ALL][item]
        title = f"General Government {name}: All Levels"
        annual, units = ra.recalibrate(series.rolling(QUARTERS_PER_YEAR).sum(), UNITS)
        mg.line_plot_finalise(
            annual,
            title=title,
            ylabel=f"{units}{FOUR_QUARTERS}",
            dropna=False,
            annotate=True,
            rounding=1,
            y0=True,
            rfooter=RFOOTER,
            lfooter=f"{CURRENT_PRICES}{ALL_LEVELS_NOTE}{GAP_NOTE}",
        )
        recent, units = ra.recalibrate(series.iloc[quarterly_plot_times[-1] :].to_frame(name), UNITS)
        mg.bar_plot_finalise(
            recent,
            title=title,
            tag="quarterly",
            ylabel=f"{units}/Quarter",
            annotate=True,
            rounding=1,
            y0=True,
            legend=False,
            rfooter=RFOOTER,
            lfooter=f"{CURRENT_PRICES}{ALL_LEVELS_NOTE}",
        )


def net_lending_to_gdp(data: GfsQuarterly) -> None:
    """Chart all-levels net lending as a share of GDP, both summed over four quarters."""
    gdp, gdp_units = get_gdp("CP", "O")
    if gdp_units != "$ Millions":
        raise ValueError(f"GDP in {gdp_units}, not $ Millions")
    lending = data.operating[ALL][NET_LENDING]
    share = (
        lending.rolling(QUARTERS_PER_YEAR).sum()
        / gdp.reindex(lending.index).rolling(QUARTERS_PER_YEAR).sum()
        * PERCENT
    )
    mg.line_plot_finalise(
        share,
        title="General Government Net Lending: Per Cent of GDP",
        ylabel="Per cent (four-quarter sums)",
        dropna=False,
        annotate=True,
        rounding=1,
        y0=True,
        rfooter=WITH_GDP_SOURCE,
        lfooter=f"{CURRENT_PRICES}{ALL_LEVELS_NOTE}GDP = gross domestic product. {GAP_NOTE}",
    )


def commonwealth_and_states(data: GfsQuarterly) -> None:
    """Chart net lending for the Commonwealth against state and local government, four-quarter sums."""
    frame = pd.DataFrame(
        {sector: data.operating[sector][NET_LENDING].rolling(QUARTERS_PER_YEAR).sum() for sector in (CW, SL)}
    )
    frame, units = ra.recalibrate(frame, UNITS)
    mg.line_plot_finalise(
        frame,
        title="General Government Net Lending: Commonwealth and State and Local",
        ylabel=f"{units}{FOUR_QUARTERS}",
        dropna=False,
        annotate=True,
        rounding=1,
        y0=True,
        legend=LEGEND,
        rfooter=RFOOTER,
        lfooter=f"{CURRENT_PRICES}{GAP_NOTE}",
    )


def tax_growth(data: GfsQuarterly) -> None:
    """Chart taxation revenue (all levels) against the same quarter a year earlier.

    The whole history as a line, the recent window as bars.
    """
    growth = (
        data.operating[ALL][TAX].pct_change(QUARTERS_PER_YEAR, fill_method=None).rename("Taxation revenue")
        * PERCENT
    )
    title = "General Government Taxation Revenue: Growth on a Year Earlier"
    mg.line_plot_finalise(
        growth,
        title=title,
        ylabel="Per cent",
        dropna=False,
        annotate=True,
        rounding=1,
        y0=True,
        rfooter=RFOOTER,
        lfooter=f"{CURRENT_PRICES}{ALL_LEVELS_NOTE}{GAP_NOTE}",
    )
    mg.bar_plot_finalise(
        growth.iloc[quarterly_plot_times[-1] :].to_frame(),
        title=title,
        tag="recent",
        ylabel="Per cent",
        annotate=True,
        rounding=1,
        y0=True,
        legend=False,
        rfooter=RFOOTER,
        lfooter=f"{CURRENT_PRICES}{ALL_LEVELS_NOTE}",
    )


def interest_burden(data: GfsQuarterly) -> None:
    """Chart interest expenses as a share of revenue for each level of government, four-quarter sums."""
    frame = pd.DataFrame(
        {
            sector: data.operating[sector][INTEREST].rolling(QUARTERS_PER_YEAR).sum()
            / data.operating[sector][REVENUE].rolling(QUARTERS_PER_YEAR).sum()
            * PERCENT
            for sector in (ALL, CW, SL)
        }
    )
    mg.line_plot_finalise(
        frame,
        title="General Government Interest Expenses: Per Cent of Revenue",
        ylabel="Per cent (four-quarter sums)",
        dropna=False,
        annotate=True,
        rounding=1,
        legend=LEGEND,
        rfooter=RFOOTER,
        lfooter=f"{ORIGINAL}{INTEREST_NOTE}{GAP_NOTE}",
    )


def states_operating_balance(data: GfsQuarterly) -> None:
    """Chart each state's net operating balance per person, four-quarter sums."""
    per_person = {}
    for abbr, state in STATES.items():
        balance = data.operating[abbr][NET_OPERATING_BALANCE].rolling(QUARTERS_PER_YEAR).sum() * MILLION
        population, _units = get_state_erp(state)
        per_person[abbr] = balance / population.reindex(balance.index).ffill()
    mg.line_plot_finalise(
        pd.DataFrame(per_person),
        title="Net Operating Balance per Person: States and Territories",
        ylabel="$ per person (four-quarter sum)",
        color=[mg.get_color(state) for state in STATES.values()],
        dropna=False,
        annotate=True,
        rounding=0,
        fontsize="x-small",
        y0=True,
        legend=STATES_LEGEND,
        rfooter=WITH_ERP_SOURCE,
        lfooter=f"{CURRENT_PRICES}State and local. Latest population carried forward. {GAP_NOTE}",
    )


def net_debt(data: GfsQuarterly) -> None:
    """Chart general government net debt for the Commonwealth and the states, end of quarter."""
    frame, units = ra.recalibrate(data.net_debt[[CW, STATES_TOTAL]], UNITS)
    mg.line_plot_finalise(
        frame,
        title="General Government Net Debt: Commonwealth and States",
        ylabel=units,
        annotate=True,
        rounding=1,
        y0=True,
        legend=LEGEND,
        rfooter=RFOOTER,
        lfooter=f"{CURRENT_PRICES}End of quarter. Debt owed (deposits, loans, securities) less debt held. ",
    )


def public_demand(data: GfsQuarterly) -> None:
    """Chart growth in public consumption and investment: the public sector's part of the coming GDP release."""
    for name, growth in data.demand_growth.items():
        mg.growth_plot_finalise(
            growth,
            title=f"{name}: Growth",
            ylabel="Per cent",
            rfooter=RFOOTER,
            lfooter="Australia. Seasonally adjusted. Chain volume measures. ",
        )


# --- table of contents, in run order
CHARTS = (
    (headlines, ()),
    (net_lending_to_gdp, ()),
    (commonwealth_and_states, ()),
    (tax_growth, ()),
    (interest_burden, ()),
    (states_operating_balance, ()),
    (net_debt, ()),
    (public_demand, ()),
)
