/* Perspective inspection renderer for the project's opaque, indexed glTF models.
   The same depth-tested geometry draws the review images and the draggable preview. */
(() => {
  'use strict';
  const identity = [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1];
  function multiply(a, b) {
    const out = new Array(16).fill(0);
    for (let col=0; col<4; col++) for (let row=0; row<4; row++)
      for (let k=0; k<4; k++) out[col*4+row] += a[k*4+row]*b[col*4+k];
    return out;
  }
  function local(node) {
    if (node.matrix) return node.matrix;
    const [x,y,z,w]=node.rotation || [0,0,0,1], [a,b,c]=node.scale || [1,1,1];
    return [(1-2*y*y-2*z*z)*a,(2*x*y+2*z*w)*a,(2*x*z-2*y*w)*a,0,
      (2*x*y-2*z*w)*b,(1-2*x*x-2*z*z)*b,(2*y*z+2*x*w)*b,0,
      (2*x*z+2*y*w)*c,(2*y*z-2*x*w)*c,(1-2*x*x-2*y*y)*c,0,...(node.translation || [0,0,0]),1];
  }
  function normalMatrix(m) {
    const [a,b,c,,d,e,f,,g,h,i]=m;
    const cofactor=[e*i-f*h, f*g-d*i, d*h-e*g, c*h-b*i, a*i-c*g, b*g-a*h, b*f-c*e, c*d-a*f, a*e-b*d];
    const det=a*cofactor[0]+b*cofactor[1]+c*cofactor[2];
    return cofactor.map(n=>n/(det || 1));
  }
  function open(buffer) {
    const file=new DataView(buffer);
    if (file.getUint32(0,true)!==0x46546c67 || file.getUint32(4,true)!==2) throw Error('需要 glTF 2.0 二进制模型');
    const jsonSize=file.getUint32(12,true);
    const doc=JSON.parse(new TextDecoder().decode(new Uint8Array(buffer,20,jsonSize)));
    const binary=28+jsonSize;
    function read(index) {
      const a=doc.accessors[index], view=doc.bufferViews[a.bufferView];
      const dim={SCALAR:1,VEC3:3}[a.type], kind={5126:Float32Array,5125:Uint32Array,5123:Uint16Array,5121:Uint8Array}[a.componentType];
      if (!dim || !kind || a.sparse || (view.byteStride && view.byteStride!==dim*kind.BYTES_PER_ELEMENT))
        throw Error('不支持的模型数据布局');
      return new kind(buffer,binary+(view.byteOffset||0)+(a.byteOffset||0),a.count*dim);
    }
    const parts=[], min=[Infinity,Infinity,Infinity], max=[-Infinity,-Infinity,-Infinity];
    function visit(index,parent,group) {
      const node=doc.nodes[index], world=multiply(parent,local(node)), name=node.name||'';
      if (/JoyCon[_ -][LR]$/i.test(name)) group=name;
      for (const primitive of doc.meshes?.[node.mesh]?.primitives || []) {
        const points=read(primitive.attributes.POSITION), normals=read(primitive.attributes.NORMAL);
        const positions=new Float32Array(points.length), directions=new Float32Array(points.length);
        const nm=normalMatrix(world);
        for(let j=0;j<points.length;j+=3) {
          const x=points[j], y=points[j+1], z=points[j+2];
          const nx=normals[j], ny=normals[j+1], nz=normals[j+2];
          for(let c=0;c<3;c++) {
            const p=world[c]*x+world[4+c]*y+world[8+c]*z+world[12+c];
            positions[j+c]=p; min[c]=Math.min(min[c],p);max[c]=Math.max(max[c],p);
            directions[j+c]=nm[c]*nx+nm[3+c]*ny+nm[6+c]*nz;
          }
          const d=Math.hypot(directions[j],directions[j+1],directions[j+2])||1;
          for(let c=0;c<3;c++)directions[j+c]/=d;
        }
        const material=doc.materials?.[primitive.material];
        parts.push({name,group,positions,directions,indices:read(primitive.indices),
          color:(material?.pbrMetallicRoughness?.baseColorFactor||[.5,.5,.5,1]).slice(0,3)});
      }
      for(const child of node.children||[]) visit(child,world,group);
    }
    for (const index of doc.scenes[doc.scene||0].nodes) visit(index,identity,'');
    if(!parts.length)throw Error('模型没有表面');
    return modelFromParts(parts);
  }
  function modelFromParts(parts){
    const min=[Infinity,Infinity,Infinity],max=[-Infinity,-Infinity,-Infinity];
    for(const part of parts)for(let j=0;j<part.positions.length;j++){
      const axis=j%3,p=part.positions[j];min[axis]=Math.min(min[axis],p);max[axis]=Math.max(max[axis],p);
    }
    const shell=parts.filter(part=>/shell|chassis|polymer|enclosure|center_housing|palm_grips/i.test(part.name));
    const coreMin=[Infinity,Infinity,Infinity],coreMax=[-Infinity,-Infinity,-Infinity];
    for(const part of shell)for(let j=0;j<part.positions.length;j++){
      const axis=j%3,p=part.positions[j];coreMin[axis]=Math.min(coreMin[axis],p);coreMax[axis]=Math.max(coreMax[axis],p);
    }
    const center=shell.length?coreMin.map((v,i)=>(v+coreMax[i])/2):min.map((v,i)=>(v+max[i])/2);
    return {parts,center,size:min.map((v,i)=>max[i]-v)};
  }
  const toByte=new Uint8Array(4096);
  for(let i=0;i<toByte.length;i++){
    const c=i/(toByte.length-1);toByte[i]=Math.round(255*(c<=.0031308?12.92*c:1.055*c**(1/2.4)-.055));
  }
  function render(model, width, height, options={}) {
    const {yaw=0,pitch=0,zoom=1,group,quaternion,device=false}=options;
    if(group){
      model.groups??=new Map();
      if(!model.groups.has(group)){
        const chosen=model.parts.filter(p=>p.group===group);
        if(!chosen.length)throw Error('模型缺少 '+group);
        model.groups.set(group,modelFromParts(chosen));
      }
      model=model.groups.get(group);
    }
    const center=model.center;
    // The camera targets the housing midpoint. Distance and lens stay fixed during the orbit.
    const distance=Math.max(...model.size)*2.0;
    let focal=distance*zoom*Math.min(width/model.size[0],height/model.size[1])*(device?.93:.70);
    const ry=yaw*Math.PI/180, rx=pitch*Math.PI/180;
    const sy=Math.sin(ry),cy=Math.cos(ry),sx=Math.sin(rx),cx=Math.cos(rx);
    let r00=cy,r01=0,r02=-sy,r10=-sx*sy,r11=cx,r12=-sx*cy,r20=cx*sy,r21=sx,r22=cx*cy;
    if(quaternion){
      const {x,y,z,w}=quaternion;
      r00=1-2*(y*y+z*z);r01=2*(x*y-z*w);r02=2*(x*z+y*w);
      r10=2*(x*y+z*w);r11=1-2*(x*x+z*z);r12=2*(y*z-x*w);
      r20=2*(x*z-y*w);r21=2*(y*z+x*w);r22=1-2*(x*x+y*y);
    }
    if(device){
      // Keep the neutral pose large. For tall rotated silhouettes only, contain the
      // result around the same optical center so neither handle enters the footer.
      let extentX=0,extentY=0;
      for(const part of model.parts)for(let j=0;j<part.positions.length;j+=3){
        const x=part.positions[j]-center[0],y=part.positions[j+1]-center[1],z=part.positions[j+2]-center[2];
        const inv=1/(distance-r20*x-r21*y-r22*z);
        extentX=Math.max(extentX,Math.abs((r00*x+r01*y+r02*z)*inv));
        extentY=Math.max(extentY,Math.abs((r10*x+r11*y+r12*z)*inv));
      }
      focal=Math.min(focal,(width/2-2)/extentX,(height/2-2)/extentY);
    }
    let screenX=width*.5,screenY=height*.5;
    if(options.cropPoint){
      // This is a crop of the same perspective view, never a second orbit pivot.
      const [x,y,z]=options.cropPoint.map((v,i)=>v-center[i]);
      const factor=focal/(distance-r20*x-r21*y-r22*z);
      screenX-=(r00*x+r01*y+r02*z)*factor;screenY+=(r10*x+r11*y+r12*z)*factor;
    }
    const buffer=new Uint8ClampedArray(width*height*4);
    const depth=new Float32Array(width*height);depth.fill(-Infinity);
    for(const part of model.parts){
      const {positions,directions,indices,color}=part;
      const projected=new Float32Array(positions.length), shade=new Float32Array(positions.length/3);
      for(let j=0;j<positions.length;j+=3) {
        const x=positions[j]-center[0], y=positions[j+1]-center[1], z=positions[j+2]-center[2];
        const invDepth=1/(distance-r20*x-r21*y-r22*z);
        projected[j]=screenX+(r00*x+r01*y+r02*z)*focal*invDepth;
        projected[j+1]=screenY-(r10*x+r11*y+r12*z)*focal*invDepth;
        projected[j+2]=invDepth;
        const u=directions[j],v=directions[j+1],w=directions[j+2];
        const nx=r00*u+r01*v+r02*w,ny=r10*u+r11*v+r12*w,nz=r20*u+r21*v+r22*w;
        // Broad softbox plus a restrained right rim keeps black shoulder buttons legible.
        shade[j/3]=invDepth*(.45+.57*Math.max(0,-.41*nx+.58*ny+.70*nz)+.12*Math.max(0,.85*nx+.42*ny-.31*nz));
      }
      const ramps=color.map(c=>Uint8Array.from({length:257},(_,i)=>toByte[Math.min(4095,Math.round(c*i/200*4095))]));
      for(let k=0;k<indices.length;k+=3){
        const ia=indices[k],ib=indices[k+1],ic=indices[k+2],a=ia*3,b=ib*3,c=ic*3;
        const ax=projected[a],ay=projected[a+1],bx=projected[b],by=projected[b+1],cx2=projected[c],cy2=projected[c+1];
        const det=(bx-ax)*(cy2-ay)-(by-ay)*(cx2-ax);
        if(Math.abs(det)<.00001)continue;
        const x0=Math.max(0,Math.ceil(Math.min(ax,bx,cx2)-.5)),x1=Math.min(width-1,Math.floor(Math.max(ax,bx,cx2)-.5));
        const y0=Math.max(0,Math.ceil(Math.min(ay,by,cy2)-.5)),y1=Math.min(height-1,Math.floor(Math.max(ay,by,cy2)-.5));
        const du=(cy2-ay)/det,dv=(ay-by)/det;
        for(let y=y0;y<=y1;y++){
          let u=((x0+.5-ax)*(cy2-ay)-(y+.5-ay)*(cx2-ax))/det;
          let v=((bx-ax)*(y+.5-ay)-(by-ay)*(x0+.5-ax))/det;
          for(let x=x0;x<=x1;x++,u+=du,v+=dv){
            const w=1-u-v;
            if(w<0 || u<0 || v<0)continue;
            const p=y*width+x,z=w*projected[a+2]+u*projected[b+2]+v*projected[c+2];
            if(z<depth[p])continue;
            depth[p]=z;
            const light=Math.min(256,Math.max(0,Math.round((w*shade[ia]+u*shade[ib]+v*shade[ic])*200/z)));
            buffer[p*4]=ramps[0][light]; buffer[p*4+1]=ramps[1][light]; buffer[p*4+2]=ramps[2][light]; buffer[p*4+3]=255;
          }
        }
      }
    }
    return buffer;
  }
  const api={open,render,modelFromParts};
  if(typeof module!=='undefined' && module.exports)module.exports=api;
  else globalThis.ControllerMesh=api;
})();
