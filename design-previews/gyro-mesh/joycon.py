"""Original Switch Joy-Con. Dimensions and coordinates are millimetres."""
import math

from glb_tools import circle, rounded_rect


def _outline(start, curves):
    """Sample the silhouette as cubic arcs, keeping straight edges straight."""
    points = [start]
    for p1, p2, end, count in curves:
        origin = points[-1]
        for i in range(1, count + 1):
            s = i / count
            t = 1 - s
            points.append(tuple(t**3 * origin[k] + 3*t*t*s*p1[k] +
                                3*t*s*s*p2[k] + s**3*end[k] for k in range(2)))
    return points[:-1]


def _inset(points, distance):
    result = []
    for i, (x, y) in enumerate(points):
        px, py = points[i-1]
        nx, ny = points[(i+1) % len(points)]
        a, b = math.hypot(x-px, y-py), math.hypot(nx-x, ny-y)
        ax, ay = (py-y)/a, (x-px)/a
        bx, by = (y-ny)/b, (nx-x)/b
        f = distance / max(.15, 1 + ax*bx + ay*by)
        result.append((x + f*(ax + bx), y + f*(ay + by)))
    return result


def _cap_indices(cap):
    """Triangulate non-convex outlines (notably the crescent shoulder buttons)."""
    normal = [sum(p[(i+1)%3]*q[(i+2)%3]-p[(i+2)%3]*q[(i+1)%3]
                  for p,q in zip(cap,cap[1:]+cap[:1])) for i in range(3)]
    drop=max(range(3),key=lambda i:abs(normal[i]))
    uv=[(p[(drop+1)%3], p[(drop+2)%3]) for p in cap]
    sign=1 if normal[drop]>0 else -1

    def area(i,j,k):
        a,c,d=uv[i],uv[j],uv[k]
        return sign*((c[0]-a[0])*(d[1]-a[1])-(c[1]-a[1])*(d[0]-a[0]))

    indices=list(range(len(cap)))
    if all(area(indices[i-1],i,indices[(i+1)%len(cap)])>=-1e-8 for i in indices):
        return None
    faces=[]
    while len(indices)>3:
        for slot,j in enumerate(indices):
            i,k=indices[slot-1],indices[(slot+1)%len(indices)]
            if area(i,j,k)<1e-9:
                continue
            if any(a not in (i,j,k) and min(area(i,j,a),area(j,k,a),area(k,i,a))>=-1e-8
                   for a in indices):
                continue
            faces.append((i,j,k))
            indices.pop(slot)
            break
        else:
            raise ValueError('Invalid Joy-Con cap outline')
    faces.append(tuple(indices))
    return faces


def _loft_mesh(loops):
    """Closed loft with planar cap normals separate from the side's normals."""
    n = len(loops[0])
    vertices = [v for ring in loops for v in ring]
    faces = []
    for k in range(len(loops)-1):
        for j in range(n):
            i, h = k*n + j, k*n + (j+1) % n
            faces.extend(((i, h, h+n), (i, h+n, i+n)))
    for cap, front in ((loops[0], False), (loops[-1], True)):
        first = len(vertices)
        vertices.extend(cap)
        triangles = _cap_indices(cap)
        if triangles is None:
            center=len(vertices)
            vertices.append(tuple(sum(p[k] for p in cap)/n for k in range(3)))
            triangles=[(center-first,j,(j+1)%n) for j in range(n)]
        for i,j,k in triangles:
            face = (first+i, first+j, first+k)
            faces.append(face if front else face[::-1])
    return vertices, faces


def _solid(b, name, loops, material, parent):
    vertices, faces = _loft_mesh(loops)
    b.mesh(name, vertices, faces, material, parent)


def _append_loft(vertices, faces, sections):
    points, triangles = _loft_mesh(sections)
    offset = len(vertices)
    vertices.extend(points)
    faces.extend(tuple(offset + i for i in tri) for tri in triangles)


# Left-hand outline: the right edge seats against the rail. The other edge rolls
# around both outer corners, with the original's slightly longer bottom radius.
BODY = _outline((11.4, 50.25), [
    ((7.4,50.6),(1.2,50.65),(-3.6,50.0),6),
    ((-11.4,48.7),(-17.0,43.1),(-17.78,35.5),11),
    ((-17.94,33),(-17.95,31),(-17.95,27),4),
    ((-17.95,9),(-17.95,-14),(-17.95,-30.8),1),
    ((-17.95,-42.0),(-12.0,-49.85),(-1.45,-50.8),13),
    ((2,-51.0),(9,-51.0),(11.85,-50.65),6),
    ((14.6,-50.5),(15.8,-49.2),(15.8,-46.9),6),
    ((15.8,-23),(15.8,23),(15.8,46.6),1),
    ((15.8,48.8),(14.1,50.1),(11.4,50.25),6),
])


