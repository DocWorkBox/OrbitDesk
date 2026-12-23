'use strict'
// Generate a silent 2x2 animation from original procedural frames, in call order.
const {frame,states,skins}=require('./eye-motion.cjs')
const fs=require('node:fs')
const {spawn}=require('node:child_process')
const {once}=require('node:events')
const files=require('node:path')
const times=[[1240,125,610,155,100,90,95,320],[260,165,220,180,290,160,190,240],
 [120,115,115,115,120,115,115,115],[510,165,155,210,420,175,140,170],
 [155,130,125,160,180,250,380,580],[620,140,225,160,640,130,250,180]]
async function main(){
  const out=process.argv[2]
  if(!out || fs.existsSync(out))throw new Error('supply a new .gif or .mp4 output file')
  const gif=out.endsWith('.gif')
  const rate=gif?20:40
  const filters=gif?['-filter_complex','[0:v]split[x][y];[x]palettegen=stats_mode=diff:reserve_transparent=1[p];[y][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle','-loop','0']:['-c:v','libx264','-crf','14','-preset','fast','-pix_fmt','yuv420p','-movflags','faststart']
  const proc=spawn('ffmpeg',['-v','error','-n','-f','rawvideo','-pix_fmt','rgb24','-s','984x388','-r',String(rate),'-i','-','-an',...filters,out],{windowsHide:true,stdio:['pipe','ignore','inherit']})
  const end=once(proc,'exit')
  let tick=0,ms=0
  for(const state of [0,3,1,2,2,4,5])for(let n=0;n<8;n++){
    const canvas=Buffer.alloc(984*388*3,22)
    for(const [i,[id]] of skins.slice(-4).entries()){
      const pixels=frame(id,states[state],n)
      for(let y=0;y<192;y++)pixels.copy(canvas,((Math.floor(i/2)*196+y)*984+i%2*494)*3,1470*y,1470*(y+1))
    }
    ms+=times[state][n]
    while(tick<Math.round(ms*rate/1000)){
      if(!proc.stdin.write(canvas))await once(proc.stdin,'drain')
      ++tick
    }
  }
  proc.stdin.end()
  if((await end)[0])throw Error('video encoder failed')
  console.log(files.basename(out),tick,rate)
}
main().catch(e=>{console.error(e);process.exitCode=1})
