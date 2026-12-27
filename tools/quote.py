"""Chart a listed security's recent prices from Yahoo Finance as candles, and print the chart's path.

Each bar is a red or green candle (open, high, low, close); closed hours, weekends and holidays
take no space, and a light grey line marks each session boundary. Dates and times
are the exchange's local ones, named in the footer. A daily chart of a thinly traded continuous
future (SI=F) is a line of the closes, as its opens, highs and lows rest on a few deals.

Usage: uv run tools/quote.py [ticker] [market] [period] [interval] [--raw] [--ma[=N,N...]] [--macd]
  ticker    Yahoo symbol, default NVDA; one already carrying a suffix (BHP.AX, AUDUSD=X), or an
            index (^AXJO), is used as is
  market    US, ASX, LSE, TSX, HK or TYO, default US; sets the exchange suffix
  period    a number and a unit (d, w, mo, y), default 2y; or the first day, e.g. 2026-01-01
  interval  Yahoo bar size (1m, 2m, 5m, 15m, 30m, 1h, 1d, 1wk), default 1d; Yahoo keeps 1m for
            about 8 days, 2m to 30m for 60 days and 1h for 730 days
  --raw     prices not adjusted for dividends (still adjusted for splits and capital changes
            such as demergers, which Yahoo scales into earlier prices); by default past
            prices are scaled down by later dividends, so changes approximate total returns
  --ma      moving averages of the closes over the chart: 50 and 200 days for daily bars, 10
            and 40 weeks for weekly, 20 bars intraday; --ma=20,50 sets the windows (in bars)
  --macd    a 12/26/9 MACD panel under the candles: MACD and signal lines, and the histogram;
            in percent of price (the gap between the averages over the 26-bar average), so
            readings compare across securities and over time
            Both are calculated from history before the chart starts, so they are settled at
            its first bar (where Yahoo keeps that history; otherwise they start part-way in).

The chart is saved to CHARTS/quote/.
"""

import re
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import mgplot as mg
import pandas as pd
import readabs as ra
from periods import chart_start

from au_econ.sources import yahoo

DEFAULTS = ("NVDA", "US", "2y", "1d")
RAW_OPTION, MA_OPTION, MACD_OPTION = "--raw", "--ma", "--macd"
MA_DEFAULTS = {"1d": (50, 200), "1wk": (10, 40)}  # by interval; intraday charts get INTRADAY_MA
INTRADAY_MA = (20,)
MA_UNIT = {"1d": "day", "1wk": "week"}  # MA legend words; intraday windows are in bars
MACD_FAST, MACD_SLOW, MACD_SIGNAL = 12, 26, 9
MACD_WARMUP = 100  # bars before the chart, so the MACD's exponential averages have settled
BAR_MINUTES = {"1m": 1, "2m": 2, "5m": 5, "15m": 15, "30m": 30, "1h": 60}
SESSION_MINUTES = 360  # a short trading day (ASX), so the warm-up covers enough sessions
CALENDAR_PER_TRADING_DAY = 7 / 5 * 1.1  # weekends, and a margin for holidays
WARMUP_SPARE_DAYS = 7
PANEL_HEIGHTS = [3, 1]  # candles over the MACD panel
PANEL_MIN_TICKS = 3  # y-labels on the MACD panel, so short that matplotlib would often give it two
LINE_WIDTH = 1.0  # points: indicator lines kept thin over the candles (rather than mgplot's 2.0 on short charts)
UP_COLOR, DOWN_COLOR = "#2ca02c", "#d62728"  # the candles' green and red, for the MACD histogram
BASIS = {True: "Adjusted for dividends.", False: "Not adjusted for dividends."}  # by adjusted
INDEX_TYPE, INDEX_UNIT = "INDEX", "Index points"  # Yahoo quoteType of an index, and its y-axis unit
EQUITY_TYPE = "EQUITY"  # Yahoo quoteType of a company's shares
# a continuous futures series (GC=F) runs through successive front-month contracts, but Yahoo names
# it for the current one: "Gold Feb 27", or cut short, "Chicago SRW Wheat Futures,Mar-2"
CONTINUOUS_FUTURE_SUFFIX = "=F"
CONTRACT_MONTH = re.compile(r"( Futures)?[ ,](Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[ -]\d{1,2}$")
FRONT_MONTH = " futures: front month"  # replaces the contract month in the title
UNNAMED_FUTURES = {  # continuous futures Yahoo gives no name or currency for: (name, currency)
    "SGB=F": ("Singapore gasoil", "USD"),  # per barrel
    "N1B=F": ("Singapore mogas", "USD"),  # per barrel
}
# some continuous series (silver, copper) sit on contracts that hardly trade, so a day's open, high
# and low rest on a few deals: where more than THIN_SHARE of the charted days are under THIN_VOLUME
# contracts, the daily chart is a line of the closes
THIN_VOLUME = 1000
THIN_SHARE = 0.25
THIN_NOTE = " Thinly traded: closes only."
# some indexes (the ASX's and the FTSE 100, not the US ones) have their first value each day struck
# before their stocks trade, so Yahoo's daily (and so weekly) open is usually the prior close, and
# the high/low reach to it; intraday bars start later. The charted bars show which: the note is
# given when the median gap from the prior close to the open is under SAME_PRICE
INDEX_OPEN_NOTE = " Index open is usually prior close."
SAME_PRICE = 0.0001  # a share of the price: 0.01%
MARKET_SUFFIX = {"US": "", "ASX": ".AX", "LSE": ".L", "TSX": ".TO", "HK": ".HK", "TYO": ".T"}
PERIOD_FREQ = {  # Yahoo bar size: PeriodIndex frequency
    "1m": "min",
    "2m": "2min",
    "5m": "5min",
    "15m": "15min",
    "30m": "30min",
    "1h": "h",
    "1d": "D",
    "1wk": "W",  # Yahoo stamps each calendar week (Monday to Sunday) with its Monday
}
INTRADAY = ("1m", "2m", "5m", "15m", "30m", "1h")
INTERVAL_WORDS = {"1d": "Daily bars", "1wk": "Weekly bars"}
OHLC = ["Open", "High", "Low", "Close"]
# share of the y-range left above and below where the limits are set here: for an offer-price line,
# and on the MACD panel, so short that the axes frame covers mgplot's 2% margin
YLIM_MARGIN = 0.05
REFERENCE_LINE_WIDTH = 0.75  # points: offer-price and split lines
CHART_DIR = Path(__file__).resolve().parent.parent / "CHARTS" / "quote"


