'use strict';
const fs=require('node:fs');
const path=require('node:path');
const {open,render}=require('./mesh-preview.js');
const output=process.argv[2];
if(!output)throw Error('Pass a temporary output directory for the raw images');
const selected=process.argv.slice(3);
for(const name of (selected.length?selected:['ds5','edge','joycon','pro'])){
  const bytes=fs.readFileSync(path.join(__dirname,name+'.glb'));
  const model=open(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength));
  const [x,y,z]=model.center, [w,h,d]=model.size;
  const targets=model.parts.filter(p=>/button[_ .-]*circle|circle[_ .-]*(cap|button)|button[_ .-]*a$|face[_ .-]*(circle|a)$|^right[_ .-]*a[_ .-]*cap$/i.test(p.name));
  let focus=[x+w*.34,y+h*.19,z+d*.32];
  if(targets.length){
    const coords=targets[0].positions;
    const bounds=[Infinity,Infinity,Infinity],ends=[-Infinity,-Infinity,-Infinity];
    for(let k=0;k<coords.length;k++){const j=k%3;bounds[j]=Math.min(bounds[j],coords[k]);ends[j]=Math.max(ends[j],coords[k]);}
    focus=bounds.map((v,i)=>(v+ends[i])/2);
  }
  const views={front:{},oblique:{yaw:38,pitch:14},side:{yaw:90},back:{yaw:180},caps:{yaw:68,pitch:8,cropPoint:focus,zoom:2.5}};
  for(const [view,params] of Object.entries(views)){
    const pixels=render(model,800,470,params);
    fs.writeFileSync(path.join(output,name+'-'+view+'.rgba'),pixels);
  }
  if(name==='ds5'){
    const file=fs.openSync(path.join(output,'orbit.rgba'),'w');
    try{
      for(let frame=0;frame<72;frame++){
        const yaw=52*Math.sin(frame*2*Math.PI/72);
        fs.writeSync(file,render(model,640,360,{yaw,pitch:10}));
      }
    }finally{fs.closeSync(file);}
  }
}
