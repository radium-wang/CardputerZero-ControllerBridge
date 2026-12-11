"""Original Switch Pro surface model, built from swept palm and center cross-sections.

The controller shell has one continuous signed surface. Both faces meet through
the sides of each grip. The sleeve seams follow different curves on the face
and back, and are clipped through triangles instead of following mesh edges.
"""
import math
from functools import lru_cache
from glb_tools import circle,rounded_rect,split_surface,unit
from markings import glyph,strokes

def spline(points,t):
    if t<=points[0][0]:return points[0][1]
    for i,((a,p),(b,q)) in enumerate(zip(points,points[1:])):
        if t>b:continue
        s=(t-a)/(b-a);m=(q-p)/(b-a)
        def slope(k):
            if k in (0,len(points)-1):return m
            aa,pp=points[k-1];bb,qq=points[k];cc,rr=points[k+1]
            x=(qq-pp)/(bb-aa);y=(rr-qq)/(cc-bb)
            return 2*x*y/(x+y) if x*y>0 else 0
        return (2*s**3-3*s*s+1)*p+(s**3-2*s*s+s)*(b-a)*slope(i)+(-2*s**3+3*s*s)*q+(s**3-s*s)*(b-a)*slope(i+1)
    return points[-1][1]

@lru_cache(maxsize=8192)
def sections(row):
    s=row
    core=-1
    if 3<s<66.6:
        # Broad top rail and short, almost horizontal lower bridge.
        fy=(1-abs((s-34.8)/31.8)**6)**(1/6)
        core=spline([(3,46),(13,56),(29,61),(46,58),(56,51),(66.6,42)],s)*fy
        cz=spline([(3,-.4),(23,.8),(45,-.5),(66.6,-5.5)],s)
        rz=spline([(3,13),(18,15.1),(35,15),(66.6,12.7)],s)*fy
    else:cz=rz=0
    if 6<s<105:
        cx=spline([(6,43),(17,48),(36,53),(60,58),(85,61),(105,61.8)],s)
        rx=spline([(6,10.6),(20,14.7),(41,16.4),(64,17.5),(83,15.5),(105,14.8)],s)
        gz=spline([(6,-.7),(24,-.5),(49,-3.8),(66,-8),(86,-14.4),(105,-18.5)],s)
        gd=spline([(6,13),(24,16),(47,18.5),(63,20.2),(85,17.9),(105,14.5)],s)
        # Rounded palm ends: an elliptical termination along their actual swept axis.
        fac=math.sqrt(max(0,1-((s-89)/16)**2)) if s>89 else math.sqrt(max(0,1-((s-18)/12)**2)) if s<18 else 1
        rx*=fac;gd*=fac
    else:cx=rx=gz=gd=0
    return core,cz,rz,cx,rx,gz,gd

def field(x,y,z):
    s=53-y;a=abs(x)
    rx,cz,rz,gc,gr,gz,gd=sections(round(s,3))
    core=((a/rx)**4+abs((z-cz)/rz)**3.2)**.28-1 if rx>0 and rz>0 else 2
    body=core*min(rx,rz) if rx>0 else 7+max(3-s,s-66.6,0)
    palm=(math.hypot((a-gc)/gr,(z-gz)/gd)-1)*min(gr,gd) if gr>0 and gd>0 else 7+max(6-s,s-105,0)
    k=7.0;h=max(k-abs(body-palm),0)/k
    return min(body,palm)-h*h*k*.25

def depth(x,y):
    return exterior(lambda z:field(x,y,z),40,-47)
def shoulder_y(x,z):
    return exterior(lambda y:field(x,y,z),57,-60)
def exterior(distance,start,end):
    prev=start
    for i in range(int(start)-1,int(end),-1):
        if distance(i)<=0:
            low=i;high=prev
            for _ in range(9):
                c=(low+high)/2
                if distance(c)<=0:low=c
                else:high=c
            return (low+high)/2
        prev=i
    return None

