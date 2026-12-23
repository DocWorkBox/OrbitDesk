// OrbitDesk v16 • the display is the face. Zero-dependency RGB drawing engine.
// Author upright in 490 x 192. Rotate *once* on export to the 192 x 490 band.
'use strict'
const fs = require('node:fs')
const path = require('node:path')
const z = require('node:zlib')
const W=490,H=192,S=3,PI=Math.PI
const states=['idle','thinking','working','waiting','done','interrupted']
const skins=[["amber-cat","橘灯猫"],["tidal-byte","潮汐像素"],["sprout-glow","萤芽"],["neon-fault","霓虹故障"],["code-rain","数字雨"],["luma-pupil","星糖大眼"],["prompt-cursor","终端光标"]]
const cos=Math.cos,sin=Math.sin,round=Math.round
const ink=0x000000,white=0xfffefa
const blend=(a,b,t)=>[16,8,0].reduce((c,k)=>c|(round(((a>>k)&255)*(1-t)+((b>>k)&255)*t)<<k),0)
function surface(){
  const row=W*S, data=new Uint32Array(row*H*S)
  function rect(x,y,w,h,c){
    const l=Math.max(0,round(x*S)),r=Math.min(row,round((x+w)*S))
    for(let j=Math.max(0,round(y*S));j<Math.min(H*S,round((y+h)*S));j++)data.fill(c,j*row+l,j*row+r)
  }
  function oval(x,y,r,h,c){
    if(!r||!h)return
    for(let j=Math.ceil((y-h)*S-.5);j<(y+h)*S-.5;j++){
      let d=((j+.5)/S-y)/h,t=r*Math.sqrt(Math.max(0,1-d*d))
      data.fill(c,j*row+round((x-t)*S),j*row+round((x+t)*S))
    }
  }
  function dot(x,y,r,c){oval(x,y,r,r,c)}
  function poly(points,c){
    let yy=points.map(p=>p[1])
    for(let j=Math.ceil(Math.min(...yy)*S-.5);j<Math.max(...yy)*S-.5;j++){
      const y=(j+.5)/S,xs=[]
      let [a,b]=points.at(-1)
      for(const [x,h] of points){
        if((h>y)!==(b>y))xs.push(round((a+(x-a)*(y-b)/(h-b))*S))
        a=x;b=h
      }
      xs.sort((p,q)=>p-q)
      for(let k=0;k+1<xs.length;k+=2)data.fill(c,j*row+xs[k],j*row+xs[k+1])
    }
  }
  function line(points,w,c){
    let [a,b]=points[0],r=w/2
    dot(a,b,r,c)
    for(let k=1;k<points.length;k++){
      const [x,y]=points[k],s=r/(Math.hypot(x-a,y-b)||1),dx=(y-b)*s,dy=(a-x)*s
      poly([[a+dx,b+dy],[x+dx,y+dy],[x-dx,y-dy],[a-dx,b-dy]],c)
      dot(x,y,r,c);a=x;b=y
    }
  }
  function curve(x,y,r,h,w,c,tilt=0){
    line(Array.from({length:23},(_,i)=>{const t=i/11-1;return [x+r*t,y+h*(1-t*t)+tilt*t]}),w,c)
  }
  function star(x,y,r,c){
    poly(Array.from({length:8},(_,i)=>[x+cos(i*PI/4)*r*(i%2?.31:1),y+sin(i*PI/4)*r*(i%2?.31:1)]),c)
  }
  function finish(){
    const out=Buffer.alloc(W*H*3)
    for(let y=0;y<H;y++)for(let x=0;x<W;x++){
      let red=0,g=0,b=0
      for(let i=0;i<S;i++)for(let j=0;j<S;j++){
        const c=data[(y*S+i)*row+x*S+j]
        red+=c>>>16;g+=(c>>>8)&255;b+=c&255
      }
      const k=(y*W+x)*3
      out[k]=round(red/(S*S));out[k+1]=round(g/(S*S));out[k+2]=round(b/(S*S))
    }
    return out
  }
  return {rect,oval,dot,poly,line,curve,star,finish}
}

