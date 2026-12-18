"""§7.11：區間「轉折次數排名／顯著性」篩選會不會改變期望值。
每天照標籤挑（不給參數）或固定股票池（給資料夾），只拿排名前幾（或 z 夠大）的區間去找 Z 訊號，
停損用現行（盤中碰到）和「5 分 K 收盤站上上緣」兩種，並和同一天 09:05 盲做配對。
  python3 tools/zone_rank_study.py                       # 每天照標籤挑（data/raw/2026-12-17/pit）
  python3 tools/zone_rank_study.py data/raw/2026-12-17/xsec   # 固定股票池
"""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import case_book as CB, intraday as I, zone_tool as ZT, zone_tactics as T, zone_playbook as Z
from market_data import load, Bar
P='data/raw/2026-12-17/pit'; L='data/raw/2026-12-17/long'
names=json.load(open('data/tw_profiles.json'))
ds={f[:-11]:load(f'{P}/{f}') for f in os.listdir(P) if f.endswith('_1d_1y.json')}
tags=CB.tag_table(ds,{k:v.get('shares') for k,v in names.items()})
pool=Z.load_pool(P)
def keep_fn(name):
    def f(zs,zi):
        inb=[z for z in zs if zi[(z[0],z[1])]['in']]
        if name=='全部': return zs
        if name=='n第1(同來源)': return [z for z in inb if zi[(z[0],z[1])]['rank']==1]
        if name=='n前2(同來源)': return [z for z in inb if zi[(z[0],z[1])]['rank']<=2]
        if name=='z第1': return [z for z in inb if zi[(z[0],z[1])]['zrank']==1]
        if name=='z前2': return [z for z in inb if zi[(z[0],z[1])]['zrank']<=2]
        if name=='z≥2': return [z for z in inb if (zi[(z[0],z[1])]['z'] or -9)>=2]
        if name=='z≥3': return [z for z in inb if (zi[(z[0],z[1])]['z'] or -9)>=3]
        if name=='n≥8(20天)': return [z for z in inb if zi[(z[0],z[1])]['n']>=8 and zi[(z[0],z[1])]['src']=='20天']
        if name=='只用20天': return [z for z in zs if zi[(z[0],z[1])]['src']=='20天']
    return f
V=['全部','n第1(同來源)','n前2(同來源)','z第1','z前2','z≥2','z≥3','n≥8(20天)']
res={v:{} for v in V}; res2={v:{} for v in V}; res3={v:{} for v in V}
USE_TAGS=len(sys.argv)<2
if not USE_TAGS:
    P=sys.argv[1]; pool=Z.load_pool(P); ds={f[:-11]:load(f'{P}/{f}') for f in os.listdir(P) if f.endswith('_1d_1y.json')}
for sym,(ctxs,_) in pool.items():
    p60=f'{L}/{sym}_60m_2y.json'; b60=load(p60) if os.path.exists(p60) else []
    zm=I.daily_zones(ctxs); days15=[I.resample_day(x.bars,15) for x in ctxs]; daily=ds[sym]
    for di,c in enumerate(ctxs):
        if c.day not in zm or not T.quality_ok(daily,c.day) or (USE_TAGS and not CB.tagged(tags,sym,daily,c.day)): continue
        if (Z.prev_ret(c) or 0)<0.01: continue
        h=[b for b in daily if b.time(8).date()<c.day][-120:]
        before=[b for b in b60 if b.time(8).date()<c.day]
        zs=ZT.merge_zones(zm[c.day]['密集'], ZT.long_zones(before,h[-1].close) if before else [])
        zi=CB.zone_stats(zs,days15,di,before,h[-1].close)
        for v in V:
            z2=keep_fn(v)(zs,zi)
            e=Z.setup_zone(c,z2,-1,last_min=60)
            if not e: continue
            t=T.trade(c,e)
            if not t: continue
            res[v].setdefault(c.day,[]).append((t['ret'],t['why']=='stop'))
            # close-based stop at hi
            lo,hi=e.level,e.level+e.width
            ex,_,why=Z.run_exit(c.bars,e.i_sig+1,-1,None,None,'level',level=hi)
            res2[v].setdefault(c.day,[]).append(Z.net_ret(t['entry'],ex,-1))
            res3[v].setdefault(c.day,[]).append(Z.net_ret(t['entry'],ex,-1)-T.baseline(c,-1))
for v in V:
    by=res[v]; fl=[x for a in by.values() for x in a]
    mu,t,n,g=I.cluster_mean_t({a:[x[0] for x in b] for a,b in by.items()})
    m2,t2,_,_=I.cluster_mean_t(res2[v]); m3,t3,_,_=I.cluster_mean_t(res3[v])
    print(f'{v:12s} {n:4d}筆 {g:2d}天 淨{mu:+.2%} t{t:+.1f} 勝{sum(x[0]>0 for x in fl)/n:.0%} 停損{sum(x[1] for x in fl)/n:.0%} | 收盤停損 淨{m2:+.2%} t{t2:+.1f} 比盲做{m3:+.2%} t{t3:+.1f}')
