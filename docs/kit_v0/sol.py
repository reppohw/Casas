import json,math,datetime as dt
from pyproj import Transformer
T=Transformer.from_crs(4326,25830,always_xy=True)
els=json.load(open('osm.json'))
FH=3.0
def poly(s):
    v=list(map(float,s.split()));return [(v[i],v[i+1]) for i in range(0,len(v),2)]
own=[("p1",8,"440752.02 4472187.34 440753.73 4472187.16 440753.64 4472186.34 440752.66 4472177.82 440749.45 4472174.82 440744.35 4472175.33 440738.97 4472175.86 440735.27 4472176.23 440722.64 4472177.48 440722.8 4472178.97 440722.82 4472179.16 440730.82 4472178.35 440741.25 4472177.29 440750.92 4472176.31 440752.02 4472187.34"),
("p2",10,"440752.02 4472187.34 440750.92 4472176.31 440741.25 4472177.29 440741.56 4472180.24 440741.07 4472180.29 440731.12 4472181.27 440730.82 4472178.35 440722.82 4472179.16 440723.29 4472183.6 440725.34 4472183.38 440726.42 4472193.55 440724.38 4472193.77 440724.4 4472193.99 440725.06 4472200.17 440728.93 4472199.78 440729.36 4472204.09 440738.57 4472203.09 440738.27 4472199.89 440737.88 4472195.79 440737.58 4472192.57 440737.23 4472188.88 440737.03 4472186.84 440739.95 4472185.92 440742.53 4472185.11 440742.62 4472185.97 440742.85 4472188.29 440745.61 4472188 440752.02 4472187.34"),
("p5",9,"440741.25 4472177.29 440730.82 4472178.35 440731.12 4472181.27 440741.07 4472180.29 440741.56 4472180.24 440741.25 4472177.29"),
("p6",11,"440741.23 4472183.98 440741.01 4472181.77 440731.91 4472182.68 440732.13 4472184.88 440741.23 4472183.98"),
("p8",9,"440742.62 4472185.97 440742.53 4472185.11 440739.95 4472185.92 440742.62 4472185.97")]
obs=[(n,f*FH,poly(s)) for n,f,s in own]
for e in els:
    if not e['t'].startswith('B') or e['id']==239434995: continue
    lv=e['t'].split()[1] if len(e['t'].split())>1 and e['t'].split()[1].isdigit() else '6'
    pts=[T.transform(p[1],p[0]) for p in e['g']]
    obs.append((str(e['id'])+' '+e['t'],int(lv)*FH,pts))
json.dump([(n,h,p) for n,h,p in obs],open('obs.json','w'))
# facade
A=(440737.03,4472186.84);B=(440738.57,4472203.09)
L=math.dist(A,B);u=((B[0]-A[0])/L,(B[1]-A[1])/L);n=(u[1],-u[0])  # east
az_main=(math.degrees(math.atan2(n[0],n[1]))+360)%360
C=(440739.95,4472185.92);L2=math.dist(A,C);u2=((C[0]-A[0])/L2,(C[1]-A[1])/L2);n2=(-u2[1],u2[0])
az_ang=(math.degrees(math.atan2(n2[0],n2[1]))+360)%360
print('fachada principal mira a',round(az_main,1),'angulada',round(az_ang,1))
Z=8*FH+1.4
wins={'V1 (hab. 2,61)':11.49,'V2 (1,94)':9.36,'V3 (3,38)':6.36,'V4 (2,66)':3.24,'V5 (1,71)':1.16}
pts={}
for k,s in wins.items():
    pts[k]=[(A[0]+u[0]*(s+d)+n[0]*0.25,A[1]+u[1]*(s+d)+n[1]*0.25,n) for d in (-0.4,0,0.4)]