def build_joycon(b):
    black = b.material('Graphite keycaps', '#30353a', .64)
    rubber = b.material('Thumb pad rubber', '#34383c', .84)
    rim_rubber = b.material('Thumb pad ridge', '#45484a', .78)
    gap = b.material('Moulded button sockets', '#172027', .68)
    shoulder = b.material('Shoulder keys', '#2c3236', .56)
    rail = b.material('Rail channel', '#343a3d', .46, .20)
    rail_edge = b.material('Rail slide lips', '#51575b', .42, .37)
    lettering = b.material('Light button legends', '#cad1d1', .72)
    dark_ink = b.material('Inset dark markings', '#1b2024', .70)
    legend = b.material('Direction marks', '#93999b', .67)
    ir = b.material('Infrared window', '#211b23', .19)
    unlit = b.material('Unlit player indicators', '#385342', .45)
    metal = b.material('Fasteners', '#494e50', .38, .45)

    for side, sign, front_color, rear_color, seam_color in (
        ('L', 1, '#12bbed', '#0eb1dd', '#0f829e'),
        ('R', -1, '#ff514d', '#ef4846', '#b63337'),
    ):
        root = b.node('JoyCon_' + side)
        name = 'JC' + side + '_'
        shell = b.material(side+' front polymer', front_color, .60)
        back = b.material(side+' rear polymer', rear_color, .59)
        seam = b.material(side+' shell joint', seam_color, .72)
        cx = -38 * sign

        def loft(label, outline, levels, material):
            rings = []
            for z, inset in levels:
                p = _inset(outline, inset) if inset else outline
                p = p if sign == 1 else p[::-1]
                rings.append([(cx+sign*x, y, z) for x,y in p])
            _solid(b, name+label, rings, material, root)

        def placed(label, origin, u, v, n, shape, levels, material):
            # u × v = n. The section can face the front, back, bottom or rail.
            rings = []
            for z, scale in levels:
                rings.append([tuple(origin[k] + scale*(x*u[k]+y*v[k]) + z*n[k]
                                    for k in range(3)) for x,y in shape])
            _solid(b, name+label, rings, material, root)

        def face(label, x, y, shape, levels, mat):
            placed(label, (cx+sign*x,y,0), (1,0,0),(0,1,0),(0,0,1), shape,levels,mat)

        def rear(label, x, y, shape, levels, mat):
            placed(label, (cx+sign*x,y,0), (1,0,0),(0,-1,0),(0,0,-1), shape,levels,mat)

        def inner(label,y,z,shape,levels,mat):
            placed(label, (cx,y,z),(0,1,0),(0,0,sign),(sign,0,0),shape,levels,mat)

        def disc(label, x, y, levels, mat, sides=28):
            face(label,x,y,circle(1,n=sides),levels,mat)

        def strokes(label, x, y, segments, width, z, mat):
            vertices,faces=[],[]
            for a,c in segments:
                dx,dy=c[0]-a[0],c[1]-a[1]
                length=math.hypot(dx,dy)
                ux,uy=dx/length,dy/length
                shape=[(s*ux-t*uy+a[0]+dx/2, s*uy+t*ux+a[1]+dy/2)
                       for s,t in rounded_rect(length+width,width,width*.49,2)]
                sections=[[(cx+sign*x+s,y+t,level) for s,t in shape] for level in (z,z+.055)]
                _append_loft(vertices,faces,sections)
            b.mesh(name+label,vertices,faces,mat,root)

        loft('Rear_shell',BODY,[(-7.2,2.35),(-7.0,1.65),(-6.4,.88),
                               (-5.45,.35),(-4.0,.08),(-.32,0)],back)
        loft('Shell_joint',BODY,[(-.34,.09),(.02,.09)],seam)
        rings=[]
        for z,inset in [(-.015,0),(4.1,0),(5.35,.21),(6.12,.70),(6.57,1.36),(6.70,2.1)]:
            ring=[]
            for x,y in _inset(BODY,inset):
                # The raised bumper occupies the upper outside corner. The
                # front half-shell terminates along the inner edge of that arc.
                blend=min(1,max(0,(y-33)/7))*min(1,max(0,(4.2-x)/4.0))
                ring.append((cx+sign*(x+(max(0,-x)/16)*.65*blend), y-1.45*blend,z))
            rings.append(ring if sign==1 else ring[::-1])
        _solid(b,name+'Front_shell',rings,shell,root)

        # Narrow L/R bumper follows the outer top curve. ZL/ZR has a deep
        # scalloped rear pad, tapering into the shell toward its lower end.
        upper = _outline((-16.7,34.8),[
            ((-15.7,41.7),(-8.8,47.6),(-1.5,48.4),10),
            ((.4,48.5),(2.4,48.4),(3.65,48.45),3),
            ((3.8,49.4),(3.8,50.45),(3.2,50.9),4),
            ((-1.7,51.1),(-8.9,50.2),(-13.2,46.65),9),
            ((-16.5,43.8),(-17.75,39.4),(-17.6,35.5),9),
            ((-17.6,35.15),(-17.15,34.95),(-16.7,34.8),3),
        ])
        loft('Shoulder_'+side,upper,[(-3.1,.28),(-2.7,0),(3.15,0),(3.8,.24)],shoulder)
        trigger=_outline((-15.1,34.4),[
            ((-14.2,36.5),(-11.0,39.3),(-8.6,40.6),7),
            ((-5.5,42.5),(-1.2,43.7),(3.4,43.9),7),
            ((4.95,44.0),(5.7,46.7),(5.25,48.7),5),
            ((1.1,50.45),(-6.3,49.9),(-11.1,47.1),9),
            ((-15.6,44.4),(-17.6,39.5),(-17.2,35.1),9),
            ((-17.0,34.4),(-15.6,33.95),(-15.1,34.4),4),
        ])
        # Use centroid scaling for the back crown to avoid intersecting offsets
        # at the tapered ends of the long trigger.
        rings=[]
        for z,s,xoff,yoff in [(-15.2,.53,-.2,.85),(-15.0,.68,-.2,.7),
                                (-14.15,.87,-.1,.5),(-12,.98,0,.25),
                                (-8,1,0,0),(-3.1,.95,0,0)]:
            p=trigger if sign==1 else trigger[::-1]
            rings.append([(cx+sign*(-5.8+(x+5.8)*s+xoff),43+(y-43)*s+yoff,z) for x,y in p])
        _solid(b,name+'Trigger_Z'+side,rings,shoulder,root)

        # Inner-side feature dimensions are expressed in the rail plane (Y,Z).
        inner('Rail_base',0,0,rounded_rect(95.8,9.1,2.1),
              [(14.2,.97),(14.5,1),(16.85,1),(17.12,.985)],rail)
        for suffix,z in [('front',3.52),('back',-3.52)]:
            inner('Slide_lip_'+suffix,-.45,z,rounded_rect(91.7,1.60,.76),
                  [(16.70,.99),(17.75,1),(17.95,.985)],rail_edge)
        for y,label in [(22,'SL' if side=='L' else 'SR'),(-22,'SR' if side=='L' else 'SL')]:
            inner(label+'_socket',y,-.03,rounded_rect(11.7,4.1,1.65),
                  [(16.95,1),(17.34,1)],gap)
            inner(label,y,-.03,rounded_rect(10.25,2.87,1.08),
                  [(17.22,.94),(17.45,1),(17.91,.94)],shell)
            rail_letters={'S':[[(.47,.62),(-.25,.62),(-.48,.42),(-.48,.20),
                                (-.29,.03),(.27,-.02),(.46,-.19),(.46,-.40),
                                (.24,-.62),(-.43,-.62)]],
                          'L':[[(-.40,.62),(-.40,-.62),(.46,-.62)]],
                          'R':[[(-.41,-.62),(-.41,.62),(.23,.62),(.46,.40),
                                (.46,.15),(.25,-.02),(-.37,-.02)],[(.05,-.02),(.47,-.62)]]}
            vertices,faces=[],[]
            for j,letter in enumerate(label):
                for path in rail_letters[letter]:
                    for (a,c),(d,e) in zip(path,path[1:]):
                        dx,dy=d-a,e-c
                        mag=math.hypot(dx,dy)
                        nx,ny=-dy/mag*.083,dx/mag*.083
                        shift=(j-.5)*1.38
                        seg=[(a-nx+shift,c-ny),(d-nx+shift,e-ny),
                             (d+nx+shift,e+ny),(a+nx+shift,c+ny)]
                        sections=[[(cx+sign*level,y+s,-.03+sign*t) for s,t in seg]
                                  for level in (17.905,17.93)]
                        _append_loft(vertices,faces,sections)
            b.mesh(name+label+'_legend',vertices,faces,seam,root)
        for i,y in enumerate([-4.8,-1.6,1.6,4.8]):
            inner('Player_LED_'+str(i+1),y,0,rounded_rect(1.45,1.0,.23,3),
                  [(17.04,1),(17.17,1)],unlit)
        inner('Sync_recess',10.3,0,circle(1.73,n=20),[(16.98,1),(17.18,1)],gap)
        inner('Sync_key',10.3,0,circle(1.12,n=20),[(17.16,1),(17.30,.90)],black)
        for y in (-39.5,37.5):
            inner('Rail_fastener_'+('upper' if y>0 else 'lower'),y,0,circle(1,n=12),
                  [(17.03,1.38),(17.17,1.32),(17.18,.95)],black)

        stick_x, stick_y = -.85, 21.8 if side=='L' else -8.4
        disc('Analog_socket',stick_x,stick_y,[(6.50,7.95),(6.72,8.15),(7.0,7.64),(7.05,6.79)],gap,40)
        disc('Analog_gimbal',stick_x,stick_y,[(6.94,6.35),(7.7,5.85),(8.5,4.86),(9.1,3.0)],black,36)
        disc('Analog_shaft',stick_x,stick_y,[(8.85,2.9),(10.65,2.8)],gap)
        # Make one upper skin. Its rim rises above the subtly concave pad.
        disc('Thumb_cap',stick_x,stick_y,[(10.46,3.3),(10.65,5.65),(11.02,6.78),
             (11.62,7.38),(12.3,7.55),(12.9,7.24),(13.16,6.97),(13.2,6.63),
             (13.15,6.37),(13.02,6.19),(12.91,5.85),(12.85,4.9),(12.78,3.4),
             (12.74,1.55)],rubber,48)
        # Very shallow moulded line follows the outside of the rubber dish.
        vertices=[]
        faces=[]
        for i in range(48):
            theta=math.tau*i/48
            for j in range(8):
                phi=math.tau*j/8
                radius=6.27+.32*math.cos(phi)
                vertices.append((cx+sign*stick_x+radius*math.cos(theta),
                                 stick_y+radius*math.sin(theta),13.02+.10*math.sin(phi)))
                a=i*8+j
                c=((i+1)%48)*8+j
                d=((i+1)%48)*8+(j+1)%8
                e=i*8+(j+1)%8
                faces.extend(((a,c,d),(a,d,e)))
        b.mesh(name+'Thumb_pad_ridge',vertices,faces,rim_rubber,root)

        diamond_y=-8.5 if side=='L' else 21.55
        caps = [('Up',0,6.8),('Left',-6.8,0),('Right',6.8,0),('Down',0,-6.8)] if side=='L' else [
                ('X',0,6.8),('Y',-6.8,0),('A',6.8,0),('B',0,-6.8)]
        # dx is already in world coordinates so right-side glyphs read normally.
        for button,dx,dy in caps:
            x,y=-.85+sign*dx,diamond_y+dy
            disc(button+'_socket',x,y,[(6.48,3.70),(6.73,3.76),(6.83,3.52)],gap)
            disc(button+'_button',x,y,[(6.67,3.30),(7.90,3.22),(8.27,3.02),(8.41,2.74)],black)
            if side=='L':
                theta=math.atan2(-dx,dy)
                points=[(-1.02,-.72),(1.02,-.72),(0,1.06)]
                arrow=[(a*math.cos(theta)-c*math.sin(theta),a*math.sin(theta)+c*math.cos(theta)) for a,c in points]
                face(button+'_arrow',x,y,arrow,[(8.408,1),(8.46,1)],legend)
            else:
                paths={
                  'X':[[(-.90,1.20),(.90,-1.20)],[(.90,1.20),(-.90,-1.20)]],
                  'Y':[[(-.95,1.20),(0,.00),(.93,1.20)],[(0,.00),(0,-1.20)]],
                  'A':[[(-1.02,-1.20),(0,1.20),(1.02,-1.20)],[(-.58,-.20),(.59,-.20)]],
                  'B':[[(-.72,-1.20),(-.72,1.20),(.33,1.20),(.82,.91),(.82,.48),
                        (.47,.12),(-.62,.11)],[(.38,.11),(.90,-.26),(.90,-.80),
                        (.48,-1.20),(-.70,-1.20)]]}
                lines=[(a,c) for path in paths[button] for a,c in zip(path,path[1:])]
                strokes(button+'_legend',x,y,lines,.28,8.415,lettering)

        # Actual plus and minus keys have their own cutout, rather than a
        # front decal on a circular button. The two plus bars intersect.
        for label,w,h in [('horizontal',6.45,2.05)]+([('vertical',2.05,6.45)] if side=='R' else []):
            face('Menu_'+label+'_bezel',9.70,40.18,rounded_rect(w+.60,h+.58,.56),
                 [(6.52,1),(6.8,1)],gap)
            face('Menu_'+label,9.70,40.18,rounded_rect(w,h,.43),
                 [(6.66,.98),(7.75,1),(8.01,.94)],black)
        button_x,button_y=8.0,-29.1
        if side=='L':
            face('Capture_socket',button_x,button_y,rounded_rect(7.45,7.45,1.38),
                 [(6.53,1),(6.76,1)],gap)
            face('Capture_key',button_x,button_y,rounded_rect(6.52,6.52,1.0),
                 [(6.68,1),(7.45,1),(7.58,.94)],black)
            disc('Capture_mark',button_x,button_y,[(7.56,2.15),(7.62,2.15)],dark_ink)
            disc('Capture_mark_center',button_x,button_y,[(7.60,1.79),(7.64,1.79)],black)
        else:
            disc('Home_socket',button_x,button_y,[(6.50,4.02),(6.77,4.10),(6.87,3.83)],gap)
            disc('Home_translucent_ring',button_x,button_y,[(6.82,3.80),(7.25,3.75),(7.32,3.57)],legend)
            disc('Home_key',button_x,button_y,[(7.18,3.12),(7.49,3.11),(7.57,2.88)],black)
            house=[[(-1.45,-.02),(0,1.19),(1.45,-.02)],[(-1.00,.15),(-1.00,-1),(1.00,-1),(1.00,.15)]]
            strokes('Home_symbol',button_x,button_y,[(a,c) for path in house for a,c in zip(path,path[1:])],
                    .24,7.57,legend)

        rear('Release_well',10.65,39.5,circle(1,n=28),[(6.95,3.33),(7.36,3.25)],gap)
        rear('Release_button',10.65,39.5,circle(1,n=28),
             [(7.19,2.83),(7.85,2.78),(8.12,2.49)],black)
        for i,(x,y) in enumerate([(-11.4,31.2),(10.65,45.2),(-9.65,-40.0),(11.1,-44.0)]):
            rear('Rear_screw_well_'+str(i+1),x,y,circle(1,n=16),[(6.83,1.65),(7.225,1.56)],gap)
            rear('Rear_screw_'+str(i+1),x,y,circle(1,n=16),[(7.20,1.12),(7.24,1.08)],metal)
            for j in range(3):
                a=math.radians(j*120)
                line=[(s*math.cos(a)-t*math.sin(a),s*math.sin(a)+t*math.cos(a)) for s,t in
                      [(-.07,-.13),(.73,-.13),(.73,.13),(-.07,.13)]]
                rear('Screw_'+str(i+1)+'_slot_'+str(j+1),x,y,line,[(7.23,1),(7.255,1)],dark_ink)
        if side=='R':
            # Only the right original Joy-Con has the IR motion camera.
            # Its cover follows the curved lower toe rather than sticking out
            # beyond the controller's measured length.
            def toe_y(x):
                # Intersect a vertical line with the lowest silhouette edge.
                return min(y1+(y2-y1)*(x-x1)/(x2-x1)
                           for (x1,y1),(x2,y2) in zip(BODY,BODY[1:]+BODY[:1])
                           if min(x1,x2)<=x<=max(x1,x2) and abs(x2-x1)>1e-8)

            for label,shrink,delta,mat in [('IR_bezel',1,-.08,gap),('IR_window',.90,-.14,ir)]:
                rings=[]
                # Each transverse section follows the curved toe independently.
                # A single flat polygon here disappears inside the toe.
                for i in range(35):
                    x=9.60*math.sin(-math.pi/2+math.pi*i/34)
                    d=max(0,abs(x)-(9.60-1.55))
                    z=(3.025-1.55+math.sqrt(max(0,1.55**2-d*d)))*shrink
                    y=toe_y(3.65-x*shrink)+delta
                    xx=cx-3.65+x*shrink
                    rings.append([(xx,y,-z-.08),(xx,y+1.30,-z-.08),
                                  (xx,y+1.30,z-.08),(xx,y,z-.08)])
                _solid(b,name+label,rings,mat,root)
