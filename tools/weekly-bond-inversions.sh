#!/bin/bash
# Weekly stacked bond yield inversion chart: redraw it after the RBA's Friday F2 release and email it.
# Run by launchd (~/Library/LaunchAgents/com.bryanpalmer.bond-inversions.plist), 2:15pm Fridays.
# F2 not yet updated (a late release or a public holiday): the chart comes out unchanged, and nothing is sent.

uv=/Users/bryanpalmer/.local/bin/uv
project=/Users/bryanpalmer/au-econ
log=$project/scratch/weekly-bond-inversions.log
chart="$project/CHARTS/rba-bonds - Australian Bond Yields/f2-bond-yield-inversions-stacked-since-2019-12.png"

cd $project || exit 1
mkdir -p scratch
echo "--- $(date '+%Y-%m-%d %H:%M:%S')" >>$log

before=$(shasum "$chart" 2>/dev/null | cut -d' ' -f1)
if ! $uv run run.py rba-bonds --charts stacked_yield_inversions >>$log 2>&1; then
    echo "Chart run failed; nothing sent" >>$log
    exit 1
fi
after=$(shasum "$chart" 2>/dev/null | cut -d' ' -f1)
if [[ -z $after ]]; then
    echo "No chart at $chart; nothing sent" >>$log
    exit 1
fi
if [[ $before == "$after" ]]; then
    echo "Chart unchanged (F2 not yet updated); nothing sent" >>$log
    exit 0
fi

$uv run tools/email_chart.py "$chart" "Bond yield inversions: $(date '+%d %b %Y')" \
    "Australian Government bonds: the 2-year yield's excess over the 3, 5 and 10-year yields, stacked, since December 2019. RBA F2, released $(date '+%A %d %B %Y')." >>$log 2>&1