def padded_limits(low: float, high: float) -> tuple[float, float]:
    """Return y-limits a margin beyond low and high."""
    margin = YLIM_MARGIN * (high - low)
    return low - margin, high + margin


def leading_placeholders(history: pd.DataFrame) -> pd.Series:
    """Mark the run of bars with no volume and no price movement at the start of the data.

    They are placeholders, such as the offer price before a listing's first trade, not market prices.
    """
    open_, high, low, close = (history[column] for column in OHLC)
    flat = (open_ == high) & (high == low) & (low == close)
    return (flat & (history["Volume"] == 0)).cummin()


def offer_price(history: pd.DataFrame) -> float | None:
    """Return a new listing's offer price, from the placeholder that opens its bars; None without one."""
    return float(history["Close"].iloc[0]) if leading_placeholders(history).iloc[0] else None


options = [arg for arg in sys.argv[1:] if arg.startswith("--")]
if any(option.split("=")[0] not in (RAW_OPTION, MA_OPTION, MACD_OPTION) for option in options):
    sys.exit(f"Unknown option in {' '.join(options)}; the options are {RAW_OPTION}, {MA_OPTION}, {MACD_OPTION}")
adjusted = RAW_OPTION not in options
macd_wanted = MACD_OPTION in options
ma_option = next((option for option in options if option.split("=")[0] == MA_OPTION), None)
positional = [arg for arg in sys.argv[1:] if not arg.startswith("--")]
args = positional + list(DEFAULTS[len(positional) :])
ticker, market, period, interval = args[0].upper(), args[1].upper(), args[2].lower(), args[3].lower()
if market not in MARKET_SUFFIX:
    sys.exit(f"Unknown market {market}; use one of {', '.join(MARKET_SUFFIX)}")
if interval not in PERIOD_FREQ:
    sys.exit(f"Unknown interval {interval}; use one of {', '.join(PERIOD_FREQ)}")
start, since = chart_start(period)
symbol = ticker if "." in ticker or "=" in ticker or ticker.startswith("^") else ticker + MARKET_SUFFIX[market]
if ma_option is None:
    windows: tuple[int, ...] = ()
elif "=" in ma_option:
    values = ma_option.split("=", 1)[1].split(",")
    if not all(value.isdigit() and int(value) > 1 for value in values):
        sys.exit(f"{ma_option}: the windows are whole numbers of bars above 1, e.g. {MA_OPTION}=20,50")
    windows = tuple(int(value) for value in values)
