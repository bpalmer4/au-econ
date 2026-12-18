"""Labour Force unemployment rate charts: long run, inflation regime, Sahm rule, conditions and the cash rate."""

# --- dependencies
from typing import TYPE_CHECKING, Any

import matplotlib.pyplot as plt
import pandas as pd
from mgplot import bar_plot, finalise_plot, line_plot, line_plot_finalise, run_plot_finalise
from mgplot.utilities import get_color_list

from au_econ.charting.footers import SERIES_TYPE_NOTES
from au_econ.charting.inflation_backplane import (
    BACKPLANE_LHEADER,
    BACKPLANE_MONTHLY_LFOOTER,
    MONTHLY,
    inflation_backplane,
    quarterly_inflation,
)
from au_econ.charting.windows import MONTHS_PER_YEAR, RECENT_YEARS
from au_econ.releases.abs.labour_force_6202.common import (
    EMPLOYED,
    FT_PT_DIDS,
    LABOUR_FORCE,
    MAIN,
    SEASONALLY_ADJUSTED,
    THOUSANDS_PER_MONTH,
    TREND,
    UNEMPLOYMENT_RATE,
    breakeven_jobs_growth,
    get_series,
    line_starts,
)
from au_econ.series.labour import get_unemployment_backcast_stats, get_unemployment_rate
from au_econ.series.rates import INTERBANK_TABLE, get_cash_rate, get_interbank_rate

if TYPE_CHECKING:
    from au_econ.sources.abs import AbsRelease

# --- constants
PER_CENT_OF_LABOUR_FORCE = "Per cent of Labour Force"
SAHM_THRESHOLDS = (0.5, 0.75)  # percentage points above the prior 12-month minimum
SAHM_AVERAGE = 3  # months in the rolling average
SAHM_COLOUR, SAHM_ALPHA = "darkorange", 0.5
SAHM_LINE_COLOUR = "blue"
SAHM_LFOOTER = (
    "Australia. Seasonally adjusted. Monthly data. Current 3m MA vs prior 12-month minimum (months -12 to -1)."
)
SAHM_RHEADER_VALUES = 3  # latest values shown in the header
POLICY_MONTHS = 6  # the backplane shades the change in the interbank rate over this many months
POLICY_DEADBAND = 0.1  # percentage points: smaller changes are left unshaded
POLICY_STEPS = (1.0, 2.0)  # percentage points where the shading steps darker
POLICY_ALPHAS = (0.08, 0.16, 0.25)  # one alpha per step, smallest change first
POLICY_DIRECTIONS = {"Tightening": "tab:red", "Easing": "tab:green"}
POLICY_LHEADER = f"Shaded by the {POLICY_MONTHS}-month change in the interbank overnight rate"
CONDITIONS_THRESHOLD = 0.025  # turning-point threshold, percentage points
CONDITIONS_FROM = pd.Period("2001-08", freq="M")
HARDER, EASIER = "Getting harder to find a job", "Getting easier to find a job"
CONDITIONS = (("up", HARDER), ("down", EASIER), ("both", (HARDER, EASIER)))  # direction, highlight label
OCR_COMPARISON_FROM = "1993-01-01"
PANELS_FIGSIZE = (9.0, 6.5)  # inches: taller than the single-panel default, to fit two panels
SERIES_TYPES = ((SEASONALLY_ADJUSTED, "Seasonally adjusted"), (TREND, "Trend"))  # ABS name, legend label
PANEL_MONTHS = MONTHS_PER_YEAR * RECENT_YEARS - 1  # the changes within five years of levels
BREAKEVEN = "Breakeven"
BREAKEVEN_COLOUR = "darkgreen"  # apart from the blue bars and the orange trend
BREAKEVEN_NOTE = "Breakeven: jobs growth that holds the unemployment and participation rates as population grows."


