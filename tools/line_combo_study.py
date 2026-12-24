"""區間二攻的訊號搭配使用者的線（2 折成本；在專案根目錄跑 python tools/line_combo_study.py）：線當濾網、線當停利，都和平移的線比。
結果 validation/2026-12-24_區間二攻搭配你的線.md。"""
import sys,os,glob,datetime as dt
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__))); sys.stdout.reconfigure(encoding='utf-8')
import line_scale_study as S, line_signal as K, user_lines_backtest as U, long_second_study as L, sj_backtest as B, zone_tactics as T, intraday as I
from multiprocessing import Pool
F,TX=.001425,.0015
net=lambda p,e:(p-e-.2*F*(p+e)-TX*p)/p      # 2 折
class All:
    def __contains__(s,x): return True
def fn(c,zs):
    e=B.second_entry(c,zs); t=T.trade(c,e) if e else None
    return {'px':t['entry'],'stop':t['stop'],'ex':t['exit'],'i':t['i_e'],'bars':c.bars,'pc':c.prev_close} if t else {}
def one(j):
    code,a,h,b=j; f=glob.glob(f'data/raw/sj5m/{code}.*_5m_sj.json')
    if not f: return code,None
    sym=os.path.basename(f[0]).split('_')[0]; d=f'data/raw/daily5y/{sym}_1d_5y.json'
    if not os.path.exists(d): return code,None
    out=[]
    for r in L.collect_one((f[0],d,sym,dt.date(2026,12,23),All(),fn)):
        q=r['r']
        if not q or r['trap']: continue
        old=r['day']<dt.date(2026,9,28)
        if old and not a-3*h<=q['pc']<=b+3*h: continue
        H=q['stop']-I.tick(q['stop']-1e-6); px=q['px']; o={'day':r['day'],'prev':r['prev'],'old':old,'hold':net(px,q['ex']),'v':[]}
        for s in S.SH:
            a2=S.shift(a,h,s,q['pc']); near=abs((H-a2)/h-round((H-a2)/h)); pas=K.near(a2,h,px,-1)<=H+1e-9; t1=K.near(a2,h,px,1)
            res=[]
            for tg in([t1],[t1,None],[t1,t1-h]):
                g,l,w,_=K.run(q['bars'],q['i'],-1,q['stop'],tg); res.append(net(px,sum(g+[q['bars'][-1].close]*len(l))/len(tg)))
            o['v'].append((near,pas,res,(px-t1)/px))
        out.append(o)
    return code,out
def st(v): 
    m,t=U.stat(v) if len(v)>1 else (float('nan'),)*2; return f'{m:+.2%}({len(v)}, t{t:.1f})'
if __name__=='__main__':
    jobs=[(c,r['a'],(r['b']-r['a'])/r['k'],r['b']) for c,r in K.load('data/user_lines.txt').items()]
    with Pool(2) as p: R=p.map(one,jobs)
    print({c:(None if x is None else len(x)) for c,x in R}); A=[r for _,x in R if x for r in x]
    for nm,f in(('全部',lambda r:1),('昨漲3%',lambda r:r['prev']>=.03),('昨漲3%更早',lambda r:r['prev']>=.03 and r['old']),('更早',lambda r:r['old'])):
        q=[r for r in A if f(r)]; print('##',nm,st([(r['day'],r['hold']) for r in q]))
        for lab,k in(('高點停在線附近(±1/8格)',lambda v:v[0]<=.125),('攻擊過程碰到線又收回',lambda v:v[1])):
            for g,ix in(('你的線',(0,)),('平移',(1,2,3))):
                y=[(r['day'],r['hold']) for r in q for i in ix if k(r['v'][i])]; n=[(r['day'],r['hold']) for r in q for i in ix if not k(r['v'][i])]
                print(' ',lab,g,'有',st(y),'沒有',st(n),'差 %+.2f%% t%.1f'%((lambda d:(d[0]*100,d[1]))(U.diff(y,n))))
        for m,lab in enumerate(('碰第1條線全出','第1條出一半','兩批')):
            for g,ix in(('你的線',(0,)),('平移',(1,2,3))):
                print(' 停利',lab,g,'比抱到13:20',st([(r['day'],r['v'][i][2][m]-r['hold']) for r in q for i in ix]))
