exec(open('sol.py').read().split("res={}")[0])
import datetime as dt
def hours(Y,M,D,off,k):
    mins=0;first=last=None
    for m in range(0,24*60,5):
        loc=dt.datetime(Y,M,D)+dt.timedelta(minutes=m);alt,az=sunpos(loc-dt.timedelta(hours=off))
        if alt<=1: continue
        lit=sum(1 for (x,y,nn) in pts[k] if math.sin(math.radians(az))*nn[0]+math.cos(math.radians(az))*nn[1]>0.08 and not blocked(x,y,alt,az))
        if lit>=2:
            mins+=5;first=first or loc;last=loc
    return mins/60,first,last
print('mes',*pts.keys(),sep=' | ')
for M in range(1,13):
    off=2 if 4<=M<=10 else 1
    row=[]
    for k in pts:
        h,f,l=hours(2026,M,21,off,k); row.append(f'{h:.1f}h'+(f' {f:%H:%M}-{l:%H:%M}' if f else ''))
    print(M,*row,sep=' | ')
