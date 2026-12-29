"""Validate MIC172 log and compare equal-block short AB/BA chunks."""
from pathlib import Path
from collections import defaultdict
import sys,math,re,statistics as st,csv

def check(ok,why):
    if not ok:raise ValueError(why)
def q(xs,p):
    xs=sorted(xs);return xs[max(0,math.ceil(len(xs)*p)-1)]
def parse(s):
    lines=[x.rstrip() for x in s.splitlines()]
    check(lines and lines[0]=='MIC WASAPI MIC172 Windows x64' and lines[-1]=='FIM' and lines.count('FIM')==1 and 'INCOMPLETO' not in lines,'invalid envelope')
    start=next((i for i,l in enumerate(lines) if l.startswith('session ')),len(lines))
    check(all(l.startswith(('session ','evt ','sessionOK ')) for l in lines[start:-1]),'unexpected record')
    for mark in ('BYTES_OK 50724864','PROTOCOL_OK','switch_state_bytes 206069760 OK','cross_version_each_block_bytes 101449728 OK','meter_bytes 37748736 OK'):
        check(sum(line.rstrip(' ') == mark for line in s.splitlines())==1,'missing/duplicate '+mark)
    order=[(48000,0,0)]+[(rate,mode,r) for r in range(6) for rate,mode in [((48000,6),(48000,7),(48000,11),(96000,6),(96000,7),(96000,11))[(r+i)%6] for i in range(6)]]+[(48000,0,1)]
    out=[];sums={}
    for l in s.splitlines():
        if l.startswith('session '):
            check(len(out)<len(order) and (not out or out[-1][3] is not None),'unfinished or excess session')
            tokens=l.split()[1:]
            check(all(re.fullmatch(r'\w+=[^=\s]+',t) for t in tokens),'bad field')
            f=dict(t.split('=') for t in tokens)
            check(len(f)==len(tokens) and set('DSP mode round streamHz bufferFrames mmcss periodMS events queryPairP99MS'.split())<=f.keys(),'missing or duplicate field')
            check(f.get('requestedHz','48000')=='48000','requested rate')
            r,m,k=map(int,(f['DSP'],f['mode'],f['round']))
            check((r,m,k)==order[len(out)],'session order')
            check([f[x] for x in ('streamHz','bufferFrames','mmcss','periodMS')]==['48000','160','1','3.3333'],'device configuration')
            n=int(f['events']);check(n==(600 if m==0 else 2400),'count declared')
            overhead=float(f['queryPairP99MS']);check(math.isfinite(overhead) and overhead>=0,'calibration')
            events=[];seen=[0,0]
            out.append([(r,m,k),overhead,events,None])
        elif l.startswith('evt '):
            check(out and out[-1][3] is None and len(events)<n,'unexpected event')
            _,i,v,b,w,d,g,c,x,y,z=l.split()
            i,v,b,c=map(int,(i,v,b,c));w,d,g=map(float,(w,d,g))
            check(i==len(events),'index')
            check(all(math.isfinite(x) and x>=0 for x in (w,d,g)) and d<=w+1e-10 and 0<=c<2**64,'event values')
            if m==0:check(v==-1 and b==0 and d==0,'idle')
            else:
                exp=(k+i//480+i//240%2)%2
                check(v==exp,'variant order')
                phase=(1,1,1,2) if r==48000 else (2,3)
                check(b==phase[seen[v]%len(phase)],'cadence')
                seen[v]+=1
            parts=list(map(float,(x,y,z)))
            check(all(math.isfinite(t) and (t>0 if j<b else t==0) for j,t in enumerate(parts)),'invalid block time')
            check(parts[0]+parts[1]+parts[2]==d,'DSP sum')
            events.append((v,b,w,d,g,c,*parts))
        elif l.startswith('sessionOK '):
            check(out and out[-1][3] is None and len(events)==n,'session truncated')
            check(re.fullmatch(r'sessionOK sum0=[^=\s]+ sum1=[^=\s]+',l.rstrip()),'bad checksum fields')
            a,b=map(float,(l.split()[1].split('=')[1],l.split()[2].split('=')[1]))
            check(math.isfinite(a) and a==b,'sum mismatch')
            check(a==0 if m==0 else a!=0 and seen==[1200,1200],'count/sum')
            if (r,m) in sums:check(a==sums[r,m],'round sum mismatch')
            sums[r,m]=a
            out[-1][3]=a
    check(len(out)==38 and all(t[3] is not None for t in out),'sessions missing')
    return out

def stats(e):
    return dict(n=len(e),p50_ms=q([x[2] for x in e],.5),p99_ms=q([x[2] for x in e],.99),max_ms=max(x[2] for x in e),p50_cycles=q([x[5] for x in e],.5),p99_cycles=q([x[5] for x in e],.99),cpu_zero=sum(x[5]==0 for x in e),dsp_p99_ms=q([x[3] for x in e],.99),late=sum(x[2]>3.3333 for x in e),dsp_late=sum(x[3]>3.3333 for x in e),long_gaps=sum(x[4]>4.99995 for x in e))
def report(s,outdir):
    sessions=parse(s);rows=[];pairs=[];idle=[];cohorts=[];gaps=[];phases=[]
    for (r,m,k),overhead,e,_ in sessions:
        if m==0:
            t=stats(e);idle.append(dict(round=k,query_p99_ms=overhead,**t));continue
        for v in range(2):
            rows.append(dict(rate=r,mode=m,round=k,variant=v,query_p99_ms=overhead,**stats([x for x in e if x[0]==v])))
            for b in ((1,2) if r==48000 else (2,3)):
                cohorts.append(dict(rate=r,mode=m,round=k,variant=v,blocks=b,**stats([x for x in e if x[0]==v and x[1]==b])))
        if m==11:
            # 100 DSP warmup blocks per instance, then each advances only when selected.
            pos=[100,100]; bins=defaultdict(list)
            for ev in e:
                v,n,*_=ev
                split=any(j%16==0 for j in range(pos[v],pos[v]+n))
                pos[v]+=n
                bins[v,split].append(ev)
            for (v,split),xs in sorted(bins.items()):
                phases.append(dict(rate=r,mode=m,round=k,variant=v,split=int(split),**stats(xs)))
        for i in range(1,len(e)):
            if e[i][4]>4.99995:
                prev,cur=e[i-1],e[i]
                gaps.append(dict(rate=r,mode=m,round=k,index=i,previous_variant=prev[0],current_variant=cur[0],previous_wall_ms=prev[2],gap_ms=cur[4],previous_over=prev[2]>3.3333))
        for pair in range(5):
            for b in ((0,1,2) if r==48000 else (0,2,3)):
                chunk=e[pair*480:(pair+1)*480]
                a,c=(stats([x for x in chunk if x[0]==v and (b==0 or x[1]==b)]) for v in range(2))
                pairs.append(dict(rate=r,mode=m,round=k,pair=pair,blocks=b,order='AB' if (k+pair)%2==0 else 'BA',**{'delta_'+key:c[key]-a[key] for key in ('p50_ms','p99_ms','p50_cycles','p99_cycles','late','dsp_late')}))
    for name,data in [('sessions',rows),('pairs',pairs),('idle',idle),('cohorts',cohorts),('gaps',gaps),('phases',phases)]:
        if not data:continue
        with (outdir/(name+'.csv')).open('w') as f:
            w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
    with (outdir/'blocks.csv').open('w') as f:
        writer=csv.writer(f)
        writer.writerow('rate mode round event variant blocks index block_ms wall_ms late'.split())
        for (r,m,k),_,es,_ in sessions:
            pos=[100,100]
            for i,(v,n,w,d,g,c,*parts) in enumerate(es):
                for dt in parts[:n]:
                    writer.writerow([r,m,k,i,v,n,pos[v],dt,w,int(w>3.3333)])
                    pos[v]+=1
    print('MIC172 OK',sum(len(x[2]) for x in sessions),'events')
    for r,m in ((48000,6),(48000,7),(48000,11),(96000,6),(96000,7),(96000,11)):
        for v in range(2):
            sub=[x for x in rows if (x['rate'],x['mode'],x['variant'])==(r,m,v)]
            print(r,m,'MIC133 grupo ref' if v==0 else 'MIC153 render','p99 ms',st.median(x['p99_ms'] for x in sub),'late',sum(x['late'] for x in sub),'max',max(x['max_ms'] for x in sub),'p50 thread cycles',st.median(x['p50_cycles'] for x in sub))
        h=[x for x in pairs if (x['rate'],x['mode'],x['blocks'])==(r,m,0)]
        print('paired deltas',*[f'{k}={st.median(x[k] for x in h)}' for k in ('delta_p99_ms','delta_p50_cycles','delta_late')])
if __name__=='__main__':
    d=Path(sys.argv[2]);d.mkdir(parents=True,exist_ok=True);report(Path(sys.argv[1]).read_text(encoding='latin1'),d)
