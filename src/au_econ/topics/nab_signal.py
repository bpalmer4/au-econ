"""NAB business conditions as a lead on the labour market.

Monthly, on three-month rolling averages: NAB business conditions (RBA H3) against the
change in the employment-to-population ratio and the unemployment rate (6202.0, seasonally
adjusted) over the next three and six months. A benchmark using only the measure's own
change over the last three months is compared with the benchmark plus NAB: in sample by
period, and out of sample on an expanding window. The model fitted from 2008 forecasts the
employment-to-population ratio from the latest LFS month, and gives the NAB level that holds
it steady. Any row reaching into 2020-2021 is left out of every fit.

Every chart is on NAB's headline scale, the net balance NAB publishes. RBA H3 does not carry
the headline: its series is NAB business conditions as a deviation from NAB's long-run
average (seasonally adjusted, percentage points). fetch() adds NAB_LONG_RUN_AVERAGE back to
turn it into the headline. NAB's average is not published with H3; it is worked out from
months that have both the H3 figure and NAB's headline. NAB rounds its headline to whole
numbers, so each such month only places the average within one point; the months together
narrow it to the value used. Each run, fetch() checks it against every month in
NAB_HEADLINES that H3 also carries, and prints an alert for any month it does not reproduce.

The NAB survey is published days before the RBA adds it to H3: add the new month to
NAB_HEADLINES, and leave it there once H3 carries it, to keep the check going. NAB also
usually comes out before the LFS for the same month; the forecast then uses the latest three
NAB months with the latest LFS month.
"""

# --- dependencies
from dataclasses import dataclass

import numpy as np
import pandas as pd
import readabs as ra
from matplotlib.axes import Axes
from mgplot import fill_between_plot, finalise_plot, line_plot, line_plot_finalise, scatter_plot
from readabs import metacol as mc
from statsmodels.regression.linear_model import OLS, RegressionResults
from statsmodels.tools.tools import add_constant

from au_econ.charting.footers import data_to
from au_econ.sources import rba

# --- module contract
RELEASE = ("nab-signal",)
TOPICS = ("business", "jobs")
TITLE = "NAB Labour Signal"

# --- constants
# NAB business conditions as NAB publishes them (whole numbers), by month; add each new month.
# Months RBA H3 does not yet carry are appended to the series. Months it does carry are kept:
# each run checks NAB_LONG_RUN_AVERAGE against them.
NAB_HEADLINES: dict[str, float] = {"2026-07": 4, "2026-08": -1, "2026-09": -1, "2026-10": -2, "2026-11": -11}
HEADLINE_ROUNDING = 0.5  # NAB rounds its headline to whole numbers

# Added to RBA H3 (deviation from NAB's long-run average) to give NAB's headline; see the docstring.
# H3 + 3.2, rounded, reproduces each month in NAB_HEADLINES that H3 carries.
NAB_LONG_RUN_AVERAGE = 3.2

RBA_TABLE = "H3"
RBA_IDS = {"NAB business conditions": "GICNBC"}
LFS_CATALOGUE = "6202.0"
LFS_TABLE = "62020001"
SA = "Seasonally Adjusted"
MEASURES = {  # key: (data item description, chart label)
    "ep": ("Employment to population ratio ;  Persons ;", "Employment to Population Ratio"),
    "ur": ("Unemployment rate ;  Persons ;", "Unemployment Rate"),
}
FORECAST_MEASURE = "ep"
AVERAGE = 3  # months in each rolling average, and the span of the benchmark's last change
HORIZONS = (3, 6)  # months ahead
CHART_HORIZON = 6  # the scatters and the steady level use the change over the next six months
COVID_YEARS = (2020, 2021)  # left out of every fit
MODEL_FROM = 2008  # the forecasting model is fitted from here
ERAS = {  # name: (first year, last year, colour)
    "1997-2007": (1997, 2007, "darkorange"),
    "2008-2019": (2008, 2019, "mediumseagreen"),
    "2022-present": (2022, 9999, "darkblue"),
}
OOS_FIRST_FIT = 120  # months available before the first out-of-sample forecast
INTERVAL = 0.8  # prediction interval coverage
FORECAST_HISTORY = 60  # months of history shown before the forecast
SOURCE = "ABS: 6202.0; RBA: H3"
NAB_NOTE = "NAB: National Australia Bank. "
LEGEND = {"loc": "best", "fontsize": "x-small"}
RULE_WIDTH = 1.5  # the reference lines: latest NAB reading, steady level


