// Small signals, wrist turns, everyday vibration and competing activity.
// This runs against both the view source and the exact packaged page.
{
  let xyz
  env.sensor.subscribeAccelerometer=o=>{xyz=o.callback}
  env.sensor.unsubscribeAccelerometer=()=>{}
  const cid='d9e478abcdef0123'
  const listen=(state='idle',level=1,free=1,id=cid)=>{
    socket.onmessage({data:JSON.stringify({cid:id,sense:1,state,skin:0,level,free})})
  }
  const act=()=>messages.filter(x=>x.gesture)
  const sample=(x=0,n=1,y=0,z=1,step=20)=>{for(let j=0;j<n;j++){advance(step);xyz({x,y,z})}}
  const rest=()=>sample(0,105)
  const wave=(g=.29,ms=20)=>{for(const v of [g,-g,g,-g])sample(v,Math.round(120/ms),0,1,ms)}
  const impulse=(g=.41)=>{sample(0,1,0,1+g);sample(0,1,0,.84);sample(0,16)}
  const face=label=>assert.ok(view.picture.includes('/'+label+'-'),view.picture+' expected '+label)
  const assertAction=(before,name)=>{assert.equal(act().length,before+1,name+' count');assert.equal(act().at(-1).gesture,name)}
  const off=()=>{view.onHide();assert.equal(queue.size,0)}
  function open(level=1,state='idle',free=1) {
    view.onShow();listen(state,level,free);sample(0,18)
  }
  let n=act().length
  open()
  wave();assertAction(n++,'shake');face('thinking')
  listen()
  face('thinking')
  rest();face('idle')
  impulse();assertAction(n++,'tap');face('done')
  const queued='eeeeeeeeef123409'
  listen('working',1,1,queued)
  assert.ok(!messages.some(x=>x.cid===queued))
  face('done')
  rest();face('working')
  assert.equal(messages.filter(x=>x.cid===queued && x.state==='working').length,1)
  wave(.28,40);assertAction(n++,'shake')
  listen('waiting',1,0);face('waiting')
  rest();wave(.65);rest();impulse(.95)
  assert.equal(act().length,n)
  listen('idle');rest();impulse();assertAction(n++,'tap')
  listen('interrupted',1,1);face('interrupted');rest();wave(.8);rest()
  assert.equal(act().length,n)
  off()
  open(2)
  for(let j=0;j<140;j++)sample((j%2?1:-1)*.10)
  for(let j=0;j<80;j++){let a=j*Math.PI/160;sample(Math.sin(a),1,0,Math.cos(a))}
  for(let j=0;j<80;j++){let a=(80-j)*Math.PI/160;sample(Math.sin(a),1,0,Math.cos(a))}
  rest()
  sample(.52,9);rest()
  sample(.53,3);sample(-.57,4);rest()
  assert.equal(act().length,n)
  wave(.20);assertAction(n++,'shake')
  rest();impulse(.30);assertAction(n++,'tap')
  off()
  open(0)
  wave(.26);rest();impulse(.4);assert.equal(act().length,n)
  rest();wave(.68);assertAction(n++,'shake');rest()
  impulse(.73);assertAction(n++,'tap')
  off()
  open(1,'working',0)
  wave(.7);rest();impulse(.8);assert.equal(act().length,n)
  off()
  open()
  sample(.52,1);advance(450);sample(0,14)
  assert.equal(act().length,n)
  // Start a new sampling period at rest in m/s². A scale change during
  // a shake would mix two devices and put the second test in cooldown.
  advance(400);sample(0,15,0,9.81)
  for(const v of [3.2,-3.2,3.0])sample(0,3,v,9.81)
  assertAction(n++,'shake')
  sample(0,101,0,9.81)
  for(const v of [2.6,-2.6,2.4])sample(0,4,v,9.81)
  assertAction(n++,'shake')
  off()
  console.log('PASS motion levels, recentring, source priority, delayed ACK and repeated shake/tap')
}
