#!/bin/bash
set -eu
cd "$(dirname "$0")"
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
g++ --version | head -1
for v in v5 candidate; do
 g++ -O3 -std=c++20 -fno-fast-math -ffp-contract=off -I../172/$v -DFACTORY=make_$v -DAUDIO_NS=audio_$v -DMIC_TYPE=Mic_$v -DTIMER_TYPE=Timer_$v -DMETRIC_TYPE=Metric_$v -DBUDGET_TYPE=Budget_$v -DMS_FUNCTION=ms_$v -c ../172/bridge.cpp -o "$d/$v.o"
done
g++ -O3 -std=c++20 -I../172 bench.cpp "$d"/*.o -o "$d/bench"
"$d/bench" > "$d/data"
gzip -n -c "$d/data" > data.csv.gz
python3 report.py
g++ -std=c++20 -O3 -I../172 -I../172/v5 groups.cpp -o "$d/groups"
"$d/groups" > groups.csv