@dataclass(frozen=True)
class NabSignalData:
    """Monthly NAB business conditions (with any manual readings) and the monthly LFS measures."""

    nab: pd.Series
    manual: tuple[str, ...]  # months taken from NAB_HEADLINES
    levels: dict[str, pd.Series]  # MEASURES key: seasonally adjusted monthly series


# --- data
def fetch() -> NabSignalData:
    """Fetch NAB business conditions from RBA H3, append manual readings, and fetch the LFS measures."""
    h3, _meta = rba.get_table(RBA_TABLE)
    deviation = pd.to_numeric(h3[RBA_IDS["NAB business conditions"]], errors="coerce").dropna()
    if deviation.empty or not isinstance(deviation.index, pd.PeriodIndex):
        raise ValueError("RBA H3: no monthly NAB business conditions")
    nab = deviation + NAB_LONG_RUN_AVERAGE
    headlines = pd.Series(
        list(NAB_HEADLINES.values()), index=pd.PeriodIndex(list(NAB_HEADLINES), freq="M"), dtype=float
    ).sort_index()
    in_h3 = headlines.index.isin(deviation.index)
    checked = headlines[in_h3]
    h3_values = deviation.reindex(checked.index)
    failed = (checked - h3_values - NAB_LONG_RUN_AVERAGE).abs() > HEADLINE_ROUNDING
    for month, headline, h3_value in zip(checked.index[failed], checked[failed], h3_values[failed], strict=True):
        print(
            f"ALERT: NAB's long-run average may have changed. {month}: NAB {headline:+.0f},"
            f" RBA H3 {h3_value:+.2f}, so the average is {headline - h3_value:.2f}"
            f" +/- {HEADLINE_ROUNDING}; NAB_LONG_RUN_AVERAGE is {NAB_LONG_RUN_AVERAGE}."
            " (Or the RBA has revised H3.)"
        )
    if len(checked) and not failed.any():
        print(f"NAB_LONG_RUN_AVERAGE {NAB_LONG_RUN_AVERAGE} matches NAB's headline in {len(checked)} months")
    added = headlines[~in_h3]
    if len(added):
        months = added.index
        if not months.equals(pd.period_range(nab.index[-1] + 1, periods=len(months), freq="M")):
            raise ValueError(f"NAB_HEADLINES months after H3 must follow H3's last month, {nab.index[-1]}")
        nab = pd.concat([nab, added])
        print(f"NAB readings from NAB_HEADLINES: {', '.join(str(month) for month in months)}")
    print(f"NAB business conditions, latest: {nab.index[-1]} {nab.iloc[-1]:+.1f}")

    data, meta = ra.read_abs_cat(LFS_CATALOGUE, single_excel_only=LFS_TABLE, verbose=False)
    levels = {}
    for key, (did, _label) in MEASURES.items():
        series = ra.select_one(data, meta, {LFS_TABLE: mc.table, did: mc.did, SA: mc.stype}).dropna()
        if series.empty:
            raise ValueError(f"{LFS_CATALOGUE}: no data for {did}")
        levels[key] = series
    return NabSignalData(
        nab=nab.rename("NAB business conditions"), manual=tuple(map(str, added.index)), levels=levels
    )


# --- helpers
def _years(index: pd.Index) -> np.ndarray:
    """Return the year of each period of a PeriodIndex."""
    if not isinstance(index, pd.PeriodIndex):
        raise TypeError(f"Expected a PeriodIndex, got {type(index).__name__}")
    return np.asarray(index.year)


def _averaged(monthly: pd.Series) -> pd.Series:
    """Return the rolling average of a monthly series over the last AVERAGE months."""
    if not isinstance(monthly.index, pd.PeriodIndex):
        raise TypeError(f"Expected a monthly PeriodIndex, got {type(monthly.index).__name__}")
    return monthly.rolling(AVERAGE).mean().dropna()


def _model_frame(level: pd.Series, nab: pd.Series, horizon: int) -> pd.DataFrame:
    """Return the change over the next `horizon` months ("y"), over the last AVERAGE months ("lag"), and NAB.

    All three are on rolling averages. A row is dropped when any month it uses, from the
    start of the lag's earlier average to the end of the target, falls in the COVID years.
    """
    frame = pd.DataFrame(
        {"y": level.shift(-horizon) - level, "lag": level - level.shift(AVERAGE), "nab": nab}
    ).dropna()
    index = frame.index
    if not isinstance(index, pd.PeriodIndex):
        raise TypeError(f"Expected a PeriodIndex, got {type(index).__name__}")
    first_year, last_year = COVID_YEARS
    first_used = _years(index - (2 * AVERAGE - 1))
    last_used = _years(index + horizon)
    return frame[~((first_used <= last_year) & (last_used >= first_year))]


