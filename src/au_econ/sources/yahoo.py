"""Yahoo Finance: closing values (prices, yields, index levels), through yfinance.

Daily closes, closes at any Yahoo bar size, a ticker's description and sector, and forward curves:
the latest close of each dated NYMEX contract for a futures root.
"""

import json
import logging

import pandas as pd
import yfinance as yf

from au_econ import paths

MONTH_CODES = "FGHJKMNQUVXZ"  # CME contract-month codes, January to December
CURVE_PROBE_SLACK = 6  # extra months probed, to cover expired fronts
RECENT_HISTORY = "5d"  # enough history to find a contract's latest close
EARLIEST_START = "1970-01-02"  # before any Yahoo daily history; yfinance's default with no start is one month
SCREEN_LIMIT = 250  # the most rows Yahoo's screener returns in one request
SCREEN_FIELDS = {  # column: Yahoo screener field
    "name": "shortName",
    "long_name": "longName",
    "cap": "marketCap",
    "previous": "regularMarketPreviousClose",
    "close": "regularMarketPrice",
    "time": "regularMarketTime",
}
SECTOR_CACHE = paths.CACHE_DIR / "yahoo-sectors.json"  # {symbol: Yahoo sector}
NO_SECTOR = "Other"  # for a ticker Yahoo gives no sector


def get_history(ticker: str, start: str | None, interval: str = "1d", *, adjusted: bool = True) -> pd.DataFrame:
    """Return a ticker's bars (Open, High, Low, Close, Volume) at a Yahoo bar size (1m, 5m, 1h, 1d, 1wk ...).

    From start (YYYY-MM-DD), or all of the history if start is None; bars without a close
    are dropped. Prices are always adjusted for splits and capital changes such as
    demergers (Yahoo scales earlier prices, recording no split), and also for dividends
    unless adjusted is False. The index is Yahoo's DatetimeIndex: time-zone
    aware (UTC) for intraday bars, naive dates for daily and longer bars.
    """
    raw = yf.download(
        ticker, start=start or EARLIEST_START, interval=interval, auto_adjust=adjusted, progress=False
    )
    if raw is None or len(raw) == 0:
        raise ValueError(f"Yahoo Finance returned no data for {ticker}")
    if raw.columns.nlevels > 1:  # one ticker: drop the ticker level under each field name
        raw.columns = raw.columns.get_level_values(0)
    if "Close" not in raw.columns or not isinstance(raw.index, pd.DatetimeIndex):
        raise TypeError(f"Yahoo Finance {ticker}: expected dated bars with a Close column")
    return raw.dropna(subset=["Close"])


def get_close(ticker: str, start: str | None) -> pd.Series:
    """Return a ticker's daily close from start (YYYY-MM-DD), or all of it if None, with a daily PeriodIndex."""
    close = get_history(ticker, start)["Close"]
    if not isinstance(close, pd.Series):
        raise TypeError(f"Yahoo Finance {ticker}: expected one column of closes")
    close.index = pd.DatetimeIndex(close.index).to_period("D")
    return close.rename(ticker)


def get_closes(tickers: list[str], start: str) -> pd.DataFrame:
    """Return many tickers' daily closes from start (YYYY-MM-DD), one column each, in one download.

    The closes are not adjusted for dividends (a stock's price falls on its ex-date), only for
    splits. The index is the trading date; a ticker with no close on a date has NaN there.
    """
    raw = yf.download(tickers, start=start, interval="1d", auto_adjust=False, progress=False)
    if raw is None or len(raw) == 0 or "Close" not in raw.columns.get_level_values(0):
        raise ValueError(f"Yahoo Finance returned no closes for {len(tickers)} tickers from {start}")
    closes = raw["Close"]
    if not isinstance(closes, pd.DataFrame) or not isinstance(closes.index, pd.DatetimeIndex):
        raise TypeError("Yahoo Finance: expected dated closes, one column per ticker")
    missing = sorted(set(tickers) - set(closes.dropna(axis=1, how="all").columns))
    if missing:
        raise ValueError(f"Yahoo Finance: no closes for {', '.join(missing)} from {start}")
    return closes[tickers]


def _actions(ticker: str, kind: str) -> pd.Series:
    """Return one of a ticker's dated corporate-action series ("splits" or "dividends")."""
    actions = getattr(yf.Ticker(ticker), kind)
    if not isinstance(actions, pd.Series) or not isinstance(actions.index, pd.DatetimeIndex):
        raise TypeError(f"Yahoo Finance {ticker}: expected dated {kind}")
    actions = actions.copy()
    index = actions.index
    if not isinstance(index, pd.DatetimeIndex):  # narrows the copy's index for the type checker
        raise TypeError(f"Yahoo Finance {ticker}: expected dated {kind}")
    actions.index = (index.tz_localize(None) if index.tz is not None else index).normalize()
    return actions


def get_splits(ticker: str) -> pd.Series:
    """Return a ticker's recorded splits: new shares per old share (below 1, a consolidation), by date.

    Dates are the exchange's local dates, without a time zone. Yahoo records splits and some
    capital returns with consolidations, but not demergers.
    """
    return _actions(ticker, "splits")


def get_dividends(ticker: str) -> pd.Series:
    """Return a ticker's dividends per share by ex-date (exchange local dates, no time zone)."""
    return _actions(ticker, "dividends")


