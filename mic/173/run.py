from read165 import *
import hashlib
raw=Path(sys.argv[1]).read_bytes()
print(hashlib.sha256(raw).hexdigest())
lines=raw.decode('latin1').splitlines()
base=[];t=[]
for l in lines:
 if l.startswith('clock172 '):
  assert base[-1].startswith('session ') and l.split()==['clock172','48000','0']
  t.append([])
 elif l.startswith('trace172 '):
  _,i,w,o,p,h,x,y=l.split()
  assert int(i)==len(t[-1]) and base[-1].startswith('session ')
  a=list(map(float,[w,o,p]))
  assert all(math.isfinite(v) and v>=0 for v in a)
  t[-1].append((*a,int(h),int(x),int(y)))
 else:base.append(l)
s='\n'.join(base)
sessions=parse(s)
assert len(t)==len(sessions)
Path('csv').mkdir(exist_ok=True)
report(s,Path('csv'))
for m in [0,6,7,11]:
 rows=[];d=[]
 for (key,_,e,_),a in zip(sessions,t):
  if key[1]!=m:continue
  assert len(e)==len(a)
  for i,(ev,u) in enumerate(zip(e,a)):
   assert u[1]<=ev[2]+1e-8
   rows.append((*ev[:5],*u[:4],ev[2]+u[2]))
   if i and not (u[3] or a[i-1][3]):
    d.append((u[4]-a[i-1][4],(u[5]-a[i-1][5])/10000,ev[4]-e[i-1][2]-a[i-1][2]-u[0]))
 print('mode',m,len(rows),'hr bad',sum(x[8]!=0 for x in rows),'max wall,dsp,gap,wait,io,probe,wall+probe',*[round(max(x[j] for x in rows),6) for j in (2,3,4,5,6,7,9)],'delta ranges',[(min(c),max(c)) for c in zip(*d)])
for m in [0,6,7,11]:
 z=[]
 for (key,_,e,_),a in zip(sessions,t):
  if key[1]!=m:continue
  for i in range(1,len(e)):
   z.append((e[i][4]+e[i][2]-e[i-1][2],key,i,e[i][4],e[i-1][2],e[i][2],(a[i][5]-a[i-1][5])/10000))
 print('fim aproximado >5ms',m,sum(x[0]>5 for x in z),max(z))