def _fit(frame: pd.DataFrame, columns: list[str], horizon: int) -> RegressionResults:
    """Fit y on a constant and `columns`, with standard errors robust to overlapping, averaged changes."""
    exog = add_constant(frame[columns], has_constant="add")
    return OLS(frame["y"], exog).fit(cov_type="HAC", cov_kwds={"maxlags": horizon + AVERAGE - 1})


def _forecast_model(data: NabSignalData, horizon: int) -> RegressionResults:
    """Fit the forecasting model (own last change and NAB, from MODEL_FROM) for the forecast measure."""
    frame = _model_frame(_averaged(data.levels[FORECAST_MEASURE]), _averaged(data.nab), horizon)
    return _fit(frame[_years(frame.index) >= MODEL_FROM], ["lag", "nab"], horizon)


def _manual_note(data: NabSignalData) -> str:
    """Return the lfooter note naming manual NAB readings, or nothing."""
    return f"{', '.join(data.manual)} from NAB. " if data.manual else ""


def _report(frame: pd.DataFrame, label: str, horizon: int) -> None:
    """Print the in-sample fit by period and the out-of-sample comparison against the benchmark."""
    print(f"\n{label}: change over the next {horizon} months, {frame.index[0]} to {frame.index[-1]}")
    years = _years(frame.index)
    for era, (first, last, _color) in {**ERAS, "All (ex COVID)": (0, 9999, "")}.items():
        sub = frame[(years >= first) & (years <= last)]
        bench, both = _fit(sub, ["lag"], horizon), _fit(sub, ["lag", "nab"], horizon)
        print(
            f"  {era:15s} n={len(sub):3d}  R2 benchmark {bench.rsquared:.2f}, with NAB {both.rsquared:.2f};"
            f"  NAB coef {both.params['nab']:+.4f} (t {both.tvalues['nab']:+.1f})"
        )
    errors: dict[str, list[float]] = {"benchmark": [], "with NAB": []}
    for i in range(OOS_FIRST_FIT, len(frame)):
        train = frame[frame.index <= frame.index[i] - horizon]  # targets known at the forecast date
        test = add_constant(frame.iloc[[i]], has_constant="add")
        for name, columns in (("benchmark", ["lag"]), ("with NAB", ["lag", "nab"])):
            model = _fit(train, columns, horizon)
            errors[name].append(float(frame["y"].iloc[i] - model.predict(test[["const", *columns]]).iloc[0]))
    rmse = {name: float(np.sqrt(np.mean(np.square(e)))) for name, e in errors.items()}
    print(
        f"  Out of sample ({len(errors['benchmark'])} forecasts): RMSE benchmark {rmse['benchmark']:.3f},"
        f" with NAB {rmse['with NAB']:.3f}, ratio {rmse['with NAB'] / rmse['benchmark']:.2f}"
    )


# --- charts
def nab_conditions(data: NabSignalData) -> None:
    """Chart monthly NAB business conditions."""
    line_plot_finalise(
        data.nab,
        title="NAB Business Conditions",
        ylabel="Net balance",
        annotate=True,
        rounding=0,
        y0=True,
        lfooter=f"Australia. Seas adj. {NAB_NOTE}{_manual_note(data)}{data_to(data.nab)}",
        rfooter=f"RBA: {RBA_TABLE}",
    )


def nab_scatter(data: NabSignalData) -> None:
    """Chart NAB business conditions against the next six months' change in each labour measure, by period."""
    nab = _averaged(data.nab)
    for key, (_did, label) in MEASURES.items():
        level = _averaged(data.levels[key])
        for horizon in HORIZONS:
            _report(_model_frame(level, nab, horizon), label, horizon)
        frame = _model_frame(level, nab, CHART_HORIZON)
        years = _years(frame.index)
        ax: Axes | None = None
        for era, (first, last, color) in ERAS.items():
            sub = frame[(years >= first) & (years <= last)]
            slope, intercept = np.polyfit(sub["nab"], sub["y"], 1)
            ax = scatter_plot(
                sub[["nab", "y"]],
                ax=ax,
                color=color,
                fit=True,
                label=f"{era}: steady at NAB {-intercept / slope:+.1f}",
            )
        if not isinstance(ax, Axes):
            raise TypeError("No periods plotted: expected matplotlib Axes")
        finalise_plot(
            ax,
            title=f"NAB Business Conditions and the Next Six\nMonths' Change in the {label}",
            xlabel="NAB business conditions, three-month average (net balance)",
            ylabel="Change in three-month average\nover next six months (ppt)",
            axvline={
                "x": float(nab.iloc[-1]),
                "color": "darkred",
                "linestyle": "--",
                "linewidth": RULE_WIDTH,
                "label": f"Three months to {nab.index[-1]}: NAB {nab.iloc[-1]:+.1f}",
            },
            y0=True,
            legend=LEGEND,
            lfooter=(
                f"Australia. Seas adj. {NAB_NOTE}Monthly, overlapping. COVID excluded."
                f" {_manual_note(data)}{data_to(frame)}"
            ),
            rfooter=SOURCE,
        )