else:
    windows = MA_DEFAULTS.get(interval, INTRADAY_MA)

# --- fetch from early enough that the moving averages and MACD are settled at the chart's start
warmup_bars = max([*windows, *([MACD_WARMUP] if macd_wanted else []), 0])
if interval == "1wk":
    warmup_days = 7 * warmup_bars + WARMUP_SPARE_DAYS
else:
    sessions = warmup_bars * BAR_MINUTES[interval] / SESSION_MINUTES if interval in INTRADAY else warmup_bars
    warmup_days = int(sessions * CALENDAR_PER_TRADING_DAY) + WARMUP_SPARE_DAYS
fetch_from = start - pd.Timedelta(days=warmup_days if warmup_bars else 0)
try:
    bars = yahoo.get_history(symbol, fetch_from.strftime("%Y-%m-%d"), interval, adjusted=adjusted)
except ValueError:
    if fetch_from == start:
        sys.exit(f"Yahoo Finance has no {interval} prices for {symbol} over {period}")
    print(f"Yahoo Finance keeps no {interval} history before the chart: the indicators start part-way in")
    try:
        bars = yahoo.get_history(symbol, start.strftime("%Y-%m-%d"), interval, adjusted=adjusted)
    except ValueError:
        sys.exit(f"Yahoo Finance has no {interval} prices for {symbol} over {period}")
# leading placeholder bars are left out of the chart; later flat zero-volume bars are real and
# kept (an index unchanged for a bar, the ASX pre-close from 16:02 to 16:08 before the 16:10
# closing auction), as are bars that move
# Known issue (Nov 2026): Yahoo reports zero volume on every intraday bar of an index (^AXJO),
# so when an index's first bar is unchanged it is taken for a placeholder and drawn as an
# "Offer price" line. Separately, Yahoo
# sometimes omits bars altogether (no ASX bars 10:57-11:13 on 23 Nov 2026, every ticker, no
# reported outage); a session-boundary line marks each such gap.
# A continuous future has no offer price: its flat zero-volume bars are closes on days without trades
continuous_future = symbol.endswith(CONTINUOUS_FUTURE_SUFFIX)
traded = bars if continuous_future else bars[~leading_placeholders(bars)]
ohlc = traded[OHLC]  # with the warm-up history, for the indicators
offer = None if continuous_future else offer_price(bars)

info = yahoo.get_info(symbol)
long_name, short_name = info.get("longName"), info.get("shortName")
name = long_name if isinstance(long_name, str) else short_name if isinstance(short_name, str) else symbol
if continuous_future:
    name = CONTRACT_MONTH.sub(FRONT_MONTH, name)
currency = info.get("currency")
if symbol in UNNAMED_FUTURES:
    future, currency = UNNAMED_FUTURES[symbol]
    name = future + FRONT_MONTH
unit = INDEX_UNIT if info.get("quoteType") == INDEX_TYPE else currency  # an index is in points, not money
level = "index" if info.get("quoteType") == INDEX_TYPE else "price"  # what the MACD is a percentage of
times = ohlc.index
if not isinstance(times, pd.DatetimeIndex):
    sys.exit(f"Yahoo Finance {symbol}: expected dated closes")
exchange_zone = info.get("exchangeTimezoneName")  # e.g. America/New_York, Australia/Sydney
if not isinstance(exchange_zone, str):
    sys.exit(f"Yahoo Finance {symbol}: no exchange time zone")
city = exchange_zone.split("/")[-1].replace("_", " ")
if interval in INTRADAY:  # intraday bars are UTC times; daily and weekly bars are naive trading dates
    if times.tz is None:
        sys.exit(f"Yahoo Finance {symbol}: expected timezone-aware intraday closes")
    times = times.tz_convert(exchange_zone)
    zone = f"{city} time ({times[-1].tzname()})"  # e.g. EST or EDT, as at the last bar
    local_all = times.tz_localize(None)  # exchange time
else:
    zone = f"{city} trading dates"
    local_all = times
in_chart = local_all >= start.normalize()  # the warm-up history is not charted
local = local_all[in_chart]
close = ohlc["Close"][in_chart]
if close.empty:
    sys.exit(f"Yahoo Finance has no traded {interval} prices for {symbol} over {period}")
