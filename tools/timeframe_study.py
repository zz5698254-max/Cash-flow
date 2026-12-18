"""§7.12：訊號、停損改用 1／2／3／5 分 K（用 1 分 K 合成）時的期望值，以及持倉中碰到漲停的風險。
每天照標籤挑（data/raw/2026-12-17/pit）、有 1 分 K 的股票日（11/25～12/17）。區間一樣是開盤前畫好的（20 天＋長期）。
停損三種：盤中碰到 ref＋1 檔；N 分 K 收盤站上區間上緣 → 下一根開盤出；同上＋盤中保險（min(停損＋1 個寬, 漲停價−2 檔)）。
  python3 tools/timeframe_study.py
"""
import sys, os, json, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import case_book as CB, intraday as I, zone_tool as ZT, zone_tactics as T, zone_playbook as Z, tick_entry as TE
from intraday import DayCtx
from market_data import load
P='data/raw/2026-12-17/pit'; L='data/raw/2026-12-17/long'; M='data/raw/2026-12-17/m1'
names=json.load(open('data/tw_profiles.json'))
ds={f[:-11]:load(f'{P}/{f}') for f in os.listdir(P) if f.endswith('_1d_1y.json')}
tags=CB.tag_table(ds,{k:v.get('shares') for k,v in names.items()})
pool=Z.load_pool(P)
TFS=(1,2,3,5)
res={}   # key -> {day:[(ret, flags)]}
def add(k,day,r,lim):
    res.setdefault(k,{}).setdefault(day,[]).append((r,lim))
nsd=0
for sym,(ctxs,_) in pool.items():
    paths=sorted(glob.glob(f'{M}/{sym}_1m_*.json'))
    if not paths: continue
    m1d=TE.day_m1(paths)
    p60=f'{L}/{sym}_60m_2y.json'; b60=load(p60) if os.path.exists(p60) else []
    zm=I.daily_zones(ctxs); daily=ds[sym]
    for c in ctxs:
        if c.day not in zm or c.day not in m1d or not T.quality_ok(daily,c.day) or not CB.tagged(tags,sym,daily,c.day): continue
        if (Z.prev_ret(c) or 0)<0.01: continue
        h=[b for b in daily if b.time(8).date()<c.day][-120:]
        before=[b for b in b60 if b.time(8).date()<c.day]
        zs=ZT.merge_zones(zm[c.day]['密集'], ZT.long_zones(before,h[-1].close) if before else [])
        m1=m1d[c.day]
        if len(m1)<200: continue
        nsd+=1
        limup=c.prev_close*1.1
        bars={n:(m1 if n==1 else I.resample_day(m1,n)) for n in TFS}
        # (A) 訊號用 5 分 K（由 1 分 K 合成），停損用 N 分 K 收盤
        # (B) 訊號、停損都用 N 分 K
        for n in TFS:
            cx=DayCtx(c.day,bars[n],prev_close=c.prev_close)
            e=Z.setup_zone(cx,zs,-1,last_min=60)
            if not e or e.i_sig+1>=len(cx.bars): continue
            px=cx.bars[e.i_sig+1].open
            if px>=e.stop: continue
            lo,hi=e.level,e.level+e.width
            t_entry=cx.bars[e.i_sig+1].ts
            for sn in TFS:
                sb=bars[sn]; i0=next(k for k,b in enumerate(sb) if b.ts+sn*60>t_entry)  # stop bars from the one containing entry
                # 盤中碰停損
                if sn==n:
                    ex,jx,why=Z.run_exit(cx.bars,e.i_sig+1,-1,e.stop,None,'hold')
                    add((n,'盤中碰到'),c.day,Z.net_ret(px,ex,-1),(max(b.high for b in cx.bars[e.i_sig+1:jx+1])>=limup*0.999, ex>=limup*0.999))
                # N 分 K 收盤站上上緣 → 下一根開盤出
                for ins in (False,True):
                    hard=min(I.ceil_tick(e.stop+e.width), round(limup-2*I.tick(limup),2)) if ins else None
                    ex=None; mx=px
                    for j in range(i0,len(sb)):
                        b=sb[j]
                        if b.ts>=t_entry: mx=max(mx,b.high)
                        if b.ts+sn*60<=t_entry: continue
                        if hard and b.high>=hard:
                            ex=max(hard,b.open) if b.ts>t_entry else hard; break
                        if b.close>hi and j+1<len(sb):
                            ex=sb[j+1].open; break
                    if ex is None: ex=sb[-1].close
                    if ins:
                        add((n,f'{sn}分K收盤+保險'),c.day,Z.net_ret(px,ex,-1),(mx>=limup*0.999, ex>=limup*0.999)); continue
                    add((n,f'{sn}分K收盤'),c.day,Z.net_ret(px,ex,-1),(mx>=limup*0.999, ex>=limup*0.999))
                    if ex>=limup*0.999 and n==5 and sn==3: print('出在漲停價',sym,c.day,'pc',c.prev_close,'entry',px,'exit',ex,'stop',e.stop,'zone',round(lo,2),round(hi,2),'ret',round(Z.net_ret(px,ex,-1),4), 'locked1m',sum(1 for b in m1 if b.high==b.low>=limup*0.999))
print('股票日',nsd)
for n in TFS:
  for k in sorted({k for k in res if k[0]==n},key=lambda k:(k[1]!='盤中碰到',k[1])):
    by=res[k]; fl=[x for v in by.values() for x in v]
    mu,t,N,g=I.cluster_mean_t({a:[x[0] for x in v] for a,v in by.items()})
    print(f'訊號{n}分K 停損{k[1]:6s} {N:3d}筆 {g:2d}天 淨{mu:+.2%} t{t:+.1f} 勝{sum(x[0]>0 for x in fl)/N:.0%} 最差{min(x[0] for x in fl):+.1%} 虧>4%:{sum(x[0]<-.04 for x in fl)} 持倉中碰漲停:{sum(x[1][0] for x in fl)} 出在漲停價:{sum(x[1][1] for x in fl)}')
