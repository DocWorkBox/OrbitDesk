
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
  assert.equal(latest().state,'thinking')
  assert.equal(latest().cid,undefined)
  assert.ok(Number.isInteger(latest().gestureAt))
  assert.ok(['x','y','z'].every(k=>!(k in latest())))
  assert.match(view.picture,/thinking-/)
  shake()
  assert.equal(actions().length,1)
  noise(0,96)
  assert.match(view.picture,/idle-/)
  tap()
  assert.equal(actions().length,2)
  assert.equal(latest().gesture,'tap')
  assert.match(view.picture,/done-/)
  command(1,'working')
  assert.equal(latest().state,'working')
  noise(0,80)
  shake()
  assert.equal(actions().length,2)
  assert.match(view.picture,/working-/)
  command(0)
  assert.ok(cancels>=1)
  let prev=sample
  command()
  for(let i=0;i<60;i++){advance(20);prev({x:0,y:0,z:1})}
  for(const x of [1,-1,1,-1]){advance(80);prev({x,y:0,z:1})}
  assert.equal(actions().length,2)
  noise(0,23,1)
  for(const k of [1.4,-1.3,1.1,-1.4])noise(k,5,1)
  assert.equal(actions().length,3)
  const was=cancels
  view.onHide()
  assert.equal(cancels,was+1)
  assert.equal(queue.size,0)
  shake()
  assert.equal(actions().length,3)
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
  console.log('PASS V1 exact receipts, local shake and tap, no sensor by default, release on loss')
}