thin = traded["Volume"][in_chart] < THIN_VOLUME
closes_only = continuous_future and interval == "1d" and float(thin.mean()) > THIN_SHARE
if closes_only:
    print(f"{symbol}: {thin.sum()} of {len(thin)} days under {THIN_VOLUME:,} contracts, so closes only")
splits = yahoo.get_splits(symbol)
splits = splits[(splits.index > local[0]) & (splits.index <= local[-1])]  # splits inside the chart
split_line = {"color": "grey", "linestyle": ":", "linewidth": REFERENCE_LINE_WIDTH}
split_labels = [  # ratio as new:old shares, or 1:n for a consolidation
    f"Split {f'{ratio:g}:1' if ratio >= 1 else f'1:{1 / ratio:g}'} ({date:%b %Y})"
    for date, ratio in splits.items()
]
dividends = yahoo.get_dividends(symbol)
paid = bool(((dividends.index > local[0]) & (dividends.index <= local[-1])).any())  # inside the chart
basis = f"{BASIS[adjusted]} " if paid else ""  # without a dividend, adjusted and raw are the same
first, last = float(close.iloc[0]), float(close.iloc[-1])
first_trade = info.get("firstTradeDateMilliseconds")  # Unix ms; absent for some indices and FX pairs
listed_in_chart = isinstance(first_trade, int) and pd.Timestamp(first_trade, unit="ms") > start
# a daily or weekly bar starts at the first real trade, so the offer price of a share listed
# inside the chart is read from its first hourly bars, where Yahoo still keeps them
if offer is None and listed_in_chart and interval not in INTRADAY and info.get("quoteType") == EQUITY_TYPE:
    try:
        offer = offer_price(yahoo.get_history(symbol, f"{local[0]:%Y-%m-%d}", "1h", adjusted=adjusted))
    except ValueError:
        print(f"Yahoo Finance keeps no hourly bars from {symbol}'s listing: no offer price")
# intraday, the change runs from the first bar's close, named by that bar (an intraday period
# reaches back past its own length, e.g. 1d to midnight yesterday); otherwise a listing inside
# the chart, or a start date, is named by its first day
if interval in INTRADAY:
    span = f"from {local[0]:%d %b %H:%M} bar close"
elif listed_in_chart or since:
    span = f"since {local[0]:%d %b %Y}"
else:
    span = f"over {period}"
change = f"Change {span}: {last / first - 1:+.1%}."
clock = f"{zone}. "
open_gap = float((ohlc["Open"][in_chart] / close.shift() - 1).abs().median())  # NaN, so no note, with one bar
opens_at_close = info.get("quoteType") == INDEX_TYPE and interval not in INTRADAY and open_gap < SAME_PRICE
index_open = INDEX_OPEN_NOTE if opens_at_close else ""
thin_note = THIN_NOTE if closes_only else ""
bar_words = "Daily" if closes_only else INTERVAL_WORDS.get(interval, interval + " bars")
lfooter = f"{bar_words}. {clock}{basis}{change}{index_open}{thin_note}"
# --- indicators from the full history, then the charted rows; the moving averages are
# recalibrated with the prices they overlay, the MACD (already a percentage) is not
indicators = pd.DataFrame(index=ohlc.index)
for window in windows:
    indicators[f"{window}-{MA_UNIT.get(interval, 'bar')} MA"] = ohlc["Close"].rolling(window).mean()
if macd_wanted:
    fast = ohlc["Close"].ewm(span=MACD_FAST, adjust=False).mean()
    slow = ohlc["Close"].ewm(span=MACD_SLOW, adjust=False).mean()
    indicators["MACD"] = (fast - slow) / slow * 100  # % of price, comparable across securities and time
    indicators["Signal"] = indicators["MACD"].ewm(span=MACD_SIGNAL, adjust=False).mean()
    indicators["Histogram"] = indicators["MACD"] - indicators["Signal"]
