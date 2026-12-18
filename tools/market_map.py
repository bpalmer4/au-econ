"""Map the ASX's largest companies as tiles: area by market cap, colour by the move.

Each tile is one company, its area proportional to its market capitalisation at the latest
price, and together the tiles fill the chart (a squarified treemap, so tiles stay close to
square). Colour shows the move, from red (the colour cap or more down) through light grey
(unchanged) to green (the cap or more up): over the latest session, from the previous close
to the latest price, so the overnight move counts; or, given a period, from the last close
before the period starts to the latest close (prices not adjusted for dividends). The cap
is fixed for the horizon, so a shade means the same move on every map: CAPS holds, for each
horizon in trading sessions, the move that nine in ten of the top 200's moves stayed within
over 2016-2026; a period takes the horizon nearest its session count on a log scale. CDIs of
overseas-listed companies are left out: Yahoo gives them their whole global market cap, not
the part traded on the ASX. CDIs listed only on the ASX (ASX_ONLY_CDIS) stay in, as all of
their market cap trades there.

A second chart shows, as bars, each Yahoo sector's change in market cap over the same span:
the sector's latest market cap against its market cap at the base price, with each company's
shares held at their latest count, so the change is the sector's cap-weighted price move. A
company with no base price is left out; sectors with under MIN_SECTOR_COUNT companies are
pooled in Other, and a bar for all the companies sits among the sectors. A third chart shows
each sector's share of the companies' total market cap at the latest price (summing to 100%).
Then one chart a sector shows its companies' moves as bars, with the
sector's cap-weighted move among them.

Usage: uv run tools/market_map.py [count] [period [end]]
  count   how many companies, default 200
  period  a number and a unit (d, w, mo, y), e.g. 1w for the past week; or the first day,
          e.g. 2026-11-30. A company with no close before the period is grey, marked n/a.
  end     the last day, a date: the move runs to that day's close, not the latest price.
          One day is a period and an end on the same date, e.g. 2026-12-17 2026-12-17.
          The companies are today's largest, each one's market cap on the end day taken as
          today's scaled by its price (shares held at today's count).

The chart is saved to CHARTS/market_map/.
"""

import math
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import mgplot as mg
import pandas as pd
import squarify
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib.patches import Rectangle
from periods import chart_start, is_period

from au_econ.sources import yahoo

EXCHANGE = "ASX"
SUFFIX = ".AX"  # Yahoo's suffix on ASX symbols, dropped from the tile labels
TIME_ZONE = "Australia/Sydney"
DEFAULT_COUNT = 200
MAX_PERIODS = 2  # arguments: a period, and the day it ends
LOOKBACK_DAYS = 14  # closes fetched from this far before a period, to find the last close before it
CDI_MARK = "CDI"  # in Yahoo's short name of a CDI, e.g. "NEWMONT CDI 1:1 [NEM]"
ASX_ONLY_CDIS = ("GQG.AX",)  # CDIs with no other listing, kept: GQG Partners (a US company)
CAPS = ((1, 3.5), (5, 8.0), (21, 15.0), (63, 30.0), (126, 45.0), (252, 70.0))  # (sessions, colour cap %)
DOWN_COLOR, FLAT_COLOR, UP_COLOR = "#d62728", "#e0e0e0", "#2ca02c"  # the candle charts' red and green
DARK_TEXT_SHARE = 0.6  # a move under this share of the colour cap leaves a tile pale enough for dark text
FIGSIZE = (9.0, 9.0)  # inches: square on purpose, the standard chart's width with room for small tiles
EDGE_WIDTH = 0.5  # points: the white line between tiles
POINTS_PER_INCH = 72
CHAR_WIDTH = 0.65  # a label character's width, in ems
LINE_HEIGHT = 1.3  # a label line's height, in ems
MIN_LABEL_SIZE, MAX_LABEL_SIZE = 4.0, 16.0  # points: smaller tiles go unlabelled
MIN_SECTOR_COUNT = 5  # a sector with fewer companies is pooled in Other
SECTOR_OVERRIDES = {  # by hand, used only where Yahoo gives no sector
    "SGH.AX": "Industrials",  # SGH (formerly Seven Group Holdings): WesTrac, Coates, Boral
    "NWSLV.AX": "Communication Services",  # News Corp voting shares
}
LABEL_ROOM = 0.12  # share of the bars' range added at each end of the move axis, for the end labels
BAR_WIDTH_INCHES, BASE_HEIGHT, ROW_HEIGHT = 9.0, 1.6, 0.2  # inches: a sector chart grows taller with its bars
MIN_HEIGHT = 4.5  # inches: the standard chart's height
LEGAL_SUFFIX = r"\s+(limited|ltd\.?)$"  # dropped, in any case, from company names in the sector charts' labels
CHART_DIR = Path(__file__).resolve().parent.parent / "CHARTS" / "market_map"

