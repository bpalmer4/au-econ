"""Commodity futures and indices: front-month prices for metals, grains and softs, and broad commodity indices.

Futures prices are Yahoo Finance front-month closes. Yahoo no longer carries the Bloomberg
Commodity Index (^BCOM), so the broad index charts use two stand-ins: the iPath Bloomberg
Commodity Index Total Return ETN (DJP), a traded note tracking the index, for the recent
daily chart; and the IMF's monthly all-commodities price index, through FRED, for the
long history and the comparison with Australian inflation. The CRB index (from 1994) and the
S&P GSCI (from 1984) are Yahoo daily closes.
"""

# --- dependencies
from dataclasses import dataclass

import mgplot as mg
import numpy as np
import pandas as pd
import readabs as ra
from mgplot.utilities import get_color_list

from au_econ.charting.daily_prices import (
    LEGEND,
    SOURCE_YAHOO,
    fetch_closes,
    frame_chart,
    last_day,
    recent_starts,
    single_charts,
    summarise,
)
from au_econ.charting.distributions import monthly_change_histogram
from au_econ.charting.targets import ANNUAL_CPI_TARGET_RANGE
from au_econ.charting.turning_points import turning_points_plot
from au_econ.series.prices import get_cpi, get_monthly_cpi
from au_econ.series.rates import get_aud_usd_monthly_average
from au_econ.sources import fred

# --- module contract
RELEASE = ("yahoo",)
TOPICS = ("commodities",)
TITLE = "Commodity Futures"

# --- constants
RECENT_YEARS = 2  # each Yahoo chart is drawn for its full history, then this many years
METALS = [
    ("GC=F", "Gold", "USD per troy ounce"),
    ("SI=F", "Silver", "USD per troy ounce"),
    ("PL=F", "Platinum", "USD per troy ounce"),
    ("PA=F", "Palladium", "USD per troy ounce"),
    ("HG=F", "Copper", "USD per pound"),
    ("TIO=F", "Iron Ore", "USD per tonne"),
]
HISTOGRAM_TICKERS = ("HG=F", "GC=F", "TIO=F")  # copper, gold, iron ore: histograms of their monthly changes
GRAINS = {"ZW=F": "Wheat", "ZC=F": "Corn"}
SOFTS = [
    ("ZS=F", "Soybeans", "USD cents per bushel"),
    ("KC=F", "Coffee", "USD cents per pound"),
    ("SB=F", "Sugar", "USD cents per pound"),
    ("CC=F", "Cocoa", "USD per tonne"),
    ("CT=F", "Cotton", "USD cents per pound"),
    ("ZR=F", "Rice", "USD per hundredweight"),
    ("UFV=F", "Urea", "USD per tonne"),
]

