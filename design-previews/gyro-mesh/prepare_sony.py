"""Optional upstream reduction. Accept the pinned source GLB; the normal build is offline."""
import argparse
import gzip
import hashlib
import json
import struct
from pathlib import Path
import numpy as np
import fast_simplification

PIN='e55e172f3a6704769818954970fda2d29038a31f85ba7358a36d0549df4f9d30'
HERE=Path(__file__).resolve().parent
# Names and triangle budgets of genuinely separate parts in the pinned community model.
PARTS={
    0:('Rear_shell',4400),1:('Speaker_recess',26),2:('USB_socket',42),
    6:('Front_shell_L',2300),7:('Front_shell_R',2200),8:('Touchpad',680),
    10:('PS_mount',44),11:('Mute_mount',24),22:('Central_face',3550),
    23:('Stick_R_socket',135),24:('Stick_L_socket',135),
    25:('Stick_L',290),26:('Stick_R',290),27:('Headset_jack',80),
    38:('USB_tongue',32),39:('USB_surround',55),40:('PS_red',102),41:('PS_blue',70),42:('PS_gold',70),
    43:('Touchpad_seam',200),44:('Player_lights',50),45:('Mute',65),46:('Options',70),47:('Create',70),
    57:('L2',235),58:('R2',235),59:('L1',170),60:('R1',170),61:('PS_base',55),
}
for idx in range(13,22):PARTS[idx]=('Speaker_hole_'+str(idx-12),20)
for idx,tag in [(68,'Up'),(71,'Right'),(74,'Down'),(77,'Left')]:
    PARTS[idx]=('Dpad_'+tag+'_top',90);PARTS[idx+1]=('Dpad_'+tag+'_body',60)

def read_glb(path):
    data=path.read_bytes()
    if hashlib.sha256(data).hexdigest()!=PIN:raise ValueError('Unexpected upstream GLB hash')
    n=struct.unpack_from('<I',data,12)[0]
    return json.loads(data[20:20+n]),data[28+n:]

def read_accessor(doc,buf,idx):
    a=doc['accessors'][idx];bv=doc['bufferViews'][a['bufferView']]
    count=a['count'];components={'SCALAR':1,'VEC3':3}[a['type']]
    dtype={5123:'<u2',5125:'<u4',5126:'<f4'}[a['componentType']]
    base=bv.get('byteOffset',0)+a.get('byteOffset',0)
    stride=bv.get('byteStride',np.dtype(dtype).itemsize*components)
    return np.ndarray((count,components),dtype=dtype,buffer=buf,offset=base,strides=(stride,np.dtype(dtype).itemsize)).copy()

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('source',type=Path);parser.add_argument('--output',type=Path,default=HERE/'sony-base.json.gz');args=parser.parse_args()
    doc,buf=read_glb(args.source);parts={}
    for i,(name,budget) in PARTS.items():
        prim=doc['meshes'][i]['primitives'][0];att=prim['attributes']
        src=read_accessor(doc,buf,att['POSITION'])*30.40
        norm=read_accessor(doc,buf,att['NORMAL'])
        faces=read_accessor(doc,buf,prim['indices']).reshape(-1,3)
        pos,idx=np.unique(np.round(src,5),axis=0,return_inverse=True)
        f=np.ascontiguousarray(idx[faces],dtype=np.int32);p=np.ascontiguousarray(pos,dtype=np.float64)
        if len(f)>budget:p,f=fast_simplification.simplify(p,f,target_count=budget)
        # Interpolate original vertex normals around the reduced point. Prefer samples on the
        # same outward face where thick shells fold back very close to their own inner wall.
        smooth=np.zeros_like(p);ev1=p[f[:,1]]-p[f[:,0]];ev2=p[f[:,2]]-p[f[:,0]]
        cross=np.cross(ev1,ev2)
        for c in range(3):np.add.at(smooth,f[:,c],cross)
        smooth/=np.maximum(np.linalg.norm(smooth,axis=1,keepdims=True),1e-9)
        transferred=[]
        for j in range(0,len(p),64):
            delta=p[j:j+64,None,:]-src[None,:,:];dist=np.einsum('ijk,ijk->ij',delta,delta)
            nearest=np.argpartition(dist,7,axis=1)[:,:8]
            near_n=norm[nearest];squared=np.take_along_axis(dist,nearest,axis=1)
            weight=np.maximum(0.001,np.einsum('ijk,ik->ij',near_n,smooth[j:j+64]))**2/(squared+.08)
            averaged=np.einsum('ij,ijk->ik',weight,near_n)
            averaged/=np.maximum(np.linalg.norm(averaged,axis=1,keepdims=True),1e-9)
            transferred.extend(averaged)
        parts[name]={'v':np.rint(p*100).astype(int).tolist(),'n':np.rint(np.asarray(transferred)*127).astype(int).tolist(),'f':f.astype(int).tolist()}
    data=json.dumps(parts,separators=(',',':')).encode()
    args.output.write_bytes(gzip.compress(data,compresslevel=9,mtime=0))
if __name__=='__main__':main()
