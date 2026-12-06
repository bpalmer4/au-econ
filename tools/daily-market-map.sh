#!/bin/bash
# Daily ASX market map: draw the latest session's map and email it.
# Run by launchd (~/Library/LaunchAgents/com.bryanpalmer.asx-market-map.plist), 4:30pm weekdays.
# No trading today (a public holiday): the map is dated an earlier day, and nothing is sent.

uv=/Users/bryanpalmer/.local/bin/uv
project=/Users/bryanpalmer/au-econ
log=$project/scratch/daily-market-map.log

cd $project || exit 1
mkdir -p scratch
echo "--- $(date '+%Y-%m-%d %H:%M:%S')" >>$log

chart=$($uv run tools/market_map.py 2>>$log | tail -1)
today=$(date '+%d-%b-%Y' | tr '[:upper:]' '[:lower:]')   # as in the chart's file name, e.g. 07-dec-2026
if [[ $chart != *"$today"* ]]; then
    echo "No map for today ($today): got '$chart'; nothing sent" >>$log
    exit 0
fi

$uv run tools/email_chart.py "$chart" "ASX market map: $(date '+%d %b %Y')" \
    "Largest 200 ASX companies, $(date '+%A %d %B %Y'): latest price against the previous close." >>$log 2>&1
