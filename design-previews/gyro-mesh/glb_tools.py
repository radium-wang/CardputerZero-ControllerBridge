"""Small glTF 2.0 mesh writer. Build in millimetres, export right-handed metres."""
import json
import math
import struct
from pathlib import Path

def circle(rx,ry=None,n=32):
    ry=rx if ry is None else ry
    return [(rx*math.cos(i*2*math.pi/n),ry*math.sin(i*2*math.pi/n)) for i in range(n)]

def rounded_rect(w,h,r=1,n=5):
    r=min(r,w/2,h/2)
    result=[]
    for x,y,start in [(w/2-r,h/2-r,0),(-w/2+r,h/2-r,90),(-w/2+r,-h/2+r,180),(w/2-r,-h/2+r,270)]:
        for i in range(n+1):
            a=math.radians(start+90*i/n)
            p=(x+r*math.cos(a),y+r*math.sin(a))
            if not result or math.dist(p,result[-1])>1e-7:result.append(p)
    if math.dist(result[-1],result[0])<1e-7:result.pop()
    return result

def unit(v):
    n=math.sqrt(sum(c*c for c in v));return tuple(t/n for t in v) if n else (0,0,1)

def vertex_normals(vertices,triangles):
    sums=[[0.,0.,0.] for _ in vertices]
    for i,j,k in triangles:
        a,b,c=vertices[i],vertices[j],vertices[k]
        ex,ey,ez=[b[n]-a[n] for n in range(3)];fx,fy,fz=[c[n]-a[n] for n in range(3)]
        normal=(ey*fz-ez*fy,ez*fx-ex*fz,ex*fy-ey*fx)
        for idx in (i,j,k):
            for n in range(3):sums[idx][n]+=normal[n]
    return [unit(v) for v in sums]

def linear(ch):
    t=ch/255;return t/12.92 if t<=.04045 else ((t+.055)/1.055)**2.4