# --- helpers
def _policy_spans(index: pd.PeriodIndex) -> list[dict[str, Any]]:
    """Return finalise_plot axvspan dicts shading the months in index by monetary policy direction.

    Each month is shaded by the change in the interbank overnight rate over the POLICY_MONTHS
    to it: red for tightening, green for easing, darker at each of POLICY_STEPS, and unshaded
    within POLICY_DEADBAND of no change. Zero-width labelled key spans lead, for the legend;
    then one span per run of consecutive months at the same direction and step.
    """
    rate = get_interbank_rate()
    change = (rate - rate.shift(POLICY_MONTHS)).reindex(index)
    edges = (POLICY_DEADBAND, *POLICY_STEPS)
    spans: list[dict[str, Any]] = []
    for direction, colour in POLICY_DIRECTIONS.items():
        for step, alpha in enumerate(POLICY_ALPHAS):
            label = (
                f"{direction} {edges[step]:g}pp+"
                if step + 1 == len(edges)
                else f"{direction} {edges[step]:g}-{edges[step + 1]:g}pp"
            )
            spans.append(
                {
                    "xmin": index[0],
                    "xmax": index[0],
                    "color": colour,
                    "alpha": alpha,
                    "linewidth": 0,
                    "label": label,
                }
            )

    # (direction, step) for each month; None where unshaded
    shades = [
        None
        if pd.isna(value) or abs(value) <= POLICY_DEADBAND
        else ("Tightening" if value > 0 else "Easing", sum(abs(value) >= edge for edge in POLICY_STEPS))
        for value in change.to_numpy(dtype=float)
    ]
    run_start = 0
    for position in range(1, len(shades) + 1):
        if position < len(shades) and shades[position] == shades[run_start]:
            continue
        shade = shades[run_start]
        if shade is not None:
            direction, step = shade
            spans.append(
                {
                    "xmin": index[run_start],
                    "xmax": index[position - 1] + 1,
                    "color": POLICY_DIRECTIONS[direction],
                    "alpha": POLICY_ALPHAS[step],
                    "linewidth": 0,
                    "zorder": 0,
                }
            )
        run_start = position
    return spans


type Panel = tuple[pd.DataFrame, str, str, int, bool]  # data, title, y-axis label, rounding, drawn as bars


def _adjusted_and_trend(release: AbsRelease, did: str) -> pd.DataFrame:
    """Return the seasonally adjusted and trend series for a main table description, as labelled columns."""
    return pd.DataFrame(
        {label: get_series(release, MAIN, did, stype, exact_match=True)[0] for stype, label in SERIES_TYPES}
    )


def _employment_panel(release: AbsRelease) -> Panel:
    """Return the panel for the monthly change in all employment, with breakeven jobs growth."""
    change = _adjusted_and_trend(release, EMPLOYED).diff()
    return (
        change.assign(**{BREAKEVEN: breakeven_jobs_growth(release)[0]}).iloc[-PANEL_MONTHS:],
        "Monthly change in employment",
        THOUSANDS_PER_MONTH,
        0,
        True,
    )


def _plot_panels(panels: tuple[Panel, ...], *, filename: str, source: str) -> None:
    """Draw one chart of stacked panels, with the breakeven note in its footer.

    The seasonally adjusted series are bars (the changes) or a line (the levels), with the trend
    series as a line over them; each series keeps one colour across the panels.
    """
    for frame, title, *_rest in panels:
        if frame.isna().all().any():
            raise ValueError(f"No recent data for one of the series in: {title}")
    adjusted = SERIES_TYPES[0][1]
    legend = {"loc": "best", "fontsize": "x-small"}

    _fig, axes = plt.subplots(len(panels), 1, figsize=PANELS_FIGSIZE, sharex=True)
    for position, (ax, (frame, title, ylabel, rounding, bars)) in enumerate(zip(axes, panels, strict=True)):
        defaults = get_color_list(len(SERIES_TYPES))
        colours = [*defaults, BREAKEVEN_COLOUR] if BREAKEVEN in frame else defaults
        if bars:
            bar_plot(frame[adjusted], ax=ax, color=colours[0], annotate=False, label_series=True)
            # the adjusted column, blank but for its latest value, draws nothing but labels the last bar;
            # the other columns keep mgplot from trimming the leading blanks
            lines = frame.assign(**{adjusted: frame[adjusted].where(frame.index == frame.index[-1])})
            line_plot(
                lines,
                ax=ax,
                color=colours,
                annotate=True,
                rounding=rounding,
                label_series=[column != adjusted for column in lines.columns],
                dropna=False,
            )
        else:
            line_plot(frame, ax=ax, color=colours, annotate=True, rounding=rounding)
        if position < len(panels) - 1:
            finalise_plot(ax, title=title, ylabel=ylabel, y0=True, legend=legend, axes_only=True)
            continue
        finalise_plot(
            ax,
            title=title,
            ylabel=ylabel,
            y0=True,
            legend=legend,
            filename=filename,
            lfooter=f"Australia. Monthly data. {BREAKEVEN_NOTE}",
            rfooter=source,
            figsize=PANELS_FIGSIZE,
        )