def shell_mesh(spacing=3.8):
    xyz=[];values=[];pts=[];norms=[];faces=[];edges={}
    nx,ny,nz=[int(math.ceil(n/spacing))+1 for n in (170,121,91)]
    for k in range(nz):
        for j in range(ny):
            for i in range(nx):
                x=-85+i*spacing;y=-59+j*spacing;z=-45+k*spacing
                xyz.append((x,y,z));values.append(field(x,y,z))
    def crossing(i,j):
        key=(i,j) if i<j else (j,i)
        if key in edges:return edges[key]
        a,b=xyz[i],xyz[j];va,vb=values[i],values[j]
        # Refine the intersection on the analytic surface; linearly interpolated coarse
        # samples alone would turn the grip ends into a polygonal tip.
        aa,bb=(0,1) if va<0 else (1,0)
        for _ in range(6):
            t=(aa+bb)/2;p=tuple(a[q]+t*(b[q]-a[q]) for q in range(3))
            if field(*p)<=0:aa=t
            else:bb=t
        t=(aa+bb)/2;p=tuple(a[q]+t*(b[q]-a[q]) for q in range(3))
        x,y,z=p;e=.23
        nn=unit((field(x+e,y,z)-field(x-e,y,z),field(x,y+e,z)-field(x,y-e,z),field(x,y,z+e)-field(x,y,z-e)))
        idx=len(pts);pts.append(p);norms.append(nn);edges[key]=idx;return idx
    def face(a,b,c):
        pa,pb,pc=pts[a],pts[b],pts[c]
        ex,ey,ez=[pb[q]-pa[q] for q in range(3)];fx,fy,fz=[pc[q]-pa[q] for q in range(3)]
        n=(ey*fz-ez*fy,ez*fx-ex*fz,ex*fy-ey*fx)
        if sum(n[q]*(norms[a][q]+norms[b][q]+norms[c][q]) for q in range(3))<0:b,c=c,b
        faces.append((a,b,c))
    stride=nx*ny;tets=((0,1,2,6),(0,2,3,6),(0,3,7,6),(0,7,4,6),(0,4,5,6),(0,5,1,6))
    for k in range(nz-1):
        for j in range(ny-1):
            for i in range(nx-1):
                n=(k*ny+j)*nx+i
                cube=[n,n+1,n+1+nx,n+nx,n+stride,n+1+stride,n+1+nx+stride,n+nx+stride]
                signs=[values[v]<0 for v in cube]
                if all(signs) or not any(signs):continue
                for tt in tets:
                    inside=[cube[t] for t in tt if signs[t]];outside=[cube[t] for t in tt if not signs[t]]
                    if len(inside) in (0,4):continue
                    if len(inside)==3:inside,outside=outside,inside
                    if len(inside)==1:face(*(crossing(inside[0],o) for o in outside))
                    else:
                        a,b=inside;c,d=outside;p,q,r,s=crossing(a,c),crossing(a,d),crossing(b,d),crossing(b,c)
                        face(p,q,r);face(p,r,s)
    return pts,norms,faces