class Scene:
    def __init__(self,name):
        self.name=name;self.nodes=[];self.roots=[];self.meshes=[];self.materials=[];self.buffer=bytearray();self.views=[];self.accessors=[];self.credits={}
    def node(self,name,parent=None):
        i=len(self.nodes);self.nodes.append({'name':name})
        if parent is None:self.roots.append(i)
        else:self.nodes[parent].setdefault('children',[]).append(i)
        return i
    def material(self,name,rgb,roughness=.65,metallic=0):
        if isinstance(rgb,str):rgb=int(rgb.strip('#'),16)
        factors=[round(linear((rgb>>n)&255),6) for n in (16,8,0)]+[1]
        self.materials.append({'name':name,'pbrMetallicRoughness':{'baseColorFactor':factors,'roughnessFactor':roughness,'metallicFactor':metallic}})
        return len(self.materials)-1
    def _access(self,data,ctype,count,shape,target,bounds=None):
        while len(self.buffer)%4:self.buffer.append(0)
        offset=len(self.buffer);self.buffer.extend(data)
        view=len(self.views);self.views.append({'buffer':0,'byteOffset':offset,'byteLength':len(data),'target':target})
        obj={'bufferView':view,'componentType':ctype,'count':count,'type':shape}
        if bounds:obj.update(min=bounds[0],max=bounds[1])
        self.accessors.append(obj);return len(self.accessors)-1
    def mesh(self,name,vertices,triangles,material,parent=None,normals=None):
        vertices=[tuple(float(v) for v in p) for p in vertices]
        triangles=[tuple(int(i) for i in f) for f in triangles if len(set(f))==3]
        if not vertices or not triangles:raise ValueError('Empty mesh '+name)
        if normals is None:normals=vertex_normals(vertices,triangles)
        points=[tuple(float(c)/1000 for c in p) for p in vertices]
        pos=self._access(b''.join(struct.pack('<3f',*p) for p in points),5126,len(points),'VEC3',34962,([min(p[k] for p in points) for k in range(3)],[max(p[k] for p in points) for k in range(3)]))
        normal=self._access(b''.join(struct.pack('<3f',*unit(n)) for n in normals),5126,len(points),'VEC3',34962)
        small=len(points)<=65535;format='<3H' if small else '<3I'
        idx=self._access(b''.join(struct.pack(format,*f) for f in triangles),5123 if small else 5125,len(triangles)*3,'SCALAR',34963)
        item=self.node(name,parent);self.nodes[item]['mesh']=len(self.meshes)
        self.meshes.append({'name':name,'primitives':[{'attributes':{'POSITION':pos,'NORMAL':normal},'indices':idx,'material':material,'mode':4}]})
        return item
    def rings(self,name,loops,material,parent=None,cap=True):
        n=len(loops[0]);verts=[p for loop in loops for p in loop];faces=[]
        for k in range(len(loops)-1):
            if len(loops[k+1])!=n:raise ValueError(name+' has incompatible contour lengths')
            for i in range(n):
                a=k*n+i;b=k*n+(i+1)%n;faces.extend(((a,b,b+n),(a,b+n,a+n)))
        if cap:
            for k,front in [(0,False),(len(loops)-1,True)]:
                center=len(verts);verts.append(tuple(sum(p[j] for p in loops[k])/n for j in range(3)))
                for i in range(n):
                    a=k*n+i;b=k*n+(i+1)%n;faces.append((center,a,b) if front else (center,b,a))
        return self.mesh(name,verts,faces,material,parent)
    def prism(self,name,outline_xy,z0,z1,material,parent=None,bevel=.3):
        cx=sum(x for x,y in outline_xy)/len(outline_xy);cy=sum(y for x,y in outline_xy)/len(outline_xy)
        w=max(max(abs(x-cx),abs(y-cy)) for x,y in outline_xy)
        e=min(bevel,(z1-z0)/3,w/3)
        levels=[(z0,1-e/w),(z0+e,1),(z1-e,1),(z1,1-e/w)] if e>0 else [(z0,1),(z1,1)]
        return self.rings(name,[[(cx+(x-cx)*s,cy+(y-cy)*s,z) for x,y in outline_xy] for z,s in levels],material,parent)
    def disc(self,name,cx,cy,sections,material,parent=None,sides=24):
        loops=[[(cx+x,cy+y,z) for x,y in circle(rx,ry,sides)] for rx,ry,z in sections]
        return self.rings(name,loops,material,parent)
    def write(self,path):
        while len(self.buffer)%4:self.buffer.append(0)
        asset={'version':'2.0','generator':'CardputerZero controller mesh builder'}
        if self.credits:asset['extras']=self.credits
        doc={'asset':asset,'scene':0,'scenes':[{'name':self.name,'nodes':self.roots}], 'nodes':self.nodes,'meshes':self.meshes,'materials':self.materials,'bufferViews':self.views,'accessors':self.accessors,'buffers':[{'byteLength':len(self.buffer)}]}
        js=json.dumps(doc,separators=(',',':')).encode();js+=b' '*((-len(js))%4)
        total=28+len(js)+len(self.buffer)
        Path(path).write_bytes(struct.pack('<4sII',b'glTF',2,total)+struct.pack('<I4s',len(js),b'JSON')+js+struct.pack('<I4s',len(self.buffer),b'BIN\0')+self.buffer)

def blend(a,b,t):return tuple(x+t*(y-x) for x,y in zip(a,b))

def split_surface(part,field):
    """Clip across triangle interiors; preserve interpolated curved normals along the material boundary."""
    vertices,normals,faces=part
    buckets=[([],[],[],{}),([],[],[],{})]
    def add(k,p):
        v,n,fs,lookup=buckets[k];key=tuple(round(i,5) for i in (*p[0],*p[1]))
        if key not in lookup:lookup[key]=len(v);v.append(p[0]);n.append(unit(p[1]))
        return lookup[key]
    for f in faces:
        original=[(vertices[i],normals[i],field(vertices[i])) for i in f]
        for side in range(2):
            polygon=[]
            for i,a in enumerate(original):
                b=original[(i+1)%3];inside=a[2]>=0 if side else a[2]<0;other=b[2]>=0 if side else b[2]<0
                if inside:polygon.append(a)
                if inside!=other:
                    t=a[2]/(a[2]-b[2]);polygon.append((blend(a[0],b[0],t),blend(a[1],b[1],t),0))
            ids=[add(side,p) for p in polygon]
            for j in range(1,len(ids)-1):
                if len({ids[0],ids[j],ids[j+1]})==3:buckets[side][2].append([ids[0],ids[j],ids[j+1]])
    return [(v,n,f) for v,n,f,_ in buckets]
