'use strict'
// 星眸 · 桃心脉冲。画布横向 490 × 192，除眼睛与嘴以外的像素保持纯黑。
// 修改新表情时可以只改 face()，保留帧序、尺寸与导出方向。
const fs=require('node:fs'), path=require('node:path')
const art=require(fs.existsSync(path.join(__dirname,'eye-motion.cjs'))?'./eye-motion.cjs':'../faces/eye-motion.cjs')
const {surface,gaze,states,png,grid}=art
const coral=0xff588d, peach=0xffb9a0, milky=0xfff7df, cherry=0x86244a, plum=0x340f35
function face(state,n) {
  if(!states.includes(state)||!Number.isInteger(n)||n<0||n>7) throw Error('invalid frame')
  const canvas=surface(),{dot,oval,poly,line,curve}=canvas
  const {a,b,look,blink,lift,happy,stop,listen,think,work}=gaze(state,n)
  // 每个眼形都围绕同一个中心。思考时抬起一边，开心时瞳孔变成桃心。
  for (const sign of [-1,1]){
    const x=245+sign*83+look*.2, y=88+lift+(think?sign*7:0)
    const r=listen?38:34, h=blink*(listen?48:work?32:43)
    if(stop){
      const d=sign*(1.5*a)
      line([[x-25,y-10+d],[x-5,y+3],[x+9,y-2],[x+21,y+12-d]],12,coral)
      continue
    }
    oval(x,y,r,h,peach)
    if(h<8)continue
    oval(x,y+h*.08,r-2,h*.92,coral)
    const px=x+look*.5-sign*2, py=y-(think?6:2)
    oval(px,py,r*.72,h*.76,plum)
    if(happy){
      const R=10+1.6*a, cy=py-6
      for(const s of [-1,1])dot(px+s*.88*R,cy,R,peach)
      poly([[px-1.69*R,cy+.53*R],[px,cy+2.22*R],[px+1.69*R,cy+.53*R],[px,cy-.21*R]],peach)
      oval(px-11,cy-5,4,3,milky)
    }else{
      oval(px,py+h*.45,r*.48,h*.24,cherry)
      oval(px-8,py-h*.29,7.5,h*.21,milky)
      dot(px+10,py+h*.27,3.8,milky)
      if(work){
        const height=y-h*.57+1.5*sign*b
        poly([[x-40,y-40],[x+40,y-40],[x+40,height-sign*10],[x-40,height+sign*10]],0)
      }
    }
  }
  const x=245+look*.33+a*1.4, y=115+lift*.5+1.5*b
  if(stop)curve(x,y+3,16,-8,7,peach)
  else if(think)curve(x,y,13,3+a,6,peach,-3)
  else if(work||happy||listen){
    const r=work?14+3*a:happy?22:10,h=work?9+4*a:happy?16+2*b:11+a
    oval(x,y,r,h,peach)
    oval(x,y,r-4,h-4,plum)
    if(happy||work&&h>9)oval(x,y+h*.42,r*.52,h*.26,coral)
  }else curve(x,y,17,10+a,7,peach)
  return canvas.finish()
}
if(require.main===module){
  const [target,s,k]=process.argv.slice(2)
  if(target==='--upright')process.stdout.write(face(s,Number(k)))
  else if(target==='--sheet')process.stdout.write(grid(['peach'],2,0,(_,st,n)=>face(st,n)))
  else{
    if(!target)throw Error('Expected new frame directory')
    fs.mkdirSync(target)
    for(const state of states)for(let n=0;n<8;n++)
      fs.writeFileSync(path.join(target,state+'-'+n+'.png'),png(face(state,n),490,192,true),{flag:'wx'})
  }
}
module.exports={face}