function gaze(s,n){
  const t=n*PI/4,a=sin(t),b=cos(t),bend=.5-.5*b
  const [idle,think,work,listen,happy,stop]=states.map(k=>k===s)
  // Hold a long neutral frame, look aside, blink quickly, spring back.
  const lift=idle?[0,-1,-2,-1,2,3,2,0][n]:think?-4-4*a:work?1.5*b:listen?-3*b:happy?-9*sin(n*PI/7):3*b
  const blink=idle?[1,.985,1,.88,.46,.09,.66,.98][n]:1
  const look=idle?[0,1,4,4,3,0,-1,0][n]:think?7+5*b:work?8*a:listen?3*a:0
  return {t,a,b,bend,idle,think,work,listen,happy,stop,lift,blink,look}
}

function cat(p,g){
  const {oval,dot,curve,line,poly}=p
  const {a,b,think,work,listen,happy,stop,lift,blink,look}=g
  const yellow=0xffb334,cream=0xffed9e,dark=0x311027
  for(const side of [-1,1]){
    const x=245+side*83,y=89+lift+(think?side*7:0)
    if(stop){
      for(const d of [-1,1])line([[x-20,y-d*21],[x+20,y+d*21]],14,0xff7353)
    }else if(happy){
      curve(x,y+10,31,-31-3*a,16,yellow,side*3)
      curve(x,y+8,29,-31-3*a,6,cream,side*3)
    }else{
      const h=(listen?47+2*a:work?30:41)*blink,r=listen?36:32
      oval(x,y,r,h,yellow)
      if(h<8)continue
      oval(x,y-4*blink,r-4,h*.82,cream)
      oval(x,y+3*blink,r-6,h*.72,0xff932b)
      const cx=x+look*.69-side*3,cy=y-(think?5:1)
      oval(cx,cy,listen?21:work?8:15,h*.73,dark)
      dot(cx-5,cy-10*blink,Math.min(h/4,6.5),white)
      dot(cx+6,cy+9*blink,2.9,0xffdc65)
      if(work){
        poly([[x-42,y-44],[x+42,y-44],[x+42,y-14-16*side],[x-42,y-14+16*side]],ink)
        line([[x-31,y-14+12*side],[x+31,y-14-12*side]],7,cream)
      }
    }
  }
  const y=116+lift*.7
  if(stop)curve(245,y+8,16,-9+a,6,0xff9660)
  else if(think)curve(249+2*a,y,11,3,6,cream,-3)
  else if(listen){oval(245,y+5,9,11+b,cream);oval(245,y+5,4,5+b,dark)}
  else{
    if(happy){oval(245,y+11,14,16+3*b,0xff7271);oval(245,y+16,10,7,0xffab93)}
    for(const side of [-1,1])curve(245+side*12,y,12,10+2*b,6,cream,side*-1)
  }
}

function pixels(p,g,n){
  const {a,b,think,work,listen,happy,stop,lift,look,blink}=g
  const grid=5
  const tile=(x,y,w,h,c)=>p.rect(round(x),round(y),w,h,c)
  const lime=0xc7ff5c,ice=0x89f8ff,blue=0x1fbdeb
  const glyph=(x,y,rows,c,size=grid)=>{
    const h=rows.length,w=rows[0].length
    rows.forEach((row,j)=>[...row].forEach((v,i)=>{if(v!==' ')tile(x+(i-w/2)*size,y+(j-h/2)*size,size,size,c)}))
  }
  for(const side of [-1,1]){
    const x=245+side*80+round(look/4)*4,y=90+round(lift)+(think?side*6:0)
    if(stop)glyph(x,y,['##    ##','###  ###',' ###### ','  ####  ','  ####  ',' ###### ','###  ###','##    ##'],0xff717e,7)
    else if(happy)glyph(x,y,['    ####    ','   ######   ','  ###  ###  ',' ###    ### ','###      ###','##        ##'],lime,6)
    else{
      let h=round((listen?17+a:work?10:14)*blink)*grid
      const w=(listen?12:10)*grid
      if(h<=10){tile(x-w/2,y-4,w,9,ice);continue}
      const l=x-w/2,t=y-h/2
      tile(l+10,t,w-20,h,blue)
      tile(l+5,t+5,w-10,h-10,ice)
      tile(l,t+10,w,h-20,ice)
      tile(l+10,t+5,w-20,h-10,lime)
      tile(l+5,t+10,w-10,h-20,lime)
      tile(l+10,t+5,15,Math.min(h-10,15),white)
      tile(l+w-19,t+h-17,9,9,0x50bc65)
      if(work)for(let j=0;j<5;j++)tile(l+(side<0?j*10:w-10-j*10),t-1,10,4*(j+1),ink)
    }
  }
  const y=121+round(lift*.6)
  if(happy)glyph(245,y,['##      ##','###    ###',' ######## ','  ######  ','   ####   '],ice,6)
  else if(stop)glyph(245,y,['  ####  ',' ##  ## ','##    ##'],0xff9e80,5)
  else if(work)for(let i=0;i<7;i++)tile(219+i*8,y-3,6,(i===n%7?13:7),i===n%7?white:ice)
  else if(think)glyph(250,y,['  ####','####  '],white)
  else if(listen)glyph(245,y,[' ### ','## ##','## ##','## ##',' ### '],ice)
  else glyph(245,y,['#     #','##   ##',' ##### '],white)
}

