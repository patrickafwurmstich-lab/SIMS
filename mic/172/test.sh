#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build evidence
flags=(-O3 -std=c++20 -fno-fast-math -ffp-contract=off)
for v in v5 candidate; do
 g++ "${flags[@]}" -I"$v" verify.cpp -o "build/verify_$v"
 "build/verify_$v"
 g++ "${flags[@]}" -I"$v" bytes.cpp -o "build/bytes_$v"
 "build/bytes_$v" "build/$v.bin"
 g++ "${flags[@]}" -I"$v" -DFACTORY=make_"$v" -DAUDIO_NS=audio_"$v" -DMIC_TYPE=Mic_"$v" -DTIMER_TYPE=Timer_"$v" -DMETRIC_TYPE=Metric_"$v" -DBUDGET_TYPE=Budget_"$v" -DMS_FUNCTION=ms_"$v" -c bridge.cpp -o "build/$v.o"
done
cmp build/v5.bin build/candidate.bin
wc -c build/*.bin
g++ "${flags[@]}" check.cpp -o build/check
build/check
g++ "${flags[@]}" switchcheck.cpp build/v5.o build/candidate.o -o build/switchcheck
build/switchcheck
g++ "${flags[@]}" fake.cpp -o build/fake
build/fake > build/synthetic.txt
python3 read164.py build/synthetic.txt build/synthetic_report
python3 - <<'PY'
from pathlib import Path
from read164 import parse
s=Path('build/synthetic.txt').read_text()
assert len(parse(s))==38
tests=[
('truncated',s.replace('FIM','INCOMPLETO')),
('bad byte count',s.replace('BYTES_OK 50724864','BYTES_OK 50724863')),
('bad phase',s.replace('evt 0 0 1 ','evt 0 0 2 ',1)),
('bad variant',s.replace('evt 0 0 1 ','evt 0 1 1 ',1)),
('bad sum',s.replace('sum0=275 sum1=275','sum0=275 sum1=276',1)),
('invalid endpoint',s.replace('bufferFrames=160','bufferFrames=159',1)),
('bad meters',s.replace('meter_bytes 37748736 OK','meter_bytes 37748735 OK',1)),
('missing mode',s.replace('mode=11','mode=10',1))]
line=next(x for x in s.splitlines() if x.startswith('evt 1 0 3 '))
fields=line.split()
for name,tail in [('missing',fields[-3:-1]),('nan',['nan','1','1']),('bad total',['1','1','1']),('zero',['0','1','1']),('negative',['-1','1','1'])]:
 tests.append((name,s.replace(line,' '.join(fields[:-3]+tail),1)))
tests.append(('padding',s.replace('evt 0 -1 0 ','evt 0 -1 0 ',1).replace('1000 0 0 0','1000 0 0 1',1)))
for name,t in tests:
 assert t!=s,name
 try:parse(t)
 except ValueError as e:print('rejected',name,str(e))
 else:raise AssertionError(name)
print('synthetic checks OK')
PY
