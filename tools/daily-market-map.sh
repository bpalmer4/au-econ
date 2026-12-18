#!/bin/bash
# Daily ASX market map: draw the latest session's map and two sector charts, and email all three.
# Run by launchd (~/Library/LaunchAgents/com.bryanpalmer.asx-market-map.plist), 4:30pm weekdays.
# No trading today (a public holiday): the map is dated an earlier day, and nothing is sent.

uv=/Users/bryanpalmer/.local/bin/uv
project=/Users/bryanpalmer/au-econ
log=$project/scratch/daily-market-map.log

cd $project || exit 1
mkdir -p scratch
echo "--- $(date '+%Y-%m-%d %H:%M:%S')" >>$log

charts=$($uv run tools/market_map.py 2>>$log | tail -3)   # sector moves, sector shares, then the map
moves=$(sed -n 1p <<<"$charts")
shares=$(sed -n 2p <<<"$charts")
map=$(sed -n 3p <<<"$charts")
today=$(date '+%d-%b-%Y' | tr '[:upper:]' '[:lower:]')   # as in the charts' file names, e.g. 07-dec-2026
if [[ $map != *"$today"* ]]; then
    echo "No map for today ($today): got '$map'; nothing sent" >>$log
    exit 0
fi

$uv run tools/email_chart.py "$map" "$moves" "$shares" "ASX market map: $(date '+%d %b %Y')" \
    "Largest 200 ASX companies, $(date '+%A %d %B %Y'): latest price against the previous close. \
The map, then each sector's change in market cap, then each sector's share of it." >>$log 2>&1
