"""30th Anniversary Sony pads, derived exterior tooling and original rigid cap legends / Edge hardware."""
import gzip
import json
import math
from pathlib import Path
from glb_tools import circle,rounded_rect,unit,split_surface
from markings import glyph

HERE=Path(__file__).resolve().parent
def curve(points,t):
    if t<=points[0][0]:return points[0][1]
    for (x,a),(y,b) in zip(points,points[1:]):
        if t<=y:return a+(b-a)*(t-x)/(y-x)
    return points[-1][1]

def load_parts():
    raw=json.loads(gzip.decompress((HERE/'sony-base.json.gz').read_bytes()))
    return {k:([(x/100,y/100,z/100) for x,y,z in p['v']],[unit(v) for v in p['n']],p['f']) for k,p in raw.items()}

def z_at(part,x,y,back=True):
    pts,_,faces=part;hit=None
    for i,j,k in faces:
        a,b,c=pts[i],pts[j],pts[k]
        x1,y1=b[0]-a[0],b[1]-a[1];x2,y2=c[0]-a[0],c[1]-a[1];det=x1*y2-y1*x2
        if abs(det)<1e-10:continue
        qx,qy=x-a[0],y-a[1];u=(qx*y2-qy*x2)/det;v=(x1*qy-y1*qx)/det
        if u<0 or v<0 or u+v>1:continue
        z=a[2]+u*(b[2]-a[2])+v*(c[2]-a[2])
        hit=z if hit is None else (min if back else max)(hit,z)
    return hit