function sprout(p,g){
  const {a,b,think,work,listen,happy,stop,lift,look,blink}=g
  const {oval,dot,star,curve,line,poly}=p
  const fresh=0x85ffd1,lemon=0xe8ff89
  for(const side of [-1,1]){
    const x=245+side*81,y=90+lift+(think?side*7:0)
    if(stop){
      line([[x+side*21,y-22],[x-side*16,y],[x+side*21,y+22]],13,0xffae78)
    }else if(happy){
      curve(x,y+9,32,-25-3*a,16,fresh,side*-6)
      curve(x,y+7,28,-22-3*a,5,lemon,side*-6)
    }else{
      const r=listen?36:30,h=(work?30:listen?48+2*b:41)*blink
      oval(x,y,r,h,fresh)
      if(h<7)continue
      const cx=x+look*.51-side*2,cy=y-(think?5:1)
      oval(x,y+h*.2,r*.89,h*.76,0x17c09d)
      oval(cx,cy,r*.64,h*.74,0x053a42)
      oval(cx,cy+h*.38,r*.43,h*.25,0x0b826d)
      star(cx-6,cy-h*.23,Math.min(13+2*b,h*.54),white)
      dot(cx+9,cy+h*.33,4,lemon)
      if(work)poly([[x-33,y-36],[x+33,y-36],[x+33,y-12-16*side],[x-33,y-12+16*side]],ink)
    }
  }
  const y=116+.7*lift
  if(stop)curve(245,y,16,-7,6,0xffae78)
  else if(listen||happy){
    const r=happy?18:9,h=happy?14+2*b:11+2*a
    oval(245,y+4,r,h,fresh)
    oval(245,y+4,r-5,h-5,0x024939)
    if(happy)oval(245,y+8,9,5,lemon)
  }else curve(245+look*.4,y,think?10:17,work?1:think?4:11+b,7,lemon,think?-4:0)
}

function neon(p,g,n){
  const {think,work,listen,happy,stop,a,b,look,lift,blink}=g
  const {poly,rect,line}=p
  const acid=0xffec1d,hot=0xff247c,berry=0x931a77
  const shift=[0,0,3,0,0,7,2,0][n]*(work?1.7:1)
  for(const side of [-1,1]){
    const x=245+side*86+.6*look,y=91+lift+(think?side*10:0)
    const h=blink*(work?.7:listen?1.2:1), k=think?side*7:0
    const shape=stop?
      [[-29,-20],[-18,-25],[0,-10],[23,-30],[33,-24],[10,0],[26,22],[13,28],[-1,11],[-28,30],[-33,24],[-11,1]]:
      happy?[[-48,17],[-20,-9],[9,-32],[28,-20],[46,12],[23,3],[9,-11],[-25,13]]:
      work?[[-46,-11],[-23,-8],[-31,-15],[50,-25],[18,14],[-21,28]]:
      [[-41,-20+k],[-5,-25],[-12,-32],[43,-26-k],[26,20],[0,26],[8,17],[-45,29],[-34,4],[-47,6]]
    function layer(dx,dy,c){
      poly(shape.map(([xx,yy])=>[x+xx*(side<0?1:-1)+dx+yy*.16,y+yy*h+dy]),c)
    }
    layer(-4-shift,6,berry);layer(5+shift,3,hot)
    layer(0,0,stop?0xff5daa:acid)
    if(!happy&&!stop&&blink>.3){
      const px=x+look*.3
      poly([[px-6,y-15*h],[px+8,y-17*h],[px-2,y+11*h],[px-13,y+14*h]],ink)
      poly([[px+8,y-16*h],[px+13,y-18*h],[px+3,y+10*h],[px-2,y+11*h]],hot)
    }
    if(shift&&blink>.25){
      const j=round(y+(n===2?-11:7))
      rect(x-47,j,94,3,ink)
      rect(x+(side<0?-17:-47)+shift,j+3,66,3,hot)
      rect(x-49-shift,j-2,36+shift,2,0xfffb90)
    }
  }
  const y=121+lift*.6
  const lip=stop?[[-22,4],[-9,-7],[18,-4]]:think?[[-14,3],[17,-4]]:
     work?[[-17,0],[14,0],[20,-4]]:listen?[[-8,-6],[10,-9],[6,8],[-11,8],[-8,-6]]:
     [[-22,-6],[-7,happy?12:6],[8,happy?10:5],[22,-7-a*3]]
  for(const d of [4,0])line(lip.map(([u,v])=>[245+u+d+shift/3,y+v+d*.55]),d?7:6,d?hot:acid)
}

