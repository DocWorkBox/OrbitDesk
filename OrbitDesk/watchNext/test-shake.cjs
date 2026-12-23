
// Both the source view and the signed V1 payload must implement the same protocol.
{
  const cid='89ab01cd23ef4567'
  let sample=null, runs=0, cancels=0
  env.sensor.subscribeAccelerometer=o=>{runs++;sample=o.callback;assert.equal(o.interval,'game')}
  env.sensor.unsubscribeAccelerometer=()=>{cancels++}
  const send=o=>socket.onmessage({data:JSON.stringify(o)})
  const command=(sense=1,state='idle')=>send({state,cid,sense,skin:0})
  const latest=()=>messages[messages.length-1]
  const actions=()=>messages.filter(x=>x.gesture)
  view.onShow()
  command(0)
  assert.equal(latest().cid,cid)
  assert.equal(latest().sense,'off')
  assert.equal(runs,0)
  for(const invalid of [0,null,'not an ID',cid.toUpperCase(),cid+'00','',cid+'\n']){
    send({state:'idle',cid:invalid,sense:1})
    assert.equal(latest().cid,undefined)
    assert.equal(runs,0)
  }
  send({cid,sense:1,data:{state:'idle'}})
  assert.equal(latest().cid,undefined)
  command()
  command()
  assert.equal(runs,1)
  const noise=(x=0,n=1,g=9.81)=>{
    for(let i=0;i<n;i++){advance(20);sample({x:x*g,y:0,z:g})}
  }
  noise(0,25)
  for(let i=0;i<60;i++)noise((i%2?1:-1)*0.1)
  const shake=()=>{for(const k of [1.4,-1.3,1.1,-1.4])noise(k,5)}
  const tap=()=>{noise(0.95,1);noise(0,22)}
  assert.equal(actions().length,0)
  shake()
  assert.equal(actions().length,1)
  assert.equal(latest().gesture,'shake')
  assert.equal(latest().state,'done')
  assert.equal(latest().cid,undefined)
  assert.ok(Number.isInteger(latest().gestureAt))
  assert.ok(['x','y','z'].every(k=>!(k in latest())))
  assert.match(view.picture,/done-/)
  shake()
  assert.equal(actions().length,1)
  noise(0,154)
  assert.match(view.picture,/idle-/)
  tap()
  assert.equal(actions().length,1)
  assert.match(view.picture,/idle-/)
  command(1,'working')
  assert.equal(latest().state,'working')
  noise(0,80)
  shake()
  assert.equal(actions().length,1)
  assert.match(view.picture,/working-/)
  command(0)
  assert.ok(cancels>=1)
  let prev=sample
  command()
  for(let i=0;i<60;i++){advance(20);prev({x:0,y:0,z:1})}
  for(const x of [1,-1,1,-1]){advance(80);prev({x,y:0,z:1})}
  assert.equal(actions().length,1)
  noise(0,23,1)
  for(const k of [1.4,-1.3,1.1,-1.4])noise(k,5,1)
  assert.equal(actions().length,2)
  const was=cancels
  view.onHide()
  assert.equal(cancels,was+1)
  assert.equal(queue.size,0)
  shake()
  assert.equal(actions().length,2)
  env.sensor.subscribeAccelerometer=o=>o.fail('no sensor',1000)
  view.onShow()
  command()
  assert.equal(latest().sense,'unavailable')
  assert.equal(latest().cid,cid)
  command(0)
  env.sensor.subscribeAccelerometer=o=>{sample=o.callback}
  command()
  noise(0,25)
  const before=cancels
  advance(26001)
  assert.ok(cancels>before)
  assert.match(view.picture,/interrupted-/)
  view.onHide()
  assert.equal(queue.size,0)
  console.log('PASS V1 exact receipts, local shake only, no sensor by default, release on loss')
}

