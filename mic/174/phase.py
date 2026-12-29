from read165 import *
import hashlib
for file in sys.argv[1:]:
 raw=Path(file).read_bytes()
 print(file,hashlib.sha256(raw).hexdigest())
 lines=raw.decode('latin1').splitlines()
 version=lines[0].split()[2]
 assert version in ['MIC164','MIC172']
 lines[0]=lines[0].replace(version,'MIC172')
 ss=parse('\n'.join(l for l in lines if not l.startswith(('trace172 ','clock172 '))))
 groups=defaultdict(list)
 with open(version+'.csv','w') as f:
  w=csv.writer(f);w.writerow('rate mode round index variant prevBlocks blocks phase gap prevWall wall endGap deltaDSP deltaOther nextGap block1 block2 block3'.split())
  for (r,m,k),_,e,_ in ss:
   if not m:continue
   pos=[100,100]
   for i,(v,b,a,d,g,c,*parts) in enumerate(e):
    phase=pos[v]%16;pos[v]+=b
    if not i:continue
    p=e[i-1];end=g+a-p[2];dd=d-p[3]
    nxt=e[i+1][4]+e[i+1][2]-a if i+1<len(e) else None
    if m==11:groups[r,v,p[1],b,phase].append(end)
    if end>5:w.writerow([r,m,k,i,v,p[1],b,phase,g,p[2],a,end,dd,a-p[2]-dd,nxt,*parts])
 for key,L in sorted(groups.items()):
  if max(L)>5:print(key,len(L),sum(x>5 for x in L))
 with open(version+'.csv') as f:
  rows=list(csv.DictReader(f))
 print('all',len(rows))
 R=[x for x in rows if x['mode']=='11']
 print('mode11',len(R),'phase0/1 touched',sum(any((int(x['phase'])+j)%16<2 for j in range(int(x['blocks']))) for x in R))
 for field in ['deltaDSP','nextGap','gap','deltaOther']:
  print(field,min(float(x[field]) for x in R),max(float(x[field]) for x in R))
 for split in [True,False]:
  L=[a for (r,v,p,b,h),values in groups.items() if r==96000 and (p,b)==(2,3) and any((h+j)%16<2 for j in range(b))==split for a in values]
  print('96k 2->3 phase01',split,len(L),sum(x>5 for x in L),q(L,.99))