ma_columns = [column for column in indicators if isinstance(column, str) and column.endswith(" MA")]
charted, scale = ra.recalibrate(pd.concat([ohlc, indicators[ma_columns]], axis=1)[in_chart], "Number")
ohlc = charted[OHLC]
indicators = pd.concat([charted[ma_columns], indicators.drop(columns=ma_columns)[in_chart]], axis=1)
finalise: mg.FinaliseKwargs = {
    "title": f"{name} ({symbol})",
    "ylabel": " ".join(part for part in (unit, scale) if isinstance(part, str) and part != "Number"),
    "lfooter": lfooter,
    "rfooter": "Yahoo Finance",
    "legend": bool(windows),
    # other periods, intraday, weekly, raw and indicator charts save beside the default chart, not over it
    "tag": "-".join(
        [
            *([period] if period != DEFAULTS[2] else []),
            *([interval] if interval != "1d" else []),
            *([] if adjusted else ["raw"]),
            *(["ma"] if windows else []),
            *(["macd"] if macd_wanted else []),
        ],
    ),
}
if offer is not None:  # the offer price as a reference line, on the recalibrated scale
    finalise["lfooter"] = f"{lfooter} On offer price: {last / offer - 1:+.1%}."
    offer_y = offer * float(ohlc["Close"].iloc[-1]) / last
    low, high = min(float(ohlc["Low"].min()), offer_y), max(float(ohlc["High"].max()), offer_y)
    finalise["ylim"] = padded_limits(low, high)
    finalise["axhline"] = {
        "y": offer_y,
        "color": "grey",
        "linestyle": "--",
        "linewidth": REFERENCE_LINE_WIDTH,
        "label": f"Offer price: {currency} {offer:.2f}",
    }
    finalise["legend"] = True
if split_labels:
    finalise["legend"] = True

freq = PERIOD_FREQ[interval]
ohlc.index = local.to_period(freq)
indicators.index = ohlc.index
last_period = ohlc.index[-1]
if not isinstance(last_period, pd.Period):
    sys.exit(f"Yahoo Finance {symbol}: expected a dated last bar")
if interval == "1wk":  # ISO week-year from the week's Monday; ISO weeks also run Monday to Sunday
    iso = last_period.start_time.isocalendar()
    when = f"{iso.week:02d}-{iso.year}"
else:
    when = last_period.strftime("%d %b %Y" + (" %H:%M" if interval in INTRADAY else ""))
finalise["rheader"] = f"Last: {last:,.2f} ({when})"
finalise["axvline"] = [
    # on the first bar on or after the split: a candle chart's x-positions are its bars
    {"x": ohlc.index[ohlc.index.start_time.searchsorted(date)], "label": label, **split_line}
    for date, label in zip(splits.index, split_labels, strict=True)
]
mg.set_chart_dir(str(CHART_DIR))
axes = None
if macd_wanted:  # prices over a MACD panel on the same dates
    _fig, (axes, panel) = plt.subplots(2, 1, sharex=True, gridspec_kw={"height_ratios": PANEL_HEIGHTS})
if closes_only:  # with any moving averages in the same call, so that each line gets its own colour
    axes = mg.line_plot(pd.concat([ohlc["Close"], indicators[ma_columns]], axis=1), ax=axes, annotate=False)
else:
    axes = mg.ohlc_plot(ohlc, ax=axes)
if windows and not closes_only:
    mg.line_plot(
        indicators[ma_columns],
        ax=axes,
        annotate=False,
        width=LINE_WIDTH,
    )
if not macd_wanted:
    mg.finalise_plot(axes, **finalise)
else:
    # the figure-level footers, header and file name go to the bottom panel, which saves the figure
    panel_values = indicators[["MACD", "Signal", "Histogram"]]
    panel_finalise: mg.FinaliseKwargs = {
        "ylabel": "MACD %",
        "ylim": padded_limits(float(panel_values.min().min()), float(panel_values.max().max())),
        "legend": {"loc": "best", "fontsize": "x-small", "ncol": 2},  # one row: the panel is short
        "filename": f"{name} ({symbol})",
        "lfooter": f"{finalise.pop('lfooter', '')} MACD 12/26/9, in % of {level}.",
        "rfooter": finalise.pop("rfooter", ""),
        "rheader": finalise.pop("rheader", ""),
        "tag": finalise.pop("tag", ""),
    }
    finalise["axes_only"] = True  # the candle panel: no figure-level work, no saving
    mg.finalise_plot(axes, **finalise)
    if not closes_only:  # a line chart is on calendar dates, which the panel's plots use by default
        mg.share_bars(panel, axes)
    histogram = indicators["Histogram"]
    mg.bar_plot(histogram, ax=panel, color=[UP_COLOR if v >= 0 else DOWN_COLOR for v in histogram], annotate=False)
    mg.line_plot(indicators[["MACD", "Signal"]], ax=panel, annotate=False, width=LINE_WIDTH)
    panel.locator_params(axis="y", min_n_ticks=PANEL_MIN_TICKS)
    mg.finalise_plot(panel, **panel_finalise)
print(max(CHART_DIR.glob("*.png"), key=lambda p: p.stat().st_mtime))