pts['V6 angulada']=[(A[0]+u2[0]*(1.5+d)+n2[0]*0.25,A[1]+u2[1]*(1.5+d)+n2[1]*0.25,n2) for d in (-0.6,0,0.6)]
def sunpos(t):  # t aware UTC
    lat,lon=40.398,-3.698
    doy=t.timetuple().tm_yday; h=t.hour+t.minute/60
    g=2*math.pi/365*(doy-1+(h-12)/24)
    eq=229.18*(0.000075+0.001868*math.cos(g)-0.032077*math.sin(g)-0.014615*math.cos(2*g)-0.040849*math.sin(2*g))
    de=0.006918-0.399912*math.cos(g)+0.070257*math.sin(g)-0.006758*math.cos(2*g)+0.000907*math.sin(2*g)-0.002697*math.cos(3*g)+0.00148*math.sin(3*g)
    tst=h*60+eq+4*lon; ha=math.radians(tst/4-180)
    la=math.radians(lat)
    cz=math.sin(la)*math.sin(de)+math.cos(la)*math.cos(de)*math.cos(ha)
    zen=math.acos(max(-1,min(1,cz))); alt=90-math.degrees(zen)
    az=math.degrees(math.atan2(math.sin(ha),math.cos(ha)*math.sin(la)-math.tan(de)*math.cos(la)))+180
    return alt,az%360
def blocked(x,y,alt,az):
    dx,dy=math.sin(math.radians(az)),math.cos(math.radians(az)); ta=math.tan(math.radians(alt))
    for nme,h,P in obs:
        for i in range(len(P)-1):
            (x1,y1),(x2,y2)=P[i],P[i+1]
            ex,ey=x2-x1,y2-y1; den=dx*ey-dy*ex
            if abs(den)<1e-12: continue
            t=((x1-x)*ey-(y1-y)*ex)/den; s=((x1-x)*dy-(y1-y)*dx)/den
            if t>0.05 and 0<=s<=1 and h> Z+t*ta: return nme
    return None
res={}
days={'21 dic':(2026,12,21,1),'21 mar':(2027,3,21,1),'21 jun':(2026,6,21,2),'21 sep':(2026,9,21,2)}
for dn,(Y,M,D,off) in days.items():
    for k,pl in pts.items():
        mins=0;spans=[];cur=None
        for m in range(0,24*60,5):
            loc=dt.datetime(Y,M,D,0,0)+dt.timedelta(minutes=m)
            utc=loc-dt.timedelta(hours=off)
            alt,az=sunpos(utc)
            ok=False
            if alt>1:
                lit=0
                for (x,y,nn) in pl:
                    cosi=math.sin(math.radians(az))*nn[0]+math.cos(math.radians(az))*nn[1]
                    if cosi>0.08 and not blocked(x,y,alt,az): lit+=1
                ok=lit>=2
            if ok:
                mins+=5
                if cur is None: cur=loc
            elif cur is not None: spans.append((cur,loc));cur=None
        res[(dn,k)]=(mins,spans)
        print(dn,k,f'{mins/60:.1f} h',' '.join(f"{a:%H:%M}-{b:%H:%M}" for a,b in spans))
print('--- bloqueos 21 dic V3/V5 y 21 mar V5')
from collections import Counter
for (Y,M,D,off),k in [((2026,12,21,1),'V3 (3,38)'),((2026,12,21,1),'V1 (hab. 2,61)'),((2027,3,21,1),'V5 (1,71)')]:
    c=Counter()
    for m in range(7*60,15*60,15):
        loc=dt.datetime(Y,M,D)+dt.timedelta(minutes=m);alt,az=sunpos(loc-dt.timedelta(hours=off))
        x,y,nn=pts[k][1]
        cosi=math.sin(math.radians(az))*nn[0]+math.cos(math.radians(az))*nn[1]
        if alt>1 and cosi>0.08: c[blocked(x,y,alt,az)]+=1; print(k,f'{loc:%H:%M}',round(alt),round(az),blocked(x,y,alt,az))
    print(k,c)
