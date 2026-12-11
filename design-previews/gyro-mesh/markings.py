"""Rigid top-face glyphs. Slim triangle strips lie on the key face, never on a button's sidewall."""
import math
from glb_tools import circle

def strokes(b,name,paths,width,material,parent,to_world):
    vertices=[];faces=[]
    for pts,closed in paths:
        if len(pts)<2:continue
        offset=len(vertices);n=len(pts)
        for i,(x,y) in enumerate(pts):
            prev=pts[(i-1)%n] if i or closed else pts[i]
            after=pts[(i+1)%n] if i<n-1 or closed else pts[i]
            def direction(a,b):
                dx=b[0]-a[0];dy=b[1]-a[1];m=math.hypot(dx,dy)
                return (-dy/m,dx/m) if m else (0,0)
            u=direction(prev,(x,y));v=direction((x,y),after)
            if u==(0,0):u=v
            if v==(0,0):v=u
            nx,ny=u[0]+v[0],u[1]+v[1];nlen=math.hypot(nx,ny) or 1;nx/=nlen;ny/=nlen
            half=width*.5/max(.55,nx*u[0]+ny*u[1])
            vertices.extend([to_world(x+nx*half,y+ny*half),to_world(x-nx*half,y-ny*half)])
        for i in range(n if closed else n-1):
            a=offset+2*i;c=offset+2*((i+1)%n);faces.extend([(a,a+1,c+1),(a,c+1,c)])
    return b.mesh(name,vertices,faces,material,parent)

def glyph(b,name,tag,cx,cy,z,r,width,material,parent):
    symbols={
        'Triangle':[([(0,1),(.98,-.78),(-.98,-.78)],True)],
        'Circle':[(circle(1,1,24),True)],'Square':[([(-.84,-.84),(.84,-.84),(.84,.84),(-.84,.84)],True)],
        'Cross':[([(-.8,-.8),(.8,.8)],False),([(-.8,.8),(.8,-.8)],False)],
        'X':[([(-.68,-1),(.68,1)],False),([(-.68,1),(.68,-1)],False)],
        'Y':[([(-.75,1),(0,0),(.75,1)],False),([(0,0),(0,-1)],False)],
        'A':[([(-.76,-1),(-.12,.98),(.12,.98),(.76,-1)],False),([(-.44,-.27),(.44,-.27)],False)],
        'B':[([(-.60,-1),(-.60,1),(.27,1),(.60,.71),(.60,.34),(.26,.03),(-.52,.03)],False),([(.1,.03),(.58,-.28),(.60,-.65),(.26,-1),(-.52,-1)],False)],
        'Minus':[([(-1,0),(1,0)],False)],'Plus':[([(-1,0),(1,0)],False),([(0,-1),(0,1)],False)],
        'Home':[([(-.91,-.07),(0,.79),(.91,-.07)],False),([(-.63,.10),(-.63,-.78),(.63,-.78),(.63,.10)],False)],
        'Capture':[(circle(.76,.76,20),True)],
    }
    paths=[([(x*r,y*r) for x,y in p],closed) for p,closed in symbols[tag]]
    return strokes(b,name,paths,width,material,parent,lambda x,y:(cx+x,cy+y,z))