// Each column falls independently. Digits stay inside the moving eye silhouettes.
const digits=['111101101101111','010110010010111','111001111100111','111001111001111','101101111001001','111100111001111','111100111101111','111001010010010','111101111101111','111101111001111']
function rain(p,g,n){
  const {a,b,think,work,listen,happy,stop,blink,look,lift}=g
  const {rect,curve,line}=p
  const mint=0x62ff95
  for(const side of [-1,1]){
    const x=round(245+side*82+look*.45),y=round(92+lift+(think?7*side:0))
    if(blink<.3){rect(x-34,y,68,6,mint);continue}
    if(happy||stop){
      for(let i=-3;i<=3;i++){
        const cx=x+i*11, cy=y+(happy?(i*i*4-22):i*9)
        for(const k of stop?[cy,2*y-cy]:[cy]){
          const color=(n+3+i)%7===0?white:stop?0x42ec89:mint
          rect(cx-4,k-7,9,14,color);rect(cx-3,k+7,6,6,0x078a4c)
        }
      }
      continue
    }
    const high=(listen?51:work?32:44)*blink
    for(let col=-3;col<=3;col++){
      const seed=col+3+(side+1)*4,center=x+col*12
      const span=high*Math.sqrt(1-(col/3.85)**2)
      const top=y-span+(work?Math.max(0,-side*col*7):0)
      const head=(seed*19+n*(seed%2?6:12))%96
      const offset=(seed*13+n*(seed%3===0?4:2))%16
      for(let j=-4;j<=4;j++){
        const yy=y+16*j+offset
        if(yy-6<top-2 ||yy+6>y+span+3)continue
        const t=(head-(yy-y)+144)%96,rank=1-t/96
        let color=rank>.83?0xb9ffd0:rank>.61?0x4eff8b:rank>.32?0x13e970:0x04a551
        const glyph=digits[(seed*3+j+15+Math.floor((seed+n)/3))%(col%3?2:10)]
        for(let i=0;i<15;i++)if(glyph[i]==='1')rect(center-4+(i%3)*3,yy-6+Math.floor(i/3)*2.6,2.7,2.6,color)
      }
    }
  }
  const y=118+lift
  if(stop)curve(245,y,18,-10,5,mint)
  else if(listen){p.oval(245,y,10,11,mint);p.oval(245,y,5,6,ink)}
  else if(work){for(let i=0;i<6;i++)rect(224+7*i,y-3,5,6+i%2*2,i===n%6?white:0x41df7c)}
  else if(think)line([[231,y+2],[260,y-2]],5,mint)
  else {curve(245,y-3,20,happy?17:10,6,mint);rect(260,y-5,7,5,white)}
}