def get_info(ticker: str) -> dict[str, object]:
    """Return Yahoo's description of a ticker: name, currency, exchange time zone and more."""
    return dict(yf.Ticker(ticker).info)


def get_sectors(tickers: list[str]) -> pd.Series:
    """Return each ticker's Yahoo sector (e.g. "Basic Materials"), indexed by ticker.

    Sectors are kept in CACHE/yahoo-sectors.json, so only tickers not seen before are looked
    up, one request each. A ticker Yahoo gives no sector is "Other", named in a print, and
    not kept, so it is looked up again next time.
    """
    cached = json.loads(SECTOR_CACHE.read_text()) if SECTOR_CACHE.exists() else {}
    known = cached if isinstance(cached, dict) else {}
    new = [ticker for ticker in tickers if ticker not in known]
    for ticker in new:
        sector = get_info(ticker).get("sector")
        if isinstance(sector, str) and sector:
            known[ticker] = sector
    if new:
        SECTOR_CACHE.parent.mkdir(parents=True, exist_ok=True)
        SECTOR_CACHE.write_text(json.dumps(known, indent=1, sort_keys=True))
    unknown = [ticker for ticker in tickers if ticker not in known]
    if unknown:
        print(f"Yahoo: no sector, shown {NO_SECTOR}: {', '.join(unknown)}")
    return pd.Series({ticker: known.get(ticker, NO_SECTOR) for ticker in tickers}, name="sector")


def get_largest(exchange: str, count: int) -> pd.DataFrame:
    """Return up to count of an exchange's largest equities by market cap, largest first, indexed by Yahoo symbol.

    exchange is Yahoo's exchange code (e.g. "ASX"). Columns: name, Yahoo's short name for the
    security (e.g. "NEWMONT CDI 1:1 [NEM]"); long_name, the company's name (e.g. "BHP Group
    Limited"), None for a few; cap, the market cap at the latest price, in the
    listing currency; previous and close, the close before the latest session and the latest price; time, of
    the latest price (UTC). Yahoo's screener ranks some listings with no market cap of their
    own (hybrid notes, CDIs over a foreign fund) among the largest; they are dropped and named.
    """
    if not 0 < count <= SCREEN_LIMIT:
        raise ValueError(f"Yahoo screener: count must be 1 to {SCREEN_LIMIT}, not {count}")
    result = yf.screen(
        yf.EquityQuery("eq", ["exchange", exchange]), sortField="intradaymarketcap", sortAsc=False, size=count
    )
    returned = result.get("quotes")
    quotes = [quote for quote in returned if isinstance(quote, dict)] if isinstance(returned, list) else []
    if not quotes:
        raise ValueError(f"Yahoo screener: no {exchange} equities returned")
    frame = pd.DataFrame(
        [{column: quote.get(field) for column, field in SCREEN_FIELDS.items()} for quote in quotes],
        index=pd.Index([quote.get("symbol") for quote in quotes], name="symbol"),
    )
    uncapped = frame.index[frame["cap"].isna()]
    if len(uncapped):
        print(f"Yahoo screener: no market cap, dropped: {', '.join(map(str, uncapped))}")
        frame = frame.drop(uncapped)
    gaps = frame.index[frame[["previous", "close", "time"]].isna().any(axis=1)]
    if len(gaps):
        raise ValueError(f"Yahoo screener: missing prices for {', '.join(map(str, gaps))}")
    frame["time"] = pd.to_datetime(frame["time"], unit="s", utc=True)
    return frame


def get_forward_curve(root: str, n_months: int) -> pd.DataFrame:
    """Return the latest close ("price") and trade date ("date") of up to n_months consecutive live contracts.

    Unlisted months before the first live contract are expired fronts and are skipped;
    the first unlisted month after it ends the curve, so a sparse tail is never joined
    across a gap. yfinance logs every unlisted probe as an error; those are expected, so
    its logger is quietened while probing.
    """
    records: dict[pd.Period, dict[str, float | pd.Timestamp]] = {}
    yf_logger = logging.getLogger("yfinance")
    level = yf_logger.level
    yf_logger.setLevel(logging.CRITICAL)
    # candidate contract months, from the current month forward. Not every candidate is listed:
    # a root's front contract expires before its delivery month (Brent settles about two months
    # ahead of it), and Yahoo's monthly strip ends early for some roots (Brent: about 16 months,
    # then only June and December); probing from the current month with slack skips expired fronts
    this_month = pd.Period(pd.Timestamp.today(), freq="M")
    try:
        for month in (this_month + i for i in range(n_months + CURVE_PROBE_SLACK)):
            if len(records) >= n_months:
                break
            symbol = f"{root}{MONTH_CODES[month.month - 1]}{month.year % 100:02d}.NYM"  # e.g. CLX26.NYM
            try:
                history: pd.DataFrame | None = yf.Ticker(symbol).history(period=RECENT_HISTORY)
            except KeyError, ValueError, OSError:
                history = None
            if history is None or len(history) == 0:
                if records:
                    break
                continue
            last = history.index[-1]
            if not isinstance(last, pd.Timestamp):
                raise TypeError(f"Yahoo {root}: expected a dated history")
            records[month] = {
                "price": float(history["Close"].iloc[-1]),
                "date": last.tz_localize(None).normalize(),
            }
    finally:
        yf_logger.setLevel(level)
    return pd.DataFrame.from_dict(records, orient="index").sort_index()
