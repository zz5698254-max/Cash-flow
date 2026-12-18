"""§7.14：訊號出來到真的下單，晚 0～5 分鐘的代價（1 分 K，每天照標籤挑、11/25～12/17）。
Z＝第一次收回就空；R＝二攻不過（RH＋RN），訊號到 11:00。晚 k 分鐘＝訊號 5 分 K 收完後第 k 根 1 分 K 開盤進場；
等的時候先碰到停損就不做。停損、出場不變。
  python3 tools/entry_delay_study.py
"""
import sys, os, json, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import case_book as CB, intraday as I, zone_tactics as T, zone_tool as ZT, zone_playbook as Z, tick_entry as TE
import second_attack_study as S
from market_data import load
P='data/raw/2026-12-17/pit'; L='data/raw/2026-12-17/long'; M='data/raw/2026-12-17/m1'
names=json.load(open('data/tw_profiles.json'))
ds={f[:-11]:load(f'{P}/{f}') for f in os.listdir(P) if f.endswith('_1d_1y.json')}
tags=CB.tag_table(ds,{k:v.get('shares') for k,v in names.items()})
pool=Z.load_pool(P)
K=(0,1,2,3,5)
res={(v,k):{} for v in ('Z','R') for k in K}; skip={(v,k):0 for v in ('Z','R') for k in K}
for sym,(ctxs,_) in pool.items():
    paths=sorted(glob.glob(f'{M}/{sym}_1m_*.json'))
    if not paths: continue
    m1d=TE.day_m1(paths); p60=f'{L}/{sym}_60m_2y.json'; b60=load(p60) if os.path.exists(p60) else []
    zm=I.daily_zones(ctxs); daily=ds[sym]
    for c in ctxs:
        if c.day not in zm or c.day not in m1d or (Z.prev_ret(c) or 0)<0.01 or not T.quality_ok(daily,c.day) or not CB.tagged(tags,sym,daily,c.day): continue
        h=[b for b in daily if b.time(8).date()<c.day][-120:]; before=[b for b in b60 if b.time(8).date()<c.day]
        zs=ZT.merge_zones(zm[c.day]['密集'], ZT.long_zones(before,h[-1].close) if before else [])
        m1=m1d[c.day]
        for v,fn in (('Z',S.VARIANTS['Z 第一次收回就空（現行）']),('R',S.VARIANTS['RH＋RN 哪個先到做哪個'])):
            e=fn(c,zs,120)
            if not e or e.i_sig+1>=len(c.bars): continue
            t_end=c.bars[e.i_sig+1].ts
            t0=next((k for k,b in enumerate(m1) if b.ts>=t_end),None)
            if t0 is None: continue
            for k in K:
                i=t0+k
                if i>=len(m1): continue
                if any(b.high>=e.stop for b in m1[t0:i]) or m1[i].open>=e.stop: skip[(v,k)]+=1; continue
                ex,why=TE.exit_1m(m1,i,m1[i].open,e.stop,True)
                res[(v,k)].setdefault(c.day,[]).append(Z.net_ret(m1[i].open,ex,-1))
for v in ('Z','R'):
    for k in K:
        mu,t,n,g=I.cluster_mean_t(res[(v,k)])
        print(v,f'晚{k}分鐘進',n,'筆',g,'天',f'{mu:+.2%}',f't{t:+.1f}','等的時候先碰停損',skip[(v,k)])