def build_pro(b):
    root=b.node('Switch_Pro')
    material=lambda n,col,r=.65,m=0:b.material(n,col,r,m)
    smoke=material('Smoke_graphite','#404648',.43);sleeve=material('Grip_sleeve','#303536',.79)
    rubber=material('Stick_rubber','#34393a',.82);key=material('Button_cap','#343a3c',.47)
    side=material('Button_side','#272c2e',.5);gap=material('Molded_seam','#242a2b',.6)
    recess=material('Socket_shadow','#1d2224',.61);deck=material('Top_deck','#2a3032',.38)
    ring=material('Stick_collar','#4b5152',.49);legend=material('Printed_legend','#b9bfc0',.61)
    brand=material('Subdued_marking','#687071',.68);trim=material('Socket_liner','#7b8484',.47,.34)
    led=material('Player_indicator','#75b68a',.45)
    surface=shell_mesh()
    def boundary(p):
        x,y,z=p;s=53-y;a=abs(x)
        # In front, the sleeve seam falls diagonally toward the lower bridge. From the back
        # its upper edge runs farther down the shoulder, then sweeps into the inside of the grip.
        face=spline([(0,88),(27,70),(48,53),(64,37),(106,29)],s)
        back=spline([(0,92),(29,76),(40,60),(45,48),(55,41),(68,37),(106,29)],s)
        mix=max(0,min(1,(z+14)/25));mix=mix*mix*(3-2*mix)
        return a-(mix*face+(1-mix)*back)
    center,grips=split_surface(surface,lambda p:boundary(p)+.23)
    seam,palms=split_surface(grips,lambda p:boundary(p)-.26)
    for name,part,mat in [('Translucent_center_housing',center,smoke),('Grip_parting_line',seam,gap),('Wrapped_palm_grips',palms,sleeve)]:
        v,n,f=part;b.mesh(name,v,f,mat,root,n)
    def top_button(name,x,y,r,tag):
        base=depth(x,y);top=base+2.4
        group=b.node(name,root)
        b.disc(name+'_collar',x,y,[(r+.58,r+.58,base-1.7),(r+.55,r+.55,base+.15),(r+.25,r+.25,base+.4)],recess,group,32)
        b.disc(name+'_rigid_cap',x,y,[(r-.1,r-.1,base-1),(r,r,base-.4),(r,r,top-.45),(r-.36,r-.36,top)],key,group,32)
        glyph(b,name+'_legend',tag,x,y,top+.03,r*.46,.55 if r>4 else .40,legend,group)
    for name,x,y in [('X',41.8,37),('Y',33.1,27.4),('A',51.1,27.4),('B',41.8,17.6)]:top_button('Face_'+name,x,y,5,name)
    top_button('Minus',-18.6,34.6,3.45,'Minus');top_button('Plus',18.6,34.6,3.45,'Plus')
    top_button('Home',13.4,23.2,3.7,'Home')
    x,y=-13.7,23.3;z=depth(x,y);outline=[(x+a,y+d) for a,d in rounded_rect(6.3,6.1,.9)]
    b.prism('Capture_key',outline,z-1.1,z+1.35,key,root,.3)
    glyph(b,'Capture_outline','Capture',x,y,z+1.39,1.75,.38,legend,root)
    for tag,xx,yy,r in [('L',-41.3,22.8,9.45),('R',22.9,-1.1,9.45)]:
        z=depth(xx,yy);group=b.node('Analog_'+tag,root)
        b.disc(tag+'_movable_socket',xx,yy,[(r+2.4,r+2.4,z-2),(r+2.3,r+2.3,z+.3),(r+1.4,r+1.4,z+1.1)],recess,group,36)
        b.disc(tag+'_pivot_dome',xx,yy,[(r+1.35,r+1.35,z-.4),(r+.8,r+.8,z+1.6),(r-.8,r-.8,z+3.25),(r-3.1,r-3.1,z+4.4)],ring,group,36)
        b.disc(tag+'_stick_shaft',xx,yy,[(4.9,4.9,z+2),(4.6,4.6,z+3.7),(4.55,4.55,z+7.1)],side,group,28)
        b.disc(tag+'_thumb_cap',xx,yy,[(4.9,4.9,z+6.1),(r-.65,r-.65,z+7.4),(r,r,z+8.05),(r-.23,r-.23,z+9.0),(r-1.0,r-1.0,z+9.72),(r-1.8,r-1.8,z+9.8),(r-2.6,r-2.6,z+9.43)],rubber,group,40)
    x,y=-27.4,-.25;z=depth(x,y)+1.35
    path=[(-3.6,10.3),(3.6,10.3),(4.1,9.8),(4.1,4.1),(9.8,4.1),(10.3,3.6),(10.3,-3.6),(9.8,-4.1),(4.1,-4.1),(4.1,-9.8),(3.6,-10.3),(-3.6,-10.3),(-4.1,-9.8),(-4.1,-4.1),(-9.8,-4.1),(-10.3,-3.6),(-10.3,3.6),(-9.8,4.1),(-4.1,4.1),(-4.1,9.8)]
    path.reverse()
    for label,f,low,high,mat in [('Dpad_socket',1.075,z-3.0,z-.80,recess),('Dpad_cross',1,z-2.85,z+1.20,key)]:
        b.prism(label,[(x+u*f,y+v*f) for u,v in path],low,high,mat,root,.40)
    for i in range(4):
        a=math.pi*i/2;co=math.cos(a);si=math.sin(a)
        pts=[(x+co*u-si*v,y+si*u+co*v,z+1.24) for u,v in [(-1.10,6.0),(1.10,6.0),(0,7.4)]]
        b.mesh('Dpad_direction_'+str(i),pts,[(0,1,2)],brand,root)
    def upper_patch(name,x,z,outline,mat,height=.48):
        def one(u,v):
            xx,zz=x+u,z-v
            y=shoulder_y(xx,zz)
            return (xx,(y if y is not None else 40)+height,zz)
        # Tile broad panels across the hump rather than spanning its curvature with a fan.
        loops=[[one(a*s,d*s) for a,d in outline] for s in (.02,.24,.48,.72,1)]
        verts=[p for ring_ in loops for p in ring_];faces=[];n=len(outline)
        for k in range(len(loops)-1):
            for i in range(n):
                a=k*n+i;c=k*n+(i+1)%n;faces.extend([(a,a+n,c+n),(a,c+n,c)])
        b.mesh(name,verts,faces,mat,root)
    upper_patch('Upper_USB_bridge',0,-3,rounded_rect(64,19,4.1,8),deck,.39)
    upper_patch('USB_C_port_liner',0,-3,rounded_rect(8.7,3.45,1.45),trim,.62)
    upper_patch('USB_C_recess',0,-3,rounded_rect(7.85,2.67,1.14),recess,.78)
    upper_patch('USB_C_tongue',0,-3,rounded_rect(5.8,.67,.27),side,.91)
    upper_patch('Sync_button',10.3,-3.2,circle(1.65,1.65,18),ring,1.08)
    def shoulder(name,sgn,cz,cy,width,dep,tall,mat,roll):
        # Dished, curved bumper faces wrap toward the outside corner; ZL/ZR reach back around the deck.
        # Mirror the local X dimension and reverse the contours to retain outward winding.
        outline=rounded_rect(width,dep,min(4.1,dep*.36),6);xx=sgn*48.2
        loops=[]
        for mul,hg in [(.85,-tall),(.96,-tall+1.1),(1,-1.2),(.96,0),(.84,.72)]:
            loop=[]
            for a,v in outline:
                u=a*mul;zz=v*mul
                yy=cy+hg-.24*u-.010*max(u,0)**2+roll*zz-.015*(zz**2)
                loop.append((xx+sgn*u,yy,cz-zz))
            loops.append(loop if sgn>0 else list(reversed(loop)))
        b.rings(name,loops,mat,root)
    for sg,tag in [(-1,'L'),(1,'R')]:
        shoulder('Bumper_'+tag,sg,5.9,49.2,25.5,11.1,6,side,.11)
        shoulder('Trigger_Z'+tag,sg,-12,46.5,26.2,16.6,9.45,key,-.32)
    # Independent subtle switch mark, conforming to the crown of the smoke housing.
    def face_at(xx,yy):return depth(xx,yy)
    def front_world(u,v):
        x=u;y=25.9+v;return x,y,face_at(x,y)+.13
    strokes(b,'Switch_emblem_left',[([(-.8,-4),(-2.6,-4),(-4.3,-2.7),(-4.3,2.5),(-2.9,4.2),(-.8,4.2),(-.8,-4)],False)],.48,brand,root,front_world)
    strokes(b,'Switch_emblem_right',[([(1,-4),(2.9,-4),(4.3,-2.5),(4.3,2.6),(3.2,4.2),(1,4.2),(1,-4)],False)],.68,brand,root,front_world)
    for x,y,r in [(-2.6,27.5,.83),(2.65,24.3,.91)]:
        z=depth(x,y);b.disc('Emblem_dot_'+str(x),x,y,[(r,r,z+.1),(r,r,z+.24)],brand,root,12)
    # On the back the wrap meets a continuous smoke center, with the restrained molded maker's mark.
    def back_world(u,v):
        z=-exterior(lambda s:field(u,v,-s),48,-35);return u,v,z-.11
    strokes(b,'Rear_wordmark_cartouche',[(rounded_rect(18,3.6,1.8),True)],.28,brand,root,back_world)
    for i in range(4):
        yy=-12.95
        zz=-5.1
        # Four small LED windows sit on the underside of the lower central bridge.
        x=-6+i*4
        loop=[(x+a,yy+v,zz-.3) for a,v in rounded_rect(1.45,1.0,.25)]
        b.rings('Player_LED_'+str(i+1),[loop,[(a,d-.33,e-.4) for a,d,e in loop]],led if i==0 else gap,root)
