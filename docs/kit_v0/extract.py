import pymupdf as fitz, json
from shapely.geometry import Polygon, LineString
from shapely.ops import unary_union
d=fitz.open('plano.pdf');p=d[0];dr=p.get_drawings()
k=43.25; Y0=354.7; X0=74.0
def T(pt): return (round((pt.y-X0)/k,3), round((Y0-pt.x)/k,3))
def pts(it):
    out=[]
    for seg in it['items']:
        if seg[0]=='l': out+= [T(seg[1]),T(seg[2])]
        elif seg[0]=='qu':
            q=seg[1]; out+=[T(q.ul),T(q.ur),T(q.lr),T(q.ll)]
        elif seg[0]=='c': out+=[T(seg[1]),T(seg[4])]
    return out
tris=[]
for i,x in enumerate(dr[:90]):
    P=pts(x)
    poly=Polygon(P).buffer(0)
    tris.append(poly)
# merge pairs
pieces=[]
for i in range(0,90,2):
    u=unary_union([tris[i],tris[i+1]]).buffer(0.002).buffer(-0.002)
    pieces.append(u)
allw=unary_union([q.buffer(0.004) for q in pieces]).buffer(-0.004)
print(allw.geom_type, getattr(allw,'geoms',None) and len(allw.geoms))
big=max(allw.geoms,key=lambda g:g.area) if allw.geom_type=='MultiPolygon' else allw
outer=Polygon(big.exterior)
print('area exterior bruta',round(outer.area,2),'muros',round(allw.area,2),'util',round(outer.area-allw.area,2))
ring=LineString(big.exterior.coords)
walls=[]
for q in pieces:
    if q.is_empty: continue
    c=list(q.minimum_rotated_rectangle.exterior.coords) if q.geom_type=='Polygon' else None
    coords=[(round(a,3),round(b,3)) for a,b in (q.exterior.coords if q.geom_type=='Polygon' else q.convex_hull.exterior.coords)][:-1]
    ext=q.buffer(0.01).intersects(ring) and q.buffer(0.01).intersection(ring).length>0.15
    walls.append({'p':coords,'ext':bool(ext)})
det=[]
for i,x in enumerate(dr[90:188],start=90):
    if x['type']=='s':
        P=pts(x)
        det.append({'p':P,'w':round((x.get('width') or .4)/k,4),'g':round(x['color'][0],2)})
for i in (139,):
    det.append({'p':pts(dr[i]),'w':0.01,'g':0.46,'f':1})
xs=[a for w in walls for a,b in w['p']];ys=[b for w in walls for a,b in w['p']]
print('bbox',min(xs),max(xs),min(ys),max(ys), len(walls),'muros', sum(w['ext'] for w in walls),'perimetrales')
json.dump({'walls':walls,'det':det,'outer':[(round(a,3),round(b,3)) for a,b in outer.exterior.coords]},open('plan.json','w'))
from shapely.geometry import Polygon as Pg
W=unary_union(pieces)
cl=W.buffer(0.8,join_style=2).buffer(-0.8,join_style=2)
cl=max(cl.geoms,key=lambda g:g.area) if cl.geom_type=='MultiPolygon' else cl
O=Pg(cl.exterior)
inner=O.difference(W.buffer(0.001))
# remove thin window bands: erode/dilate
rooms=inner.buffer(-0.16,join_style=2).buffer(0.16,join_style=2)
print('construida (contorno)',round(O.area,1),'útil aprox',round(rooms.area,1))
ring=LineString(O.exterior.coords)
for w,q in zip([w for w in walls],[q for q in pieces if not q.is_empty]):
    w['ext']=bool(q.buffer(0.02).intersection(ring).length>0.1)
print(sum(w['ext'] for w in walls),'perimetrales de',len(walls))
json.dump({'walls':walls,'det':det,'outer':[(round(a,3),round(b,3)) for a,b in O.exterior.coords]},open('plan.json','w'))
if rooms.geom_type=='MultiPolygon':
    for g in sorted(rooms.geoms,key=lambda g:g.bounds[0]): print([round(v,2) for v in g.bounds],round(g.area,2))
