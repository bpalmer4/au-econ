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

Usage: uv run tools/market_map.py [count] [period]
  count   how many companies, default 200
  period  a number and a unit (d, w, mo, y), e.g. 1w for the past week; or the first day,
          e.g. 2026-11-30. A company with no close before the period is grey, marked n/a.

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
CHART_DIR = Path(__file__).resolve().parent.parent / "CHARTS" / "market_map"

args = sys.argv[1:]
counts = [arg for arg in args if arg.isdigit()]
periods = [arg for arg in args if is_period(arg)]
if len(counts) > 1 or len(periods) > 1 or len(counts) + len(periods) < len(args):
    sys.exit("Usage: uv run tools/market_map.py [count] [period], e.g. 200 1w")
count = int(counts[0]) if counts else DEFAULT_COUNT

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
    move = (companies["close"] / base - 1) * 100
    if move.isna().any():
        print(f"No close before {start:%d %b %Y}, shown n/a: {', '.join(move.index[move.isna()])}")
    span = f"{base_date:%d %b %Y} to {latest:%d %b %Y}"
    measure = f"latest close against the close on {base_date:%d %b %Y}"
    sessions = max(1, int((closes.index > base_date).sum()))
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
print(max(CHART_DIR.glob("*.png"), key=lambda p: p.stat().st_mtime))