function sugar(p,g){
  const {a,b,think,work,listen,happy,stop,blink,look,lift}=g
  const {oval,dot,curve,poly,line}=p
  for(const side of [-1,1]){
    const x=245+side*77,y=88+lift+(think?side*6:0)
    if(happy){
      curve(x,y+8,39,-31-a*3,19,0x7046b0,side*5)
      curve(x,y+8,38,-31-a*3,13,0xffebe5,side*5)
      continue
    }
    if(stop){
      for(const d of [-1,1]){
        line([[x-22,y-25*d],[x+22,y+25*d]],18,0xc9457c)
        line([[x-22,y-25*d-2],[x+22,y+25*d-2]],11,0xffb8cc)
      }
      continue
    }
    const h=(listen?62:work?46:56)*blink,r=listen?54:49
    oval(x,y,r,h,0xb5acf4)
    oval(x,y-1*blink,r-1,h-1*blink,0xd7d4ff)
    oval(x,y-3*blink,r-2,h-4*blink,0xfff7f4)
    if(blink<.2)continue
    const ix=x-side*4+look*.61,iy=y-(think?7:2)*blink
    const ir=listen?39:35
    oval(ix,iy,ir+2,(ir+3)*blink,0x190d35)
    for(let k=0;k<12;k++){
      const t=k/11
      oval(ix,iy+t*ir*.25*blink,ir*(1-.23*t),ir*(1.02-.26*t)*blink,blend(0x402179,0x4bbfff,t))
    }
    for(let k=-6;k<=6;k++){
      const t=k*.19
      const R=ir*.89
      oval(ix+sin(t)*R,iy+cos(t)*R*blink,1.7,2.1*blink,0x92e8ff)
    }
    oval(ix,iy-ir*.1*blink,ir*.76,ir*.8*blink,0x100b2b)
    oval(ix-11,iy-15*blink,11.5,12*blink,white)
    oval(ix+11,iy-6*blink,5,5*blink,0xc6faff)
    oval(ix+13,iy+15*blink,3.5,3*blink,white)
    if(work){
      poly([[x-54,y-57],[x+54,y-57],[x+54,y-18-21*side],[x-54,y-18+21*side]],ink)
      line([[x-42,y-18+16*side],[x+42,y-18-16*side]],6,0xc4a5f9)
    }
  }
  const y=125+lift*.6
  if(stop)curve(245,y+5,14,-9,6,0xff93ae)
  else if(happy||listen){
    const w=listen?11:22,h=listen?13:18+a*2
    oval(245,y,w,h,0xffbfbd)
    oval(245,y,w-4,h-4,0x651c48)
    oval(245,y+h*.38,w*.63,h*.34,0xff7795)
    if(happy)curve(245,y-7,12,2,5,white)
  }else curve(245+look*.5,y-5,think?10:17,work?1:think?5:12+b,7,0xffbfd2,think?-5:0)
}

// Terminal glyphs are strokes on the OLED, no console window or border.
function terminal(p,g,n){
  const {a,b,think,work,listen,happy,stop,lift}=g
  const {poly,rect}=p
  const paper=0xddfffb, cursor=0x76ff8c, warn=0xff8278
  const y=round(92+lift),c=blend(0x30a85d,cursor,.5+.5*b)
  function seg(x,y,w,h,col){rect(round(x),round(y),w,h,col)}
  function arrow(x,y,k,col){
    poly([[x-32*k,y-37],[x-12*k,y-37],[x+33*k,y-3],[x+33*k,y+4],[x-12*k,y+37],[x-32*k,y+37],[x-32*k,y+29],[x+7*k,y],[x-32*k,y-29]],col)
  }
  if(happy||stop){
    for(const side of [-1,1]){
      const x=245+side*90
      if(happy)poly([[x-34,y+5],[x-6,y-37],[x+6,y-37],[x+34,y+5],[x+15,y+5],[x,y-19],[x-15,y+5]],cursor)
      else for(const k of [-1,1])poly([[x-34*k,y-29],[x-13*k,y-29],[x+34*k,y+29],[x+13*k,y+29]],warn)
    }
    seg(212,y+30,66,12,stop?warn:c)
  }else if(listen){
    arrow(163-round(a*3),y,1,paper);arrow(327+round(a*3),y,-1,paper)
    seg(213,y+32,64,10,c)
  }else if(work){
    for(let i=0;i<2;i++)arrow(160+i*81+round(6*a),y,1,i===Math.floor(n/2)%2?paper:cursor)
    seg(296,y+29,65,13,c)
  }else if(think){
    arrow(167,y,1,paper)
    for(let i=0;i<3;i++)seg(236+i*38,y+18-22*Math.max(0,sin(n*PI/4-i*1.3)),19,16,i===Math.floor(3*n/8)?paper:cursor)
  }else{
    arrow(180+round(4*a),y,1,paper)
    seg(252,y+25,95,15,c)
  }
}
const draw=[cat,pixels,sprout,neon,rain,sugar,terminal]
function frame(id,state,n){
  const i=skins.findIndex(([name])=>name===id)
  if(i<0||!states.includes(state)||!Number.isInteger(n)||n<0||n>=8)throw new RangeError('invalid frame')
  const p=surface()
  draw[i](p,gaze(state,n),n)
  return p.finish()
}