# broad commodity indices
BROAD_INDICES = [
    ("^TRCCRB", "Refinitiv/CoreCommodity Commodity Research Bureau (CRB) Index", "Index points"),
    ("^SPGSCI", "S&P Goldman Sachs Commodity Index (GSCI)", "Index points"),
]
BCOM_ETN = "DJP"  # iPath Bloomberg Commodity Index Total Return ETN
COMPARED = {  # ticker: (legend label, full name)
    "^TRCCRB": ("CRB", "CRB: Refinitiv/CoreCommodity CRB Index"),
    "^SPGSCI": ("S&P GSCI", "S&P GSCI: S&P Goldman Sachs Commodity Index"),
    BCOM_ETN: ("BCOM (DJP ETN)", "BCOM: Bloomberg Commodity Index, via the iPath ETN (DJP)"),
}
LONG_RUN = ("^TRCCRB", "^SPGSCI")  # price indices only: DJP's collateral interest and fees compound over decades
DJP_NOTE = "DJP is total return: adds collateral interest, less fees. "
REBASE = 100
REBASE_LINE = {"y": REBASE, "color": "#555555", "linestyle": "--", "linewidth": 0.75}
IMF_ALL_COMMODITIES = "PALLFNFINDEXM"  # FRED: IMF global price index of all commodities, monthly, 2016 = 100
IMF_START = "1992-01-01"
SOURCE_IMF = "IMF: PCPS (via FRED)"  # IMF Primary Commodity Prices
SOURCE_RBA_FX = "RBA: F11.1"  # AUD/USD, which converts the commodity ETN to Australian dollars
BCOM_AUD = "AUD BCOM"  # the commodity ETN priced in Australian dollars; no "$", which matplotlib reads as maths
LAG_INDICES = {  # ticker: (title subject, label of the index in Australian dollars), in run order
    BCOM_ETN: ("Bloomberg Commodities", BCOM_AUD),
    "^TRCCRB": ("Commodity Research Bureau Index", "AUD CRB"),
    "^SPGSCI": ("Goldman Sachs Commodities", "AUD GSCI"),
}
MONTHS_IN_YEAR, QUARTERS_IN_YEAR = 12, 4
PERCENT = 100
COMMODITY_SCALE = 10  # divides commodity price growth onto the CPI scale (it swings about 10-14 times as much)
CPI_SHADE_ABOVE = 3.0  # per cent: the top of the RBA's target band
CPI_SHADE = {"color": "goldenrod", "alpha": 0.18}
IMF_LABEL = "IMF all commodities"
CPI_WIDTH, COMMODITY_WIDTH = 2.0, 1.0  # CPI highlighted against the four commodity lines
CPI_LABEL = "AU CPI YoY (quarterly, SA)"
TRIMMED_LABEL = "AU trimmed mean CPI YoY (quarterly, SA)"
CPI_CHARTS = (  # (title subject, commodity lines, lfooter note, rfooter), one chart each
    (
        "Commodity Prices",
        (IMF_LABEL, *(label for label, _ in COMPARED.values())),
        "; DJP total return",
        f"ABS: 6401.0; {SOURCE_IMF}; {SOURCE_YAHOO}",
    ),
    ("Commodity Research Bureau Index", (COMPARED["^TRCCRB"][0],), "", f"ABS: 6401.0; {SOURCE_YAHOO}"),
)

# lagged correlation of commodity index growth with CPI growth
MAX_LEAD_MONTHS = 12
LAG_PERIODS = {  # line label: (first month, last month); None is open-ended
    "Full sample": (None, None),
    "To 2019": (None, "2019-12"),
    "2020 on": ("2020-01", None),
}
DIFFERENCED = r"$\Delta$"  # marks the monthly change in a YoY rate
LINE_STYLES = {False: "-", True: "--"}  # by differenced: YoY rates solid, their monthly changes dashed
CORRELATION_LIMITS = (-1.0, 1.0)  # the full range of a correlation; leaves the legend clear of the lines

# CPI scenario: commodity prices held at the latest close, through the same-month first-difference model
SCENARIO_END = "2027-12"
BACKTEST_FROM = "2013-01"  # five years of training data before the first backtest forecast
FORECAST_HISTORY_MONTHS = 36  # CPI history shown before the scenario
FORECAST_BANDS = {  # label: (lower, upper) quantiles of backtest errors, and the band's opacity
    "95% band": ((0.025, 0.975), 0.15),
    "80% band": ((0.10, 0.90), 0.3),
}
BREAKDOWN_LINE = {  # marks the first month the model's backtest error is no smaller than no-change's
    "linestyle": "--",
    "linewidth": 0.75,
    "color": "#555555",
    "text": "No better than no-change from here",
}


@dataclass(frozen=True)
class FuturesData:
    """Daily closes by Yahoo ticker, the monthly IMF commodity index, CPI and AUD/USD.

    CPI is the quarterly and monthly SA indexes, and the quarterly trimmed mean; AUD/USD is US dollars
    per Australian dollar, monthly average.
    """

    closes: dict[str, pd.Series]
    imf_index: pd.Series
    cpi: pd.Series
    trimmed_cpi: pd.Series
    monthly_cpi: pd.Series
    aud_usd: pd.Series