args = sys.argv[1:]
counts = [arg for arg in args if arg.isdigit()]
periods = [arg for arg in args if is_period(arg)]
if len(counts) > 1 or len(periods) > MAX_PERIODS or len(counts) + len(periods) < len(args):
    sys.exit("Usage: uv run tools/market_map.py [count] [period [end]], e.g. 200 1w, or 2026-12-17 2026-12-17")
count = int(counts[0]) if counts else DEFAULT_COUNT
end_day = None
if len(periods) == MAX_PERIODS:
    end_day, end_is_date = chart_start(periods[1])
    if not end_is_date:
        sys.exit(f"The end {periods[1]} must be a date, e.g. 2026-12-17")
    if end_day < chart_start(periods[0])[0].normalize():
        sys.exit(f"The end {periods[1]} is before the period {periods[0]} starts")

# --- the largest companies, CDIs left out, and each one's move (per cent)
listed = yahoo.get_largest(EXCHANGE, yahoo.SCREEN_LIMIT)
cdi = listed["name"].str.contains(CDI_MARK, regex=False) & ~listed.index.isin(ASX_ONLY_CDIS)
print(f"CDIs left out: {', '.join(listed.index[cdi])}")
companies = listed[~cdi].head(count)
if len(companies) < count:
    sys.exit(f"Only {len(companies)} {EXCHANGE} companies with a market cap; {count} wanted")