# --- charts
def long_run_unemployment(release: AbsRelease) -> None:
    """Chart the unemployment rate spliced back to 1950, and print the backcast fit statistics."""
    rate, units, _stype = get_unemployment_rate()  # seasonally adjusted throughout
    fit = get_unemployment_backcast_stats()
    line_plot_finalise(
        rate,
        title="Australian Unemployment Rate: Long Run (1950 to current)",
        ylabel=units,
        annotate=True,
        rfooter=f"{release.source}, 1364.0.15.003; RBA: OP8",
        # abbreviated: the full wording runs into the rfooter
        lfooter="Australia. Seas adj. Monthly LFS over qtly Modellers' DB (pre-1978) "
        "over modelled CES rate (pre-1959). ",
        y0=True,
    )
    print(
        f"CES backcast fit: r2={fit['r2']:.3f}, resid_sd={fit['resid_sd']:.3f}, "
        f"n={fit['n']:.0f}; fitted over CES {fit['fitted_ces_min']:.1f}-"
        f"{fit['fitted_ces_max']:.1f}%, projected over CES "
        f"{fit['projected_ces_min']:.1f}-{fit['projected_ces_max']:.1f}%"
    )


def inflation_regime(release: AbsRelease) -> None:
    """Chart the unemployment rate over the inflation backplane, from the first trimmed mean month."""
    rate, units = get_series(release, MAIN, UNEMPLOYMENT_RATE, SEASONALLY_ADJUSTED)
    first_month = quarterly_inflation().index[0].asfreq(MONTHLY, how="start")
    rate = rate.dropna()
    rate = rate[rate.index >= first_month].rename("Unemployment rate")
    if rate.empty:
        raise ValueError(f"No unemployment rate data from {first_month}")
    for start in line_starts:
        data = rate.iloc[start:]
        if not isinstance(data.index, pd.PeriodIndex):
            raise TypeError(f"Expected a PeriodIndex, got {type(data.index)}")
        ax = line_plot(data, annotate=True, rounding=1)
        ax = inflation_backplane(data.index, ax)
        finalise_plot(
            ax,
            title="Unemployment Rate: Against the Inflation Regime",
            ylabel=units,
            lheader=BACKPLANE_LHEADER,
            legend={"loc": "best", "fontsize": "x-small", "ncol": 2},
            lfooter=f"Australia. {SERIES_TYPE_NOTES[SEASONALLY_ADJUSTED]} Monthly. {BACKPLANE_MONTHLY_LFOOTER}",
            rfooter=f"{release.source}, 6401.0",
            tag=f"start{start}",
        )


