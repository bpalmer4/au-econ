#!/bin/bash
# Daily ASX market map: draw the latest session's map and two sector charts, and email all three.
# Run by launchd (~/Library/LaunchAgents/com.bryanpalmer.asx-market-map.plist), 4:30pm weekdays.
# No trading today (a public holiday): the map is dated an earlier day, and the daily email is not sent.
# Fridays, trading or not: a second email has the week's map and sector moves, and the ASX 200 over 3 months.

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
    echo "No map for today ($today): got '$map'; daily email not sent" >>$log
else
    $uv run tools/email_chart.py "$map" "$moves" "$shares" "ASX market map: $(date '+%d %b %Y')" \
        "Largest 200 ASX companies, $(date '+%A %d %B %Y'): latest price against the previous close. \
The map, then each sector's change in market cap, then each sector's share of it." >>$log 2>&1
fi

# Fridays: the week's map and sector moves, and three months of the ASX 200
[[ $(date '+%u') == 5 ]] || exit 0
monday=$(date -v-4d '+%Y-%m-%d')   # so the week's moves start from the last close before Monday
charts=$($uv run tools/market_map.py "$monday" 2>>$log | tail -3)
moves=$(sed -n 1p <<<"$charts")
map=$(sed -n 3p <<<"$charts")
index=$($uv run tools/quote.py ^AXJO ASX 3mo 2>>$log | tail -1)
if [[ $map != *.png || $moves != *.png || $index != *.png ]]; then
    echo "Weekly charts incomplete: map '$map', moves '$moves', index '$index'; weekly email not sent" >>$log
    exit 1
fi
span=$(basename "$map" .png | sed 's/^.*companies-//' | tr '-' ' ')   # e.g. 11 dec 2026 to 18 dec 2026
$uv run tools/email_chart.py "$map" "$moves" "$index" "ASX week: $span" \
    "Largest 200 ASX companies, close to close, $span. \
The map, then each sector's change in market cap, then the ASX 200 over three months, daily." >>$log 2>&1