def build_sony(b,edge=False):
    root=b.node('DualSense_Edge' if edge else 'DualSense')
    b.credits={'model':'PS5 Controller by Taohid Animation','license':'CC BY 4.0','source':'https://sketchfab.com/3d-models/ps5-controller-b7bb9c5102a04cb0b1966c6d02bad7d6','licenseURL':'https://creativecommons.org/licenses/by/4.0/','adaptation':'SafaElmali/dualsense-studio named components; CardputerZero reduced meshes, anniversary materials, legends and Edge equipment'}
    palette={
        'shell':('#b6b5bc',.50,0),'deck':('#51555e',.38 if edge else .61,0),'rubber':('#41454d',.83,0),
        'dark':('#2c3038',.60,0),'shade':('#1f252d',.7,0),'seam':('#6d737c',.64,0),'silver':('#9da1a9',.39,.25),
        'mark':('#9296a0',.62,0),'edgeInsert':('#9ea0a8',.81,0),'edgeRear':('#575e6d',.46,0),
        'green':('#6ad1b4',.47,0),'pink':('#e5a1c5',.47,0),'blue':('#7aafe2',.47,0),'red':('#e17280',.47,0),
        'logoRed':('#e74c50',.46,0),'logoGold':('#ecc046',.46,0),'logoBlue':('#448abe',.46,0),
    }
    mats={k:b.material(k,*v) for k,v in palette.items()}
    parts=load_parts();rear=parts['Rear_shell']
    def put(name,part,ink,parent=root):
        v,n,f=part
        if f:b.mesh(name,v,f,mats[ink],parent,n)
    for name,part in parts.items():
        if name=='Rear_shell' and edge:
            arch=lambda p:min(curve([(0,22),(16,22),(27,21.5),(34,19),(39,15),(44,8),(47,-1),(52,-16),(59,-33),(65,-50)],abs(p[0]))-p[1],6-p[2])
            upper,lower=split_surface(part,arch)
            def insert(p):
                x,y,z=p;a=abs(x)
                centre=curve([(-52,64),(-38,59),(-22,54),(-8,49),(4,45),(7,44)],y)
                radius=curve([(-52,0),(-40,2.4),(-20,4.7),(-8,5.3),(4,2.6),(7,0)],y)
                return min(radius-abs(a-centre),6.8-y,5-z)
            dark,grip=split_surface(lower,insert)
            put('Rear_upper_shell',upper,'shell');put('Rear_module_cover',dark,'edgeRear');put('Textured_inner_grips',grip,'edgeInsert')
            continue
        if name.startswith(('Rear_shell','Front_shell')):ink='shell'
        elif name=='Central_face':ink='deck'
        elif name=='Touchpad':ink='deck' if edge else 'shell'
        elif name in ('Stick_L','Stick_R'):ink='rubber'
        elif name in ('PS_red','PS_blue','PS_gold'):ink={'PS_red':'logoRed','PS_blue':'logoBlue','PS_gold':'logoGold'}[name]
        elif name=='Touchpad_seam':ink='seam'
        elif name=='Player_lights':ink='mark'
        elif name in ('Create','Options','Mute'):ink='silver'
        elif name.endswith('top'):ink='rubber'
        elif name.startswith('Speaker') or name in ('USB_socket','Headset_jack'):ink='shade'
        else:ink='dark'
        put(name,part,ink)
    for tag,x,y,top,col in [('Triangle',49.85,33.9,25.75,'green'),('Square',38.2,22.1,26.1,'pink'),('Cross',49.85,10.3,25.35,'blue'),('Circle',61.6,22.1,25.5,'red')]:
        group=b.node('Face_'+tag,root)
        b.disc(tag+'_collar',x,y,[(5.32,5.32,top-4.6),(5.32,5.32,top-2.7),(5.19,5.19,top-2.5)],mats['shade'],group,32)
        b.disc(tag+'_cap',x,y,[(4.87,4.87,top-4),(5.0,5.0,top-3.6),(5.0,5.0,top-.42),(4.66,4.66,top)],mats['rubber'],group,32)
        glyph(b,tag+'_printed_symbol',tag,x,y,top+.028,2.63,.61,mats[col],group)
    # Independent markings centered on the directional cap, inside its physical perimeter.
    for name,aa in [('Up',0),('Right',-90),('Down',180),('Left',90)]:
        cap=parts['Dpad_'+name+'_top'];vs=cap[0]
        x=sum((min(q[0] for q in vs),max(q[0] for q in vs)))/2
        y=sum((min(q[1] for q in vs),max(q[1] for q in vs)))/2
        C,S=math.cos(math.radians(aa)),math.sin(math.radians(aa))
        points=[(x+C*a-S*d,y+S*a+C*d) for a,d in [(-1.45,-.65),(1.45,-.65),(0,1.25)]]
        p=[(a,d,(z_at(cap,a,d,False) or 24.6)+.08) for a,d in points];b.mesh('Arrow_'+name,p,[(0,1,2)],mats['mark'],root)
    if not edge:return
    def mounted(name,x,y,loop,heights,ink):
        # Rear pieces follow the tangent at their mounting point. Each cap remains one rigid solid.
        surface=lambda a,d:z_at(rear,a,d,True)
        z=surface(x,y)
        if z is None:raise ValueError('Mount outside rear shell: '+name)
        gx=((surface(x+1,y) or z)-(surface(x-1,y) or z))/2
        gy=((surface(x,y+1) or z)-(surface(x,y-1) or z))/2
        rings=[[(x+a*s,y+d*s,z+gx*a*s+gy*d*s-h) for a,d in reversed(loop)] for s,h in heights]
        return b.rings(name,rings,mats[ink],root)
    for sign,tag in [(-1,'L'),(1,'R')]:
        # The Fn extension projects from its own removable thumbstick module below the lower edge.
        x=sign*25.3
        fn=[(x+a,-16.2+d) for a,d in rounded_rect(12.4,6.6,2.3)]
        b.prism('Fn_'+tag,fn,8,13,mats['dark'],root,.8)
        b.prism('Fn_'+tag+'_face',[(x+a,-16.4+d) for a,d in rounded_rect(9.2,3.7,1.3)],12.65,13.22,mats['rubber'],root,.2)
        # Mount on the actual sampled rear casing, not on a front-aligned plane.
        x=sign*25.2;y=2.0
        mounted('Rear_socket_'+tag,x,y,circle(4.15,3.7),[(1,-.45),(1,.55),(.87,.8)],'shade')
        tip=[(-4.5,7.2),(-2.3,8.2),(.4,7.6),(2.8,4.4),(4.8,.5),(5.4,-3.5),(4.4,-6.4),(2.7,-7.3),(.2,-6.2),(-2.5,-1.1),(-4.6,4.0)]
        if sign>0:tip=[(-a,d) for a,d in reversed(tip)]
        # Orient the paddle outline CCW before converting into the rear's coordinate system.
        if sum(tip[i][0]*tip[(i+1)%len(tip)][1]-tip[(i+1)%len(tip)][0]*tip[i][1] for i in range(len(tip)))<0:tip.reverse()
        mounted('Back_paddle_'+tag,x,y,tip,[(.68,1.0),(.90,1.9),(1,3.4),(.89,4.0)],'silver')
        x=sign*30.8;y=31.4
        mounted('Trigger_stop_slot_'+tag,x,y,rounded_rect(3.8,12.2,1.8),[(1,-.2),(1,.6)],'shade')
        mounted('Trigger_stop_slider_'+tag,x,y+2.2,rounded_rect(2.75,5.2,1.15),[(1,.4),(1,1.25),(.86,1.6)],'rubber')
    mounted('Module_release',0,-9,rounded_rect(8,2.8,1.25),[(1,-.2),(1,.55),(.82,.85)],'dark')