def sahm(release: AbsRelease) -> None:
    """Sahm rule: rises in the 3-month average unemployment rate over its prior 12-month minimum."""
    rate, _units = get_series(release, MAIN, UNEMPLOYMENT_RATE, SEASONALLY_ADJUSTED, exact_match=True)
    frame = pd.DataFrame()
    distances = pd.DataFrame()  # how far the 3-month average sits above each trigger level
    trips: dict[float, float] = {}  # threshold: unemployment rate needed next month to trip it
    for threshold in SAHM_THRESHOLDS:
        # shade the months the 3-month average rose more than threshold above its prior 12-month minimum
        average = rate.rolling(SAHM_AVERAGE).mean().rename("3 Month rolling average unemployment rate")
        minimum = average.rolling(MONTHS_PER_YEAR).min()
        prior_minimum = minimum.shift(1)  # the 12 months before the current one
        flags = prior_minimum < average - threshold
        index = flags.index
        if not isinstance(index, pd.PeriodIndex):
            raise TypeError(f"Expected a PeriodIndex, got {type(index).__name__}")
        runs: list[tuple[pd.Period, pd.Period]] = []  # (first, last) of each run of flagged months
        start: pd.Period | None = None
        for position, (period, flag) in enumerate(zip(index, flags, strict=True)):
            if flag and start is None:
                start = period
            if start is not None and not flag:
                runs.append((start, index[position - 1]))
                start = None
        if start is not None:
            runs.append((start, index[-1]))
        spans: list[dict[str, Any]] = [
            {"xmin": first, "xmax": last + 1, "color": SAHM_COLOUR, "alpha": SAHM_ALPHA} for first, last in runs
        ]
        if spans:
            spans[0]["label"] = f"Growth > {threshold} percentage points over minimum through the year"
        ax = line_plot(average, color=SAHM_LINE_COLOUR)
        recent = {
            name: ", ".join(str(x) for x in series.iloc[-SAHM_RHEADER_VALUES:].round(2))
            for name, series in (("rate", rate), ("average", average))
        }
        # next month is judged against the minimum of the 12 months to this one; its 3-month
        # average is the latest two rates plus next month's, so the rate that trips the rule is
        base = minimum.iloc[-1]
        base_period = average.iloc[-MONTHS_PER_YEAR:].idxmin()  # the month the base was set
        if not isinstance(base_period, pd.Period):
            raise TypeError(f"Expected a Period, got {type(base_period).__name__}")
        base_month = base_period.strftime("%b %Y")
        needed = SAHM_AVERAGE * (base + threshold) - rate.iloc[-(SAHM_AVERAGE - 1) :].sum()
        trips[threshold] = needed
        finalise_plot(
            ax,
            title=f"Unemployment Rate: Rises over {threshold}pp Through the Year",
            ylabel=PER_CENT_OF_LABOUR_FORCE,
            y0=True,
            axvspan=spans,
            legend={"loc": "best", "fontsize": 8},
            rfooter=release.source,
            lfooter=SAHM_LFOOTER,
            rheader=f"Last 3 UER: {recent['rate']};  "
            f"Last 3m MA: {recent['average']};  "
            f"Base: {base:.2f} ({base_month});  "
            f"UER needed to trip next month: >{needed:.2f}",
        )
        frame["Unemployment Rate 3 month MA"] = average
        frame[f"Prior 12 month minimum + {threshold}pp"] = prior_minimum + threshold
        distances[f"Sahm rule at +{threshold}pp"] = average - (prior_minimum + threshold)
    trip_header = f"Base: {base:.2f} ({base_month});  UER needed to trip next month: " + ", ".join(
        f">{needed:.2f} (+{threshold}pp)" for threshold, needed in trips.items()
    )
    line_plot_finalise(
        frame,
        title=f"Unemployment Rate: Sahm Thresholds at {', '.join(f'+{x}pp' for x in SAHM_THRESHOLDS)}",
        ylabel=PER_CENT_OF_LABOUR_FORCE,
        y0=True,
        rfooter=release.source,
        lfooter=SAHM_LFOOTER,
        rheader=trip_header,
        width=[2, 1.5, 1.5, 1.5],
        style=["-", "-", "--", ":"],
    )
    line_plot_finalise(
        distances,
        title="Unemployment Rate: Sahm Rule Distance Above Thresholds",
        ylabel="Percentage points",
        y0=True,
        annotate=True,
        rounding=3,
        rfooter=release.source,
        lfooter=SAHM_LFOOTER,
        rheader=trip_header,
    )
    distances = distances.dropna(how="all")  # the first 3 + 12 months have no indicator
    distance_index = distances.index
    if not isinstance(distance_index, pd.PeriodIndex):
        raise TypeError(f"Expected a PeriodIndex, got {type(distance_index).__name__}")
    ax = line_plot(distances, annotate=True, rounding=3)
    finalise_plot(
        ax,
        title="Unemployment Rate: Sahm Rule Distance Above Thresholds",
        ylabel="Percentage points",
        y0=True,
        axvspan=_policy_spans(distance_index),
        legend={"loc": "upper right", "fontsize": "x-small", "ncol": 2},
        lheader=POLICY_LHEADER,
        rfooter=f"{release.source}; RBA: {INTERBANK_TABLE}",
        lfooter=SAHM_LFOOTER,
        tag="monetary-policy",
    )


