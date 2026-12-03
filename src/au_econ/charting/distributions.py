"""Histograms of a daily price's month-end to month-end changes, marking the latest month."""

import mgplot as mg
import numpy as np
import pandas as pd

BIN_WIDTH = 0.5  # percentage points
BAR_FILL = 0.8  # share of each bin a bar covers
PERCENT = 100
SIGMA = "\N{GREEK SMALL LETTER SIGMA}"
LATEST_LINE = {"color": "darkred", "linestyle": "--", "linewidth": 1.5}


def monthly_change_histogram(
    series: pd.Series, *, title: str, lfooter_lead: str, rfooter: str, pre_tag: str = ""
) -> None:
    """Chart a histogram of a daily series' monthly changes, marking the latest month.

    Each change runs from the last quote of one month to the last quote of the next; the
    current calendar month is incomplete and left out. The latest month's sigma score is
    measured against the mean and standard deviation of every month before it. The left
    footer is lfooter_lead followed by the span of months charted.
    """
    series = series.dropna()
    if not isinstance(series.index, pd.PeriodIndex):
        raise TypeError(f"expected a daily PeriodIndex for {title}, got {type(series.index).__name__}")
    month_end = series.groupby(series.index.asfreq("M")).last()
    month_end = month_end[month_end.index < pd.Period.now("M")]
    changes = (month_end.pct_change() * PERCENT).dropna()
    if changes.empty:
        raise ValueError(f"no complete monthly changes for {title}")
    latest_month, latest = changes.index[-1], float(changes.iloc[-1])
    earlier = changes.iloc[:-1]
    sigma = (latest - earlier.mean()) / earlier.std()

    edges = np.arange(
        np.floor(changes.min() / BIN_WIDTH) * BIN_WIDTH,
        np.ceil(changes.max() / BIN_WIDTH) * BIN_WIDTH + BIN_WIDTH,
        BIN_WIDTH,
    )
    counts = pd.cut(changes, edges.tolist(), include_lowest=True).value_counts(sort=False)
    counts.index = pd.Index(edges[:-1] + BIN_WIDTH / 2)

    mg.bar_plot_finalise(
        counts,
        width=BAR_FILL * BIN_WIDTH,
        title=f"{title}: distribution of monthly changes",
        xlabel="Change from the end of the previous month (%)",
        ylabel="Number of months",
        axvline={"x": latest, **LATEST_LINE, "text": f"{latest_month}: {latest:.1f}%, {sigma:.2f}{SIGMA}"},
        lfooter=f"{lfooter_lead}Monthly changes {changes.index[0]} to {latest_month}. ",
        rfooter=rfooter,
        pre_tag=pre_tag,
    )