def nab_forecast(data: NabSignalData) -> None:
    """Chart the employment-to-population ratio (three-month average) with its forecast from NAB."""
    level = _averaged(data.levels[FORECAST_MEASURE])
    nab = _averaged(data.nab)
    origin = level.index[-1]  # NAB, usually out first, may run a month past this
    exog = pd.DataFrame(
        {"const": [1.0], "lag": [float(level[origin] - level[origin - AVERAGE])], "nab": [float(nab.iloc[-1])]}
    )
    start = float(level[origin])
    path = {origin: (start, start, start)}
    for horizon in HORIZONS:
        model = _forecast_model(data, horizon)
        forecast = model.get_prediction(exog).summary_frame(alpha=1 - INTERVAL).iloc[0]
        path[origin + horizon] = (
            start + float(forecast["mean"]),
            start + float(forecast["obs_ci_lower"]),
            start + float(forecast["obs_ci_upper"]),
        )
        print(
            f"Forecast {origin} to {origin + horizon}: {forecast['mean']:+.2f} ppt"
            f" ({INTERVAL:.0%} interval {forecast['obs_ci_lower']:+.2f} to {forecast['obs_ci_upper']:+.2f})"
        )
    ahead = pd.period_range(origin, origin + max(HORIZONS), freq="M")
    projected = pd.DataFrame(path, index=["Forecast", "lower", "upper"]).T.reindex(ahead).interpolate()
    months = pd.period_range(origin - FORECAST_HISTORY, ahead[-1], freq="M")
    projected = projected.reindex(months)
    label = MEASURES[FORECAST_MEASURE][1]
    ax = fill_between_plot(
        projected[["lower", "upper"]], color="steelblue", alpha=0.2, label=f"{INTERVAL:.0%} prediction interval"
    )
    line_plot(
        pd.DataFrame({f"{label} (three-month average)": level.reindex(months), "Forecast": projected["Forecast"]}),
        ax=ax,
        style=["-", "--"],
        annotate=True,
        rounding=2,
    )
    finalise_plot(
        ax,
        title=f"{label}: Forecast From NAB Business Conditions",
        ylabel="Per cent",
        legend=LEGEND,
        lfooter=f"Australia. Seas adj. {NAB_NOTE}LFS to {origin}, NAB to {nab.index[-1]}. {_manual_note(data)}",
        rheader=f"Model: own last three-month change and NAB, fitted {MODEL_FROM}+ ex COVID",
        rfooter=SOURCE,
    )


def nab_steady_level(data: NabSignalData) -> None:
    """Chart NAB business conditions against the level (of its three-month average) that holds E/P steady."""
    model = _forecast_model(data, CHART_HORIZON)
    steady = float(-model.params["const"] / model.params["nab"])  # no change predicted, none over the last three
    line_plot_finalise(
        pd.DataFrame({"Monthly": data.nab, "Three-month average": _averaged(data.nab)}),
        title="NAB Business Conditions and the Level That\nHolds the Employment to Population Ratio Steady",
        ylabel="Net balance",
        annotate=[False, True],
        rounding=1,
        axhline={
            "y": steady,
            "color": "darkred",
            "linestyle": "--",
            "linewidth": RULE_WIDTH,
            "label": f"Holds employment to population steady: {steady:+.1f}",
        },
        y0=True,
        legend=LEGEND,
        lfooter=(
            f"Australia. Seas adj. {NAB_NOTE}Steady level from the {MODEL_FROM}+ fit, ex COVID."
            f" {_manual_note(data)}{data_to(data.nab)}"
        ),
        rfooter=SOURCE,
    )


# --- table of contents, in run order
CHARTS = (
    (nab_conditions, ()),
    (nab_scatter, ()),
    (nab_forecast, ()),
    (nab_steady_level, ()),
)