def conditions(release: AbsRelease) -> None:
    """Highlight runs of rising and falling trend unemployment: a harder or easier market to find a job."""
    rate, _units = get_series(release, MAIN, UNEMPLOYMENT_RATE, TREND)
    rate = rate.rename("Unemployment rate")
    for direction, label in CONDITIONS:
        lfooter = (
            f"Australia. {SERIES_TYPE_NOTES[TREND]} Turning-point threshold = {CONDITIONS_THRESHOLD}pp. "
            + (
                "Blue=stronger (it is harder to find workers/easier to get a job). "
                if direction in ("down", "both")
                else ""
            )
            + ("Gold=weaker. " if direction in ("up", "both") else "")
        )
        run_plot_finalise(
            rate,
            direction=direction,
            threshold=CONDITIONS_THRESHOLD,
            plot_from=CONDITIONS_FROM,
            title="Unemployment Rate: Labour Market Conditions",
            ylabel=PER_CENT_OF_LABOUR_FORCE,
            lfooter=lfooter,
            rfooter=release.source,
            annotate=True,
            drawstyle=None,
            highlight_label=label,
            label_series=True,
            tag=direction,
        )


def employment_and_unemployment(release: AbsRelease) -> None:
    """Three panels over the recent window: employment change, unemployment rate, and its change.

    The employment panel adds breakeven jobs growth (common.breakeven_jobs_growth) as a third line.
    """
    rate = _adjusted_and_trend(release, UNEMPLOYMENT_RATE)
    panels = (
        _employment_panel(release),
        (rate.iloc[-PANEL_MONTHS:], "Unemployment rate", PER_CENT_OF_LABOUR_FORCE, 2, False),
        (
            rate.diff().iloc[-PANEL_MONTHS:],
            "Monthly change in the unemployment rate",
            "Percentage points",
            2,
            True,
        ),
    )
    _plot_panels(panels, filename="Employment and Unemployment", source=release.source)


def employment_part_time_and_full_time(release: AbsRelease) -> None:
    """Three panels over the recent window: the change in part-time, full-time and all employment.

    The all employment panel is the one in employment_and_unemployment, breakeven line included.
    """
    part_time, full_time = (
        (
            _adjusted_and_trend(release, FT_PT_DIDS[label]).diff().iloc[-PANEL_MONTHS:],
            f"Monthly change in {label.lower()} employment",
            THOUSANDS_PER_MONTH,
            0,
            True,
        )
        for label in ("Part-time", "Full-time")
    )
    _plot_panels(
        (part_time, full_time, _employment_panel(release)),
        filename="Employment Part-time and Full-time",
        source=release.source,
    )


def unemployment_and_ocr(release: AbsRelease) -> None:
    """Compare the 12-month change in the unemployment rate with the 12-month change in the cash rate."""
    employed, _ = get_series(release, MAIN, EMPLOYED, SEASONALLY_ADJUSTED, exact_match=True)
    labour_force, _ = get_series(release, MAIN, LABOUR_FORCE, SEASONALLY_ADJUSTED, exact_match=True)
    rate = ((1 - employed / labour_force) * 100).dropna()
    rate_change = rate.diff(MONTHS_PER_YEAR)[OCR_COMPARISON_FROM:]
    cash_change = get_cash_rate().diff(MONTHS_PER_YEAR)[OCR_COMPARISON_FROM:]
    frame = pd.DataFrame(
        {
            "12 Month Change in Unemployment Rate": rate_change,
            "12 Month Change in RBA Cash Rate": cash_change,
        }
    )
    line_plot_finalise(
        frame,
        title="12 Month Change in Unemployment Rate & RBA OCR",
        ylabel="Percentage Points",
        annotate=True,
        rounding=2,
        y0=True,
        rfooter=f"{release.source}; RBA: A2",
        lfooter="Australia. Seasonally adjusted. UER and its 12 month difference "
        "calculated from the ABS LFS. RBA OCR on a monthly basis.",
        legend={"loc": "best", "fontsize": 9},
    )


# --- table of contents, in run order
CHARTS = (
    (long_run_unemployment, ()),
    (inflation_regime, ()),
    (sahm, ()),
    (conditions, ()),
    (employment_and_unemployment, ()),
    (employment_part_time_and_full_time, ()),
    (unemployment_and_ocr, ()),
)
