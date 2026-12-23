// Offline end-to-end fabric. No files outside this source tree are opened.
const assert = require('node:assert/strict')
const fs=require('node:fs')
const path=require('node:path')
const vm=require('node:vm')
const { createHash }=require('node:crypto')
const src=fs.readFileSync(path.join(__dirname,'theme.js'),'utf8').replace(/export /g,'')
const createReceiver=vm.runInNewContext(src+'\n;createReceiver',{Uint8Array,ArrayBuffer})
const files=new Map(), pending=[], replies=[], actions=[]
let now=1, damper=false, refused=false, corrupt=false, writes=0
function run(job){if(damper)pending.push(job);else job()}
function guard(o){
  assert.match(o.uri,/^internal:\/\/cache\/orbit[01]-([0-9]|[1-3][0-9]|4[0-7])\.png$/)
}
const api={
  readArrayBuffer(o){
    guard(o)
    run(()=>{
      const found=files.get(o.uri)
      if(!found)return o.fail({},301)
      assert.ok(o.length<=28673)
      const data=new Uint8Array(found.slice(0,o.length))
      if(corrupt)data[45]^=1
      o.success({buffer:data})
    })
  },
  delete(o){
    guard(o)
    run(()=>{if(files.delete(o.uri))o.success();else o.fail({},301)})
  },
  writeArrayBuffer(o){
    guard(o)
    assert.ok(o.buffer instanceof Uint8Array)
    assert.equal(o.append,false)
    run(()=>{
      if(refused)return o.fail({},300)
      writes++
      files.set(o.uri,Buffer.from(o.buffer))
      o.success()
    })
  }
}
function build(){
  return createReceiver(api,()=>now,msg=>replies.push(msg),()=>actions.push(1))
}
let receiver=build()
function ask(data){
  const before=replies.length
  const accepted=receiver.receive({data:JSON.stringify(data)})
  if(replies.length===before)return null
  assert.equal(accepted,true)
  assert.equal(replies.length,before+1)
  const ack=replies.at(-1)
  assert.ok(JSON.stringify(ack).length<120)
  assert.deepEqual(Object.keys(ack).sort(),['id','orbit','q','result','v'])
  assert.equal(ack.v,10);assert.equal(ack.orbit,'pack_ack')
  assert.equal(ack.id,data.id);assert.equal(ack.q,data.q)
  return ack
}
function inspect(){
  const hash=createHash('sha256')
  for(let n=0;n<48;n++){
    const key=receiver.path(n)
    if(!files.has(key))break
    hash.update(files.get(key))
  }
  return {writes,keys:files.size,applied:actions.length,current:receiver.active(),sha256:hash.digest('hex')}
}
if(process.argv[2]==='bridge'){
  const rl=require('node:readline').createInterface({input:process.stdin})
  rl.on('line',line=>{
    const msg=JSON.parse(line)
    let ack=null
    if(msg.test==='inspect')ack=inspect()
    else if(msg.test==='refuse')refused=true
    else if(msg.test==='restart'){receiver=build();refused=false;corrupt=false}
    else if(msg.test==='corrupt')corrupt=true
    else if(msg.test==='now')now=msg.value
    else if(msg.test==='abort')receiver.cancel()
    else if(msg.test==='image-error')receiver.failed()
    else if(msg.test==='damage'){files.delete(receiver.path(9));receiver=build()}
    else ack=ask(msg)
    process.stdout.write(JSON.stringify(ack)+'\n')
  })
}else{
  assert.equal(receiver.supported(),true)
  assert.equal(createReceiver(null,()=>0,()=>{},()=>{}).supported(),false)
  assert.equal(receiver.path(10),null)
  assert.equal(receiver.receive({data:{state:'thinking'}}),false)
  for (const data of [null,'x','{'.repeat(3000),new Array(500).fill(2),123]){
    assert.equal(receiver.receive({data}),false)
  }
  const begin={orbit:'pack',op:'begin',q:0,id:'0182acdd',total:56000,crc:1337}
  const part={orbit:'pack',op:'file',q:1,id:begin.id,n:0,bytes:600,crc:1}
  const frame={orbit:'pack',op:'chunk',q:2,id:begin.id,n:0,at:0,body:Buffer.alloc(540).toString('base64')}
  assert.equal(ask({...begin,id:'../other'}),null)
  for(const extra of [{total:1048577},{total:-2},{q:1.4},{crc:-1},{uri:'internal://files/x'}]){
    assert.notEqual(ask({...begin,...extra})?.result,'ready')
  }
  assert.equal(ask(begin).result,'ready')
  assert.equal(ask(begin).result,'ready')
  assert.equal(ask({...part,n:2}).result,'order')
  assert.notEqual(ask({...part,bytes:28673})?.result,'send')
  receiver.cancel()
  assert.equal(ask(begin).result,'ready')
  damper=true
  assert.equal(ask(part),null)
  assert.equal(pending.length,1)
  receiver.cancel()
  pending.shift()()
  assert.notEqual(replies.at(-1).result,'send')
  damper=false
  assert.equal(ask(begin).result,'ready')
  assert.equal(ask(part).result,'send')
  assert.equal(ask(part).result,'send')
  assert.equal(ask({...frame,at:1}).result,'order')
  assert.notEqual(ask({...frame,body:'?'.repeat(720)})?.result,'more')
  receiver.cancel()
  ask(begin);ask(part)
  assert.equal(ask(frame).result,'more')
  assert.equal(ask(frame).result,'more')
  assert.equal(ask({...frame,at:540,q:3,body:Buffer.alloc(60).toString('base64')}).result,'invalid')
  assert.equal(writes,0)
  const badPng=Buffer.alloc(600)
  const {crc32}=require('node:zlib')
  if(crc32){
    ask(begin)
    ask({...part,crc:crc32(badPng)})
    ask(frame)
    assert.equal(ask({...frame,at:540,q:3,body:badPng.subarray(540).toString('base64')}).result,'invalid')
  }
  ask(begin)
  now+=31000
  assert.equal(ask(part).result,'stale')
  assert.equal(receiver.active(),null)
  assert.equal(writes,0)
  assert.equal(files.size,0)
  assert.equal(actions.length,0)
  console.log('PASS invalid data, private paths, cache size, duplicate and stale packets, cancelled I/O')
}