function uint(x){const out=Buffer.alloc(4);out.writeUInt32BE(x>>>0);return out}
function block(tag,bytes){
  const data=Buffer.concat([Buffer.from(tag),bytes])
  return Buffer.concat([uint(bytes.length),data,uint(z.crc32(data))])
}
function png(rgb,w,h,rotate=false){
  const [x,y]=rotate?[h,w]:[w,h]
  const header=Buffer.concat([uint(x),uint(y),Buffer.from([8,2,0,0,0])])
  const plain=Buffer.alloc((3*x+1)*y) // RGB8, no ancillary metadata
  for(let j=0;j<y;j++){
    const start=(3*x+1)*j+1
    if(!rotate){rgb.copy(plain,start,3*j*x,3*(j+1)*x);continue}
    for(let i=0;i<x;i++){
      const src=((h-1-i)*w+j)*3,k=start+i*3
      plain[k]=rgb[src];plain[k+1]=rgb[src+1];plain[k+2]=rgb[src+2]
    }
  }
  return Buffer.concat([Buffer.from('89504e470d0a1a0a','hex'),block('IHDR',header),block('IDAT',z.deflateSync(plain,{level:9})),block('IEND',Buffer.alloc(0))])
}
function grid(ids,cols,k=0,render=frame){
  const rows=Math.ceil(ids.length*states.length/cols)
  const dx=W+4,dy=H+4,w=cols*dx-4,h=rows*dy-4,out=Buffer.alloc(w*h*3)
  for(let i=0;i<w*h;i++){out[3*i]=21;out[3*i+1]=23;out[3*i+2]=26}
  for(const [i,id] of ids.entries())for(let j=0;j<6;j++){
    const row=ids.length===1?Math.floor(j/cols):j,col=ids.length===1?j%cols:i
    const img=render(id,states[j],k)
    for(let y=0;y<H;y++)img.copy(out,((row*dy+y)*w+col*dx)*3,3*y*W,3*(y+1)*W)
  }
  return png(out,w,h)
}
function exportArt(root,ids){
  fs.mkdirSync(root,{recursive:false})
  for(const id of ids){
    const dir=path.join(root,id,'frames')
    fs.mkdirSync(dir,{recursive:true})
    const [name,title]=skins.find(([key])=>key===id)
    fs.writeFileSync(path.join(root,id,'pack.json'),JSON.stringify({id:name,name:title,author:'OrbitDesk',schema:'orbitdesk.face.v1'},null,2))
    let total=0
    for(const state of states)for(let n=0;n<8;n++){
      const image=png(frame(id,state,n),W,H,true)
      total+=image.length
      fs.writeFileSync(path.join(dir,state+'-'+n+'.png'),image)
    }
    console.log(name,total)
    fs.writeFileSync(path.join(root,id+'.png'),grid([id],2))
  }
  if(ids.length===skins.length){
    for(const [name,list] of [['refresh',ids.slice(0,3)],['new',ids.slice(3)]]){
      fs.writeFileSync(path.join(root,name+'.png'),grid(list,list.length))
    }
  }
}
if(require.main===module){
  const [out,which]=process.argv.slice(2)
  if(!out||which&&!skins.some(([k])=>k===which))throw Error('Usage: node eye-motion.cjs NEW_DIRECTORY [PACK_ID]')
  exportArt(out,which?[which]:skins.map(([id])=>id))
}
module.exports={frame,states,skins,png,grid,surface,gaze}
