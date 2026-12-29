import csv,gzip,math,collections
def p(a,q):return round(sorted(a)[math.ceil(len(a)*q)-1],4)
phase=collections.defaultdict(list)
events=collections.defaultdict(list)
pos=collections.defaultdict(lambda:100)
with gzip.open('data.csv.gz','rt') as f:
 for a in csv.DictReader(f):
  r,m,k,i,v,n=[int(a[j]) for j in 'rate mode k event v n'.split()]
  key=r,m,k,v
  assert i==len(events[key]) and n in (1,2,3)
  events[key].append(float(a['wall']))
  for j in range(n):
   t=int(a['c'+str(j)])/1e6
   assert t>0
   phase[r,m,v,pos[key]%16].append(t)
   pos[key]+=1
assert len(events)==72 and all(len(l)==600 for l in events.values())
print('rate mode version eventP99 >10/3ms CPU_p50_phases_0_1_2to7_8to15')
for r in [48000,96000]:
 for m in [6,7,11]:
  for v in [0,1]:
   e=sum((events[r,m,k,v] for k in range(6)),[])
   print(r,m,v,p(e,.99),sum(x>10/3 for x in e),*[p(sum((phase[r,m,v,j] for j in g),[]),.5) for g in [[0],[1],range(2,8),range(8,16)]])
with open('phase.csv','w') as f:
 w=csv.writer(f);w.writerow(['rate','mode','variant','phase','n','cpu50_ms','cpu99_ms'])
 for key,l in sorted(phase.items()):w.writerow([*key,len(l),p(l,.5),p(l,.99)])
with gzip.open('data.csv.gz','rt') as f:
 late=[sum(int(a['c'+str(j)]) for j in range(3))/1e6 for a in csv.DictReader(f) if float(a['wall'])>10/3]
 print('late events, CPU blocks above period, max CPU ms',len(late),sum(x>10/3 for x in late),max(late,default=0))