latest = companies["time"].max().tz_convert(TIME_ZONE)
if periods:  # from the last close before the period starts to the latest close
    start, _ = chart_start(periods[0])
    fetch_from = (start - pd.Timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%d")
    closes = yahoo.get_closes(list(companies.index), fetch_from)
    before = closes[closes.index < start.normalize()]
    if before.empty:
        sys.exit(f"No closes before {start:%d %b %Y}")
    base = before.ffill().iloc[-1]
    base_date = before.index[-1]
    measure = "latest close"
    if end_day is not None:  # to the end day's close: caps scaled by price, shares at today's count
        closes = closes[closes.index <= end_day]
        if closes.index[-1] <= base_date:
            sys.exit(f"No session from {start:%d %b %Y} to {end_day:%d %b %Y}")
        end = closes.ffill().iloc[-1]
        unlisted = end.index[end.isna()]
        if len(unlisted):
            print(f"No close by {end_day:%d %b %Y}, left out: {', '.join(unlisted)}")
        companies = companies.assign(cap=companies["cap"] * end / companies["close"], close=end)
        companies = companies.drop(unlisted).sort_values("cap", ascending=False)
        latest = closes.index[-1]
        measure = f"close on {latest:%d %b %Y}"
    move = (companies["close"] / base.reindex(companies.index) - 1) * 100  # in the companies' order
    if move.isna().any():
        print(f"No close before {start:%d %b %Y}, shown n/a: {', '.join(move.index[move.isna()])}")
    sessions = max(1, int((closes.index > base_date).sum()))
    span = f"{latest:%d %b %Y}" if sessions == 1 else f"{base_date:%d %b %Y} to {latest:%d %b %Y}"
    measure = f"{measure} against the close on {base_date:%d %b %Y}"
    cap = min(CAPS, key=lambda row: abs(math.log(row[0] / sessions)))[1]
else:  # over the latest session
    move = (companies["close"] / companies["previous"] - 1) * 100
    span = f"{latest:%d %b %Y}"
    measure = "latest price against the previous close (overnight move included)"
    cap = CAPS[0][1]

# --- tiles laid out in inches, so that a square in the layout is square on the page
fig, ax = plt.subplots(figsize=FIGSIZE)
box = ax.get_position()  # the axes, in fractions of the figure
width, height = box.width * FIGSIZE[0], box.height * FIGSIZE[1]
tiles = squarify.squarify(squarify.normalize_sizes(companies["cap"].tolist(), width, height), 0, 0, width, height)
colours = LinearSegmentedColormap.from_list("move", [DOWN_COLOR, FLAT_COLOR, UP_COLOR])
colours.set_bad(FLAT_COLOR)  # no move: listed during the period
scale = Normalize(-cap, cap, clip=True)
for (symbol, change), tile in zip(move.items(), tiles, strict=True):
    x, y, dx, dy = tile["x"], tile["y"], tile["dx"], tile["dy"]
    ax.add_patch(
        Rectangle((x, y), dx, dy, facecolor=colours(scale(change)), edgecolor="white", linewidth=EDGE_WIDTH)
    )
    shown = round(change, 1) + 0.0  # + 0.0 turns a rounded -0.0 into 0.0, shown "+0.0%"
    lines = (str(symbol).removesuffix(SUFFIX), "n/a" if pd.isna(change) else f"{shown:+.1f}%")
    size = min(  # the largest type that fits the tile, across and down
        MAX_LABEL_SIZE,
        dx * POINTS_PER_INCH / (CHAR_WIDTH * max(len(line) for line in lines)),
        dy * POINTS_PER_INCH / (LINE_HEIGHT * len(lines)),
    )
    if size >= MIN_LABEL_SIZE:
        ax.text(
            x + dx / 2,
            y + dy / 2,
            "\n".join(lines),
            ha="center",
            va="center",
            fontsize=size,
            color="white" if abs(change) >= DARK_TEXT_SHARE * cap else "black",  # NaN: black
        )
ax.set_xlim(0, width)
ax.set_ylim(0, height)
ax.set_axis_off()

mg.set_chart_dir(str(CHART_DIR))
mg.finalise_plot(
    ax,
    title=f"Largest {count} {EXCHANGE} companies: {span}",
    lheader="Shading: full colour at the 90th percentile of 2016-26 moves over this horizon",
    rheader=f"{(move > 0).sum()} up, {(move < 0).sum()} down, {(move == 0).sum()} unchanged",
    lfooter=f"Tile area: market cap. Colour: {measure}, full at ±{cap:g}%. Overseas-listed CDIs left out.",
    rfooter="Yahoo Finance",
    figsize=FIGSIZE,
)
map_file = max(CHART_DIR.glob("*.png"), key=lambda p: p.stat().st_mtime)


def move_axis(values: pd.Series) -> tuple[float, float]:
    """Return x limits that hold the bars, zero and the labels beyond the bars' ends."""
    low, high = min(values.min(), 0.0), max(values.max(), 0.0)
    room = LABEL_ROOM * (high - low)
    return low - room, high + room


# --- each sector's change in market cap, shares held at their latest count
sectors = yahoo.get_sectors(list(companies.index))
by_hand = [symbol for symbol in sectors.index[sectors == yahoo.NO_SECTOR] if symbol in SECTOR_OVERRIDES]
if by_hand:
    sectors[by_hand] = [SECTOR_OVERRIDES[symbol] for symbol in by_hand]
    print(f"Sector by hand: {', '.join(f'{symbol} {SECTOR_OVERRIDES[symbol]}' for symbol in by_hand)}")
unsorted = list(sectors.index[sectors == yahoo.NO_SECTOR])
if unsorted:
    print(f"WARNING: no sector for {', '.join(unsorted)}: shown in {yahoo.NO_SECTOR}; add to SECTOR_OVERRIDES")
members = sectors.value_counts()
small = [sector for sector in members.index[members < MIN_SECTOR_COUNT] if sector != yahoo.NO_SECTOR]
for small_sector in small:
    in_sector = ", ".join(sectors.index[sectors == small_sector])
    print(
        f"WARNING: {small_sector} has under {MIN_SECTOR_COUNT} companies ({in_sector}): "
        f"pooled in {yahoo.NO_SECTOR}"
    )
sectors[sectors.isin(small)] = yahoo.NO_SECTOR
members = sectors.value_counts()
labels = sectors.map(lambda sector: f"{sector} ({members[sector]})")  # Yahoo sector (companies in it)
caps = pd.DataFrame({"sector": labels, "now": companies["cap"], "then": companies["cap"] / (1 + move / 100)})
caps = caps.dropna()  # no base price: listed during the period
groups = caps.groupby("sector")
ratio = groups["now"].sum() / groups["then"].sum()
ratio[f"All companies ({len(caps)})"] = caps["now"].sum() / caps["then"].sum()
growth = ((ratio - 1) * 100).sort_values()  # horizontal bars run bottom up: the largest gain on top

# --- each sector's companies, one chart a sector, with the sector's cap-weighted move among them
moves = pd.DataFrame({"sector": sectors, "move": move}).dropna()
names = companies["long_name"].fillna("").astype(str).str.replace(LEGAL_SUFFIX, "", case=False, regex=True)
tickers = companies.index.str.removesuffix(SUFFIX)
bar_labels = {  # "BHP Group (BHP)"; the ticker alone when Yahoo gives no name
    symbol: f"{name} ({ticker})" if name else ticker
    for symbol, name, ticker in zip(companies.index, names, tickers, strict=True)
}
for sector, group in moves.groupby("sector"):
    bars = group["move"].rename(index=bar_labels)
    bars["Whole sector"] = growth[f"{sector} ({members[sector]})"]
    bars = bars.sort_values()
    mg.bar_plot_finalise(
        bars,
        horizontal=True,
        xlim=move_axis(bars),
        annotate=True,
        max_annotations=len(bars),  # every bar labelled, past mgplot's default 30
        above=True,
        rounding=1,
        title=f"{sector}, top {count} {EXCHANGE}: {span}",
        xlabel="Price change (%)",
        lheader="Bars: each company's move; the whole sector weights them by market cap",
        lfooter=f"Price: {measure}. Yahoo sector. Overseas CDIs left out.",
        rfooter="Yahoo Finance",
        figsize=(BAR_WIDTH_INCHES, max(MIN_HEIGHT, BASE_HEIGHT + ROW_HEIGHT * len(bars))),
    )

mg.bar_plot_finalise(
    growth,
    horizontal=True,
    xlim=move_axis(growth),
    annotate=True,
    above=True,
    rounding=1,
    title=f"Sector moves, top {count} {EXCHANGE}: {span}",
    xlabel="Change in market cap (%)",
    lheader="Bars: Yahoo sectors (companies in each); shares held at their latest count",
    lfooter=f"Price: {measure}. Sectors under {MIN_SECTOR_COUNT} companies in Other. Overseas CDIs left out.",
    rfooter="Yahoo Finance",
)
print(max(CHART_DIR.glob("*.png"), key=lambda p: p.stat().st_mtime))

# --- each sector's share of the companies' total market cap at the latest price
shares = (companies["cap"].groupby(labels).sum() / companies["cap"].sum() * 100).sort_values()
mg.bar_plot_finalise(
    shares,
    horizontal=True,
    annotate=True,
    above=True,
    rounding=1,
    title=f"Sector shares, top {count} {EXCHANGE}: {latest:%d %b %Y}",
    xlabel="Share of total market cap (%)",
    lheader="Bars: Yahoo sectors (companies in each); the bars sum to 100%",
    lfooter=f"Market cap at the latest price. Sectors under {MIN_SECTOR_COUNT} companies in Other. "
    "Overseas CDIs left out.",
    rfooter="Yahoo Finance",
)
print(max(CHART_DIR.glob("*.png"), key=lambda p: p.stat().st_mtime))
print(map_file)