// Small signals, wrist turns, everyday vibration and competing activity.
// This runs against both the view source and the exact packaged page.
{
  let xyz
  env.sensor.subscribeAccelerometer=o=>{xyz=o.callback}
  env.sensor.unsubscribeAccelerometer=()=>{}
  const cid='d9e478abcdef0123'
  let slot=0
  const listen=(state='idle',level=1,free=1,id=cid)=>{
    socket.onmessage({data:JSON.stringify({cid:id,sense:1,state,skin:slot,level,free})})
  }
  const act=()=>messages.filter(x=>x.gesture)
  const sample=(x=0,n=1,y=0,z=1,step=20)=>{for(let j=0;j<n;j++){advance(step);xyz({x,y,z})}}
  const rest=()=>sample(0,150)
  const wave=(g=.29,ms=20)=>{for(const v of [g,-g,g,-g])sample(v,Math.round(120/ms),0,1,ms)}
  const impulse=(g=.41)=>{sample(0,1,0,1+g);sample(0,1,0,.84);sample(0,16)}
  const face=label=>assert.ok(view.picture.includes('/'+label+'-'),view.picture+' expected '+label)
  const assertAction=(before,name)=>{assert.equal(act().length,before+1,name+' count');assert.equal(act().at(-1).gesture,name)}
  const off=()=>{view.onHide();assert.equal(queue.size,0)}
  function open(level=1,state='idle',free=1) {
    view.onShow();listen(state,level,free);sample(0,18)
  }
  let n=act().length
  open(1,'thinking')
  wave();assertAction(n++,'shake');face('done')
  assert.equal(act().at(-1).state,'done')
  assert.equal(act().at(-1).cid,undefined)
  listen('thinking')
  face('done')
  const queued='eeeeeeeeef123409'
  listen('working',1,1,queued)
  assert.ok(!messages.some(x=>x.cid===queued))
  face('done')
  sample(0,89);face('done')
  assert.ok(!messages.some(x=>x.cid===queued))
  sample(0,62);face('working')
  assert.equal(messages.filter(x=>x.cid===queued && x.state==='working').length,1)
  wave(.28,40);assertAction(n++,'shake')
  listen('waiting',1,0);face('waiting')
  rest();wave(.65);rest();impulse(.95)
  assert.equal(act().length,n)
  listen('idle');rest();impulse();assert.equal(act().length,n);face('idle')
  wave();assertAction(n++,'shake');face('done')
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
  rest();impulse(.30);assert.equal(act().length,n)
  off()
  open(0)
  wave(.26);rest();impulse(.4);assert.equal(act().length,n)
  rest();wave(.68);assertAction(n++,'shake');rest()
  impulse(.73);assert.equal(act().length,n)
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
  sample(0,155,0,9.81)
  for(const v of [2.6,-2.6,2.4])sample(0,4,v,9.81)
  assertAction(n++,'shake')
  off()
  // A regular desktop face can be identical to a call face. Only free=1
  // allows the reaction. Verify actual image paths on every built-in pack.
  for (const id of [0,1,2,4,5,6,7,8]) {
    slot=id
    open(1,'waiting')
    impulse(.98);rest();assert.equal(act().length,n)
    wave();assertAction(n++,'shake');face('done')
    const hit=act().at(-1)
    assert.equal(hit.state,'done');assert.equal(hit.skin,id)
    assert.equal(hit.build,19);assert.ok(!('cid' in hit))
    const rendered=new Set()
    for(let j=0;j<17;j++) {
      listen(['thinking','working','waiting'][j%3])
      sample(0,5);face('done');rendered.add(view.picture)
    }
    assert.ok(rendered.size>=6,'smile must animate')
    sample(0,50);face('working')
    wave();assertAction(n++,'shake');face('done')
    listen('thinking',1,0);face('thinking')
    rest();wave();assert.equal(act().length,n)
    listen('idle');rest();wave();assertAction(n++,'shake');face('done')
    listen('interrupted',1,1);face('interrupted')
    off()
  }
  assert.ok(act().every(hit=>hit.gesture==='shake' && hit.state==='done'))
  console.log('PASS 8 animated smile paths, no taps, priority, sensitivity and deferred ACK')
}
