// Original vector-style eye artwork. Coordinates are in the landscape view.
const { PNG } = require('pngjs')
const fs = require('node:fs')
const root = 'src/common/'
fs.mkdirSync(root + 'frames', {recursive: true})
const names = ['idle','thinking','working','waiting','done','interrupted']
const W=490, H=192
const cyan = [65,241,255], mint = [81,255,191], honey = [255,186,61]
const coral = [255,103,112], ice = [220,255,255], blue = [18,137,187]
const D=Math.hypot, pi=Math.PI, S=Math.sin, C=Math.cos
const panel = new PNG({width: W*2, height: H*3})
let canvas
function canvasOf(w,h) {
  const png=new PNG({width:w,height:h})
  for(let i=3;i<png.data.length;i+=4)png.data[i]=255
  return png
}
function ink(cx,cy,rx,ry,sdf,color,light=1) {
  const {width:w,height:h,data}=canvas
  const pad=light?14:1
  const x2=Math.min(w,Math.ceil(cx+rx+pad)),y2=Math.min(h,Math.ceil(cy+ry+pad))
  for(let y=Math.max(0,Math.floor(cy-ry-pad));y<y2;y++){
    for(let x=Math.max(0,Math.floor(cx-rx-pad));x<x2;x++){
      let v=sdf(x+.5-cx,y+.5-cy)
      if(v>pad)continue
      let a=Math.max(0,Math.min(1,.5-v))
      let glow=light && v>0 ? .25*Math.pow((14-v)/14,3) : 0
      let p=4*(x+w*y)
      for(let k=0;k<3;k++){
        let c=color[k]
        // A narrow, pale rim on the upper edge of illuminated shapes.
        if(light&&v<0&&y<cy)c+=Math.max(0,1+v/4)*(255-c)*.58
        data[p+k]=Math.min(255,Math.round(data[p+k]*(1-a)+c*(a+glow)))
      }
    }
  }
}
function ball(x,y,r,c,l=1) {ink(x,y,r,r,(u,v)=>D(u,v)-r,c,l)}
function rod(x,y,X,Y,r,c,l=1) {
  let dx=X-x,dy=Y-y,q=dx*dx+dy*dy||1
  ink((x+X)/2,(y+Y)/2,Math.abs(dx)/2+r,Math.abs(dy)/2+r,(u,v)=>{
    let k=Math.max(-.5,Math.min(.5,(u*dx+v*dy)/q))
    return D(u-dx*k,v-dy*k)-r
  },c,l)
}
function star(x,y,r,c){
  ink(x,y,r,r,(u,v)=>.65*(Math.pow(Math.sqrt(Math.abs(u))+Math.sqrt(Math.abs(v)),2)-r),c)
}
function eye(x,y,w,h,a,side,focus=false,icon=false) {
  const r=Math.min(w*.48,h*.5),co=C(a),si=S(a)
  ink(x,y,w*.5+15,h*.5+15,(u,v)=>{
    const X=u*co+v*si,Y=-u*si+v*co
    let m=Math.abs(X)-w/2+r,n=Math.abs(Y)-h/2+r
    let d=D(Math.max(m,0),Math.max(n,0))+Math.min(Math.max(m,n),0)-r
    return focus?Math.max(d,-Y-X*side*.33-h*.21):d
  },cyan)
  if(h>48&&!icon) {
    // Paired catchlights and an iris cutout.
    const ix=x-side*3,iy=y+(focus?9:3)
    ball(ix,iy,focus?12:15,[2,44,69],0)
    ball(ix-4,iy-4,focus?4:5,ice,0)
    ball(ix+5,iy+5,2.3,[40,193,230],0)
    if(!focus)rod(x-14,y-h*.5+16,x-9,y-h*.5+12,3,ice,0)
  }
}
function arch(x,y,h,c,span=31,thickness=10) {
  ink(x,y,50,45,(u,v)=>{
    const a=2*h/(span*span),x=Math.abs(u)
    let q=span
    for(let j=0;j<7;j++){
      const dy=a*q*q-h-v,tangent=2*a*q
      q=Math.max(0,Math.min(span,q-(q-x+tangent*dy)/Math.max(.1,1+tangent*tangent+2*a*dy)))
    }
    return D(x-q,v+h-a*q*q)-thickness
  },c)
}
function draw(name,n) {
  canvas=canvasOf(W,H)
  const t=n*pi/4,s=S(t),c=C(t)
  for(const side of [-1,1]){
    const x=245+side*83
    if(name==='idle'){
      eye(x+[0,-5,-9,-3,0,0,0,0][n],91+3*s,64,[94,91,90,90,46,12,61,90][n],0,side)
      rod(x+side*45,133,x+side*55,133,3,blue)
    }
    if(name==='thinking'){
      const lift=side===1
      eye(x+12+3*s,90+(lift?-10:8)-3*s,61,lift?93:69,.09,side)
      if(lift)rod(x-3,21,x+23,23+s*5,4,cyan)
    }
    if(name==='working'){
      eye(x+8*s,90,77,83+7*c,0,side,true)
      for(let k=0;k<2;k++) {
        const X=x+side*(60+k*12)
        rod(X-3,89+5*c,X+3,81+5*c,2.5,k===0?cyan:blue)
      }
    }
    if(name==='waiting'){
      eye(x,96+4*c+side*3*s,64,96+side*7*s,-side*.14,side)
      rod(x-12,31+side*4*s,x+10,31+side*8+side*4*s,4,cyan)
    }
    if(name==='done'){
      const y=95+8*c
      arch(x,y,12+4*s,cyan)
      star(x+side*63,y-33+6*s,14+side*4*c,mint)
      star(x+side*78,y-5,6+side*3*s,ice)
      rod(x+side*36,y+25,x+side*46,y+25,4,coral)
    }
    if(name==='interrupted'){
      const y=91+6*s*side,X=x+side*4*c
      rod(X-22,y-23,X+22,y+23,10,cyan)
      rod(X-22,y+23,X+22,y-23,10,cyan)
      rod(X+side*47,y+36,X+side*52,y+43,3,blue)
    }
  }
  if(name==='idle')arch(245,124,-3,cyan,15,4)
  if(name==='thinking')for(let i=0;i<3;i++){
    let k=Math.max(0,C(t-i*pi/2))
    ball(245+17*(i-1),137-k*7,4+k*2,k>.1?ice:blue)
  }
  if(name==='working')for(let i=0;i<8;i++){
    const k=(n-i+8)%8, col=k===0?ice:(k<4?cyan:blue)
    rod(200+i*12,157,204+i*12,149,2.8,col)
  }
  if(name==='waiting'){
    const y=78-7*s
    ink(245,y,17,17,(u,v)=>Math.max(Math.abs(D(u,v)-13)-3.5,Math.min(v,-u)-.75),honey)
    rod(245,y+13,245,y+21,3.5,honey)
    ball(245,y+34,4,honey)
  }
  if(name==='done'){
    rod(231,135+6*c,241,145+6*c,5,mint)
    rod(241,145+6*c,260,124+6*c,5,mint)
  }
  if(name==='interrupted'){
    for(let i=0;i<2;i++)rod(237+i*16,116+3*c,237+i*16,136+3*c,4,coral)
  }
  return canvas
}
const save=(path,png)=>fs.writeFileSync(path,PNG.sync.write(png,{colorType:2}))
for(const [i,name] of names.entries()){
  for(let f=0;f<8;f++){
    const source=draw(name,f),out=canvasOf(H,W)
    if(f===1)PNG.bitblt(source,panel,0,0,W,H,(i%2)*W,Math.floor(i/2)*H)
    // Physical top of the portrait panel points to the viewer's left.
    for(let y=0;y<H;y++)for(let x=0;x<W;x++) {
      const a=4*(x+y*W),b=4*(H-1-y+x*H)
      out.data.writeUInt32LE(source.data.readUInt32LE(a),b)
    }
    save(root+'frames/'+name+'-'+f+'.png',out)
  }
}
save('preview.png',panel)
canvas=canvasOf(96,96)
ball(48,48,48,[6,24,41],0)
for(const side of [-1,1])eye(48+side*17,46,19,35,0,side,false,true)
rod(44,68,52,68,2,mint)
save(root+'icon.png',canvas)