# --- data
def fetch() -> FuturesData:
    """Fetch every futures close and the commodity ETN (their full histories), the IMF index, CPI and AUD/USD."""
    tickers = [ticker for ticker, _, _ in METALS] + list(GRAINS) + [ticker for ticker, _, _ in SOFTS] + [BCOM_ETN]
    tickers += [ticker for ticker, _, _ in BROAD_INDICES]
    imf = fred.get_series(IMF_ALL_COMMODITIES, IMF_START)
    imf.index = pd.PeriodIndex(imf.index, freq="M")
    cpi, _, _ = get_cpi("headline_sa")
    trimmed_cpi, _, _ = get_cpi("trimmed")
    monthly_cpi, _, _ = get_monthly_cpi()
    aud_usd, _ = get_aud_usd_monthly_average()
    if aud_usd.empty:
        raise ValueError("no AUD/USD monthly averages")
    return FuturesData(
        closes=fetch_closes(tickers, None),
        imf_index=imf.dropna(),
        cpi=cpi,
        trimmed_cpi=trimmed_cpi,
        monthly_cpi=monthly_cpi,
        aud_usd=aud_usd,
    )


# --- helpers
def _monthly_closes(closes: pd.Series) -> pd.Series:
    """Monthly average of a commodity index's daily closes."""
    closes_index = closes.index
    if not isinstance(closes_index, pd.PeriodIndex):
        raise TypeError("expected a daily PeriodIndex of closes")
    return closes.groupby(closes_index.asfreq("M")).mean()


def _in_aud(usd_prices: pd.Series, aud_usd: pd.Series) -> pd.Series:
    """Monthly US dollar prices in Australian dollars; AUD/USD is held at its last month beyond its data."""
    if not isinstance(usd_prices.index, pd.PeriodIndex) or not isinstance(aud_usd.index, pd.PeriodIndex):
        raise TypeError("expected monthly PeriodIndexes for the prices and AUD/USD")
    rate = aud_usd.reindex(aud_usd.index.union(usd_prices.index)).ffill().reindex(usd_prices.index)
    if rate.isna().any():
        raise ValueError(f"no AUD/USD rate for {usd_prices.index[rate.isna()][0]}")
    return usd_prices / rate


def _yoy_pair(closes: pd.Series, monthly_cpi: pd.Series, aud_usd: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Year-on-year growth of a commodity index in Australian dollars (monthly average) and of monthly CPI."""
    commodity_yoy = ra.percent_change(_in_aud(_monthly_closes(closes), aud_usd), MONTHS_IN_YEAR).dropna()
    cpi_yoy = ra.percent_change(monthly_cpi, MONTHS_IN_YEAR).dropna()
    return commodity_yoy, cpi_yoy


def _difference_fit(commodity_change: pd.Series, cpi_change: pd.Series, through: pd.Period) -> tuple[float, float]:
    """Fit monthly change in CPI growth = a + b * same-month change in commodity growth, up to through."""
    pair = pd.concat([commodity_change, cpi_change], axis=1).dropna().loc[:through]
    slope, intercept = np.polyfit(pair.iloc[:, 0], pair.iloc[:, 1], 1)
    return float(intercept), float(slope)


def _difference_path(fit: tuple[float, float], start: float, commodity_change: pd.Series) -> pd.Series:
    """CPI growth from start, adding the fitted change for each month of commodity_change in turn."""
    intercept, slope = fit
    return start + (intercept + slope * commodity_change).cumsum()


def _scenario_backtest(
    commodity_change: pd.Series, cpi_change: pd.Series, cpi_yoy: pd.Series, horizons: int
) -> tuple[dict[int, list[float]], dict[int, list[float]]]:
    """Backtest errors by horizon (1 to horizons) of the first-difference model, and of no-change.

    From each origin month from BACKTEST_FROM, the model is fitted on data to that month and run
    forward on the commodity changes that happened.
    """
    errors: dict[int, list[float]] = {horizon: [] for horizon in range(1, horizons + 1)}
    no_change: dict[int, list[float]] = {horizon: [] for horizon in errors}
    last = cpi_yoy.index[-1]
    if not isinstance(last, pd.Period):
        raise TypeError("Expected a monthly PeriodIndex")
    origins = cpi_yoy.loc[pd.Period(BACKTEST_FROM, freq="M") : last - 1]
    for origin, start in origins.items():
        if not isinstance(origin, pd.Period):
            raise TypeError("Expected a monthly PeriodIndex")
        run = _difference_path(
            _difference_fit(commodity_change, cpi_change, origin), start, commodity_change.loc[origin + 1 : last]
        )
        outcomes = cpi_yoy.reindex(run.index)
        for horizon, (error, still) in enumerate(zip(outcomes - run, outcomes - start, strict=True), start=1):
            if horizon in errors:
                errors[horizon].append(error)
                no_change[horizon].append(still)
    return errors, no_change


def _cpi_shade_spans(cpi_yoy: pd.Series) -> list[dict[str, object]]:
    """Return axvspan dicts covering each unbroken run of quarters with CPI growth above CPI_SHADE_ABOVE."""
    # the (first, last) quarters of each unbroken run with CPI growth above the threshold
    runs: list[tuple[pd.Period, pd.Period]] = []
    run_start: pd.Period | None = None
    previous: pd.Period | None = None
    for quarter, value in cpi_yoy.items():
        if not isinstance(quarter, pd.Period):
            raise TypeError("Expected a PeriodIndex")
        if value > CPI_SHADE_ABOVE and run_start is None:
            run_start = quarter
        elif value <= CPI_SHADE_ABOVE and run_start is not None and previous is not None:
            runs.append((run_start, previous))
            run_start = None
        previous = quarter
    if run_start is not None and previous is not None:
        runs.append((run_start, previous))
    return [
        {"xmin": first.asfreq("M", how="start"), "xmax": last.asfreq("M", how="end"), **CPI_SHADE}
        for first, last in runs
    ]


def _aligned(
    commodity_yoy: pd.Series, cpi_yoy: pd.Series, lead: int, first: str | None, last: str | None
) -> pd.DataFrame:
    """Commodity growth led by lead months (first column) beside CPI growth, from first to last month."""
    return pd.concat([commodity_yoy.shift(lead), cpi_yoy], axis=1).dropna().loc[first:last]


# --- charts
def metals(data: FuturesData) -> None:
    """Precious and base metals, and iron ore: one chart each."""
    single_charts(data.closes, METALS, recent_years=RECENT_YEARS, turning_points=True)


def metal_histograms(data: FuturesData) -> None:
    """Histograms of the monthly changes in each HISTOGRAM_TICKERS futures price, marking the latest month."""
    names = {ticker: name for ticker, name, _ in METALS}
    for ticker in HISTOGRAM_TICKERS:
        monthly_change_histogram(
            data.closes[ticker],
            title=f"{names[ticker]} Futures Price",
            lfooter_lead="Front-month futures. ",
            rfooter=SOURCE_YAHOO,
        )


def grains(data: FuturesData) -> None:
    """Wheat and corn on one chart."""
    frame = pd.DataFrame({label: data.closes[ticker] for ticker, label in GRAINS.items()}).dropna()
    summarise(frame, "Grains")
    frame_chart(
        frame,
        title="Grain Futures: Wheat and Corn",
        ylabel="USD cents per bushel",
        lfooter=f"CBOT front-month futures. Data to {last_day(frame)}.",
        recent_years=RECENT_YEARS,
    )


def softs(data: FuturesData) -> None:
    """Soybeans, softs, rice and urea: one chart each."""
    single_charts(data.closes, SOFTS, recent_years=RECENT_YEARS, turning_points=True)


def commodity_index(data: FuturesData) -> None:
    """Chart the Bloomberg Commodity Index, through the traded note that tracks it (DJP)."""
    if BCOM_ETN not in data.closes:
        print(f"{BCOM_ETN}: no data, skipping")
        return
    etn = data.closes[BCOM_ETN]
    mg.multi_start(
        etn,
        function=turning_points_plot,
        starts=recent_starts(etn, RECENT_YEARS),
        title="Bloomberg Commodity Index ETN (DJP)",
        ylabel="USD per note",
        xlabel=None,
        lfooter=(
            "Daily close of the iPath BCOM Total Return ETN: the index plus collateral interest, "
            f"less fees. Data to {last_day(etn)}."
        ),
        rfooter=SOURCE_YAHOO,
    )


def broad_indices(data: FuturesData) -> None:
    """Chart the CRB index and the S&P GSCI, one chart each."""
    single_charts(data.closes, BROAD_INDICES, is_futures=False, recent_years=RECENT_YEARS, turning_points=True)


def broad_indices_compared(data: FuturesData) -> None:
    """Chart the broad indices rebased to 100 at each window's start, on the days all its series traded.

    The long run is the LONG_RUN price indices over their common history; the last RECENT_YEARS
    adds the BCOM ETN. Each chart's header gives its series' full names.
    """
    missing = [ticker for ticker in COMPARED if ticker not in data.closes]
    if missing:
        print(f"{', '.join(missing)}: no data, skipping the index comparison")
        return
    long_run = pd.DataFrame({ticker: data.closes[ticker] for ticker in LONG_RUN}).dropna()
    everything = pd.DataFrame({ticker: data.closes[ticker] for ticker in COMPARED}).dropna()
    _, recent_start = recent_starts(everything, RECENT_YEARS)
    for number, (window, note) in enumerate(((long_run, ""), (everything.loc[recent_start:], DJP_NOTE))):
        first = window.index[0]
        if not isinstance(first, pd.Period):
            raise TypeError("Expected a daily PeriodIndex")
        mg.line_plot_finalise(
            (window / window.iloc[0] * REBASE).rename(columns={t: COMPARED[t][0] for t in window.columns}),
            title="Commodity Indexes: Rebased",
            tag=str(number),
            ylabel=f"Index ({first.strftime('%d-%b-%Y')} = {REBASE})",
            xlabel=None,
            legend=LEGEND,
            annotate=True,
            axhline=REBASE_LINE,
            lheader="; ".join(COMPARED[ticker][1] for ticker in window.columns),
            lfooter=f"Daily close. {note}Data to {last_day(window)}.",
            rfooter=SOURCE_YAHOO,
        )


def commodity_index_history(data: FuturesData) -> None:
    """Chart the IMF all-commodities price index since 1992."""
    last = data.imf_index.dropna().index[-1]
    if not isinstance(last, pd.Period):
        raise TypeError("Expected a PeriodIndex")
    mg.line_plot_finalise(
        data.imf_index.rename("IMF all commodities"),
        title="Global Commodity Prices: Since 1992",
        ylabel="Index (2016 = 100)",
        xlabel=None,
        annotate=True,
        lfooter=f"IMF global price index of all commodities, monthly average. Data to {last.strftime('%b %Y')}.",
        rfooter=SOURCE_IMF,
    )


def commodities_vs_cpi(data: FuturesData) -> None:
    """Commodity price growth (scaled) against headline and trimmed mean CPI growth, shading headline above 3%.

    One chart for each CPI_CHARTS entry, with its commodity lines: US dollar monthly averages.
    The trimmed mean shares the headline colour, dashed.
    """
    monthly = {IMF_LABEL: data.imf_index}
    for ticker, (label, _) in COMPARED.items():
        if ticker not in data.closes:
            print(f"{ticker}: no data, left out of the CPI comparison")
            continue
        monthly[label] = _monthly_closes(data.closes[ticker])
    commodity_yoy = (
        pd.DataFrame({name: ra.percent_change(prices, MONTHS_IN_YEAR) for name, prices in monthly.items()})
        / COMMODITY_SCALE
    )
    # each CPI measure's YoY growth, quarterly, and plotted at quarter-end months
    quarterly: dict[str, pd.Series] = {}
    at_quarter_end: dict[str, pd.Series] = {}
    for label, index in ((CPI_LABEL, data.cpi), (TRIMMED_LABEL, data.trimmed_cpi)):
        yoy = ra.percent_change(index, QUARTERS_IN_YEAR).dropna()
        quarters = pd.PeriodIndex(yoy.index, freq="Q")
        yoy.index = quarters
        quarterly[label] = yoy
        at_quarter_end[label] = pd.Series(yoy.to_numpy(), index=quarters.asfreq("M", how="E"))
    cpi_yoy = quarterly[CPI_LABEL]
    cpi_quarters = cpi_yoy.index
    if not isinstance(cpi_quarters, pd.PeriodIndex):
        raise TypeError("Expected a quarterly PeriodIndex")
    cpi_monthly = pd.DataFrame(at_quarter_end)
    for subject, lines, note, sources in CPI_CHARTS:
        present = [line for line in lines if line in commodity_yoy.columns]
        if not present:
            print(f"{subject}: no commodity data, skipping the CPI comparison")
            continue
        first_line, *rest = present
        start = commodity_yoy[first_line].dropna().index[0]
        # the first commodity line and CPI first, keeping their colours from the chart's IMF-only form;
        # the trimmed mean last
        frame = pd.concat(
            [
                commodity_yoy[[first_line]],
                cpi_monthly[[CPI_LABEL]],
                commodity_yoy[rest],
                cpi_monthly[[TRIMMED_LABEL]],
            ],
            axis=1,
        )
        frame = frame[frame.index >= start].dropna(how="all")
        palette = get_color_list(len(frame.columns) - 1)
        colors = [*palette, palette[1]]  # the trimmed mean in the headline colour
        spans = _cpi_shade_spans(cpi_yoy[cpi_quarters.asfreq("M", how="E") >= start])
        mg.line_plot_finalise(
            frame,
            title=f"{subject} vs Australian CPI: Year-on-Year",
            ylabel=f"Percent growth (Commodities \N{DIVISION SIGN} {COMMODITY_SCALE})",
            xlabel=None,
            width=[CPI_WIDTH if column in quarterly else COMMODITY_WIDTH for column in frame.columns],
            color=colors,
            style=["--" if column == TRIMMED_LABEL else "-" for column in frame.columns],
            legend={"loc": "upper left", "fontsize": "x-small", "ncol": 2},
            annotate=True,
            rounding=1,
            dropna=True,
            y0=True,
            axvspan=spans,
            lfooter=(
                f"Australia. Seas adj. CPI at qtr-end. Commodities USD, monthly avg{note}. "
                f"Shaded: CPI above {CPI_SHADE_ABOVE:.0f}%."
            ),
            rfooter=sources,
        )


def commodity_cpi_lags(data: FuturesData) -> None:
    """Chart, for each LAG_INDICES index, the correlation of its A$ growth, led 0 to 12 months, with CPI growth."""
    for ticker, (subject, aud_label) in LAG_INDICES.items():
        if ticker not in data.closes:
            print(f"{ticker}: no data, skipping")
            continue
        commodity_yoy, cpi_yoy = _yoy_pair(data.closes[ticker], data.monthly_cpi, data.aud_usd)
        overlap = pd.concat([commodity_yoy, cpi_yoy], axis=1).dropna().index
        print(f"{ticker} vs CPI lagged correlations, {overlap[0]} to {overlap[-1]}:")
        # one line per period, for the YoY rates and for their monthly changes; each legend label is
        # the least-squares fit of CPI on commodities at that line's peak lead
        columns: dict[str, pd.Series] = {}
        colors: list[str] = []
        styles: list[str] = []
        for differenced in (False, True):
            mark = DIFFERENCED if differenced else ""
            commodity = commodity_yoy.diff().dropna() if differenced else commodity_yoy
            cpi = cpi_yoy.diff().dropna() if differenced else cpi_yoy
            period_colors = get_color_list(len(LAG_PERIODS))
            for (label, (first, last)), color in zip(LAG_PERIODS.items(), period_colors, strict=True):
                correlation = pd.Series(
                    [
                        _aligned(commodity, cpi, lead, first, last).corr().iloc[0, 1]
                        for lead in range(MAX_LEAD_MONTHS + 1)
                    ]
                )
                peak = correlation.idxmax()
                if not isinstance(peak, (int, np.integer)):
                    raise TypeError(f"{label}: expected an integer lead, got {peak!r}")
                lead = int(peak)
                pair = _aligned(commodity, cpi, lead, first, last)
                slope, intercept = np.polyfit(pair.iloc[:, 0], pair.iloc[:, 1], 1)
                name = (
                    f"{label}: {mark}CPI = {intercept:.2f} + {slope:.3f} {mark}{aud_label}(t-{lead}), "
                    f"$R^2$ {correlation.max() ** 2:.2f}, n={len(pair)}"
                )
                print(name, correlation.round(2).tolist())
                columns[name] = correlation
                colors.append(color)
                styles.append(LINE_STYLES[differenced])
        correlations = pd.DataFrame(columns)
        mg.line_plot_finalise(
            correlations,
            title=f"{subject} Leading Australian CPI",
            ylabel="Correlation",
            xlabel="Months by which commodity growth leads CPI",
            color=colors,
            style=styles,
            legend={"loc": "lower left", "fontsize": "x-small"},
            ylim=CORRELATION_LIMITS,
            annotate=True,
            rounding=2,
            y0=True,
            lfooter=(
                f"Australia. Seas adj. YoY growth. {DIFFERENCED}: monthly change. "
                f"{aud_label} ({ticker}); CPI interp. pre-2017. "
                f"{overlap[0].year} to {overlap[-1].year}."
            ),
            rfooter=f"ABS: 6401.0, 6484.0; {SOURCE_RBA_FX}; {SOURCE_YAHOO}",
        )


def cpi_scenario(data: FuturesData) -> None:
    """Chart CPI growth to SCENARIO_END if commodity prices hold at the latest close, AUD/USD at its latest month.

    The path adds up the same-month first-difference model: the monthly change in CPI growth
    on the monthly change in commodity growth, commodities priced in Australian dollars. Its
    bands are quantiles of backtest errors from
    refitting at every month from BACKTEST_FROM and running forward on the commodity changes
    that happened: the model's error given the commodity path, not uncertainty about the path.
    """
    if BCOM_ETN not in data.closes:
        print(f"{BCOM_ETN}: no data, skipping")
        return
    etn = data.closes[BCOM_ETN]
    monthly = _monthly_closes(etn)
    end = pd.Period(SCENARIO_END, freq="M")
    latest_close = float(etn.iloc[-1])
    held = pd.Series(latest_close, index=pd.period_range(monthly.index[-1], end, freq="M"))
    in_aud = _in_aud(pd.concat([monthly.iloc[:-1], held]), data.aud_usd)
    commodity_yoy = ra.percent_change(in_aud, MONTHS_IN_YEAR).dropna()
    rate_month = data.aud_usd.index[-1]
    commodity_change = commodity_yoy.diff().dropna()
    cpi_yoy = ra.percent_change(data.monthly_cpi, MONTHS_IN_YEAR).dropna()
    cpi_change = cpi_yoy.diff().dropna()
    last = cpi_yoy.index[-1]
    if not isinstance(last, pd.Period):
        raise TypeError("Expected a monthly PeriodIndex")
    actual = float(cpi_yoy.iloc[-1])
    fit = _difference_fit(commodity_change, cpi_change, last)
    path = _difference_path(fit, actual, commodity_change.loc[last + 1 : end])

    errors, no_change = _scenario_backtest(commodity_change, cpi_change, cpi_yoy, len(path))

    print(f"CPI scenario: {BCOM_ETN} held at {latest_close:.2f} (close of {etn.index[-1]}) from {held.index[0]}")
    print(f"  AUD/USD held at {data.aud_usd.iloc[-1]:.4f} (average of {rate_month}) beyond {rate_month}")
    print(f"  fit: change in CPI YoY = {fit[0]:.3f} + {fit[1]:.3f} x change in {BCOM_AUD} YoY")
    bands: dict[str, pd.DataFrame] = {}
    for label, ((lower, upper), _) in FORECAST_BANDS.items():
        offsets = pd.DataFrame(
            {
                "lower": [float(pd.Series(errors[h]).quantile(lower)) for h in errors],
                "upper": [float(pd.Series(errors[h]).quantile(upper)) for h in errors],
            },
            index=path.index,
        )
        start_row = pd.DataFrame({"lower": [actual], "upper": [actual]}, index=pd.PeriodIndex([last], freq="M"))
        bands[label] = pd.concat([start_row, offsets.add(path, axis=0)])
    breakdown: pd.Period | None = None
    for horizon, (month, value) in enumerate(path.items(), start=1):
        model_rmse = np.sqrt(np.mean(np.square(errors[horizon])))
        still_rmse = np.sqrt(np.mean(np.square(no_change[horizon])))
        if breakdown is None and model_rmse >= still_rmse and isinstance(month, pd.Period):
            breakdown = month
        band = bands["80% band"].iloc[horizon]
        print(
            f"  {month}: {BCOM_AUD} YoY {commodity_yoy.loc[month:month].iloc[0]:6.1f}  CPI {value:.2f}"
            f"  80% {band['lower']:.2f} to {band['upper']:.2f}"
            f"  RMSE {model_rmse:.2f} vs no-change {still_rmse:.2f}, n={len(errors[horizon])}"
        )

    # the summed monthly changes reduce to: CPI now + drift per month + slope x (BCOM growth - BCOM growth now)
    times = "\N{MULTIPLICATION SIGN}"
    fitted_from = pd.concat([commodity_change, cpi_change], axis=1).dropna().index[0]
    scenario_label = (
        f"Scenario: CPI = {actual:.2f} + {fit[0]:.3f} {times} months ahead + {fit[1]:.3f} {times} "
        f"({BCOM_AUD} \N{MINUS SIGN} {commodity_yoy.loc[last:last].iloc[0]:.1f})\n"
        f"CPI and {BCOM_AUD} as YoY %; fitted on monthly changes since {fitted_from.year}"
    )
    actual_color, scenario_color = get_color_list(2)
    ax = None
    for label, (_, alpha) in FORECAST_BANDS.items():
        ax = mg.fill_between_plot(bands[label], ax=ax, color=scenario_color, alpha=alpha, label=label)
    lines = pd.DataFrame(
        {
            "CPI, annual growth": cpi_yoy.iloc[-FORECAST_HISTORY_MONTHS:],
            scenario_label: pd.concat([cpi_yoy.iloc[-1:], path]),
        }
    )
    ax = mg.line_plot(
        lines, ax=ax, color=[actual_color, scenario_color], style=["-", "--"], annotate=True, rounding=2
    )
    mg.finalise_plot(
        ax,
        title="Australian CPI: Scenario with Commodity Prices Held Flat",
        ylabel="Per cent, year on year",
        legend={"loc": "upper left", "fontsize": "x-small"},
        axhspan=ANNUAL_CPI_TARGET_RANGE,
        axvline=None if breakdown is None else {"x": breakdown, **BREAKDOWN_LINE},
        lfooter=(
            f"Australia. Seasonally adjusted. Bands: backtest errors given actual BCOM, from {BACKTEST_FROM[:4]}."
        ),
        lheader=f"Held flat: BCOM ({BCOM_ETN}) at {etn.index[-1]} close; AUD/USD at {rate_month} average",
        rfooter=f"ABS: 6401.0, 6484.0; {SOURCE_RBA_FX}; {SOURCE_YAHOO}",
    )


# --- table of contents, in run order
CHARTS = (
    (metals, ()),
    (metal_histograms, ()),
    (grains, ()),
    (softs, ()),
    (commodity_index, ()),
    (broad_indices, ()),
    (broad_indices_compared, ()),
    (commodity_index_history, ()),
    (commodities_vs_cpi, ()),
    (commodity_cpi_lags, ()),
    (cpi_scenario, ()),
)
