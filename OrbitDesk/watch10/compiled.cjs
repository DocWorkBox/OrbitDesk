// Append to v9's page checks inside the disposable build tree.
// The same checks run against source and the JS inside the built RPK.
const {crc32}=require('node:zlib')
const cache=new Map()
let denyWrites=false
let nextAt=now,edited=0,readBacks=0
function serveChunks(slot,token,damaged,stopEarly){
  const files=[],sheet=Buffer.alloc(384)
  let total=0,q=0
  for(let n=0;n<48;n++){
    const f=fs.readFileSync('src'+framePath(Math.floor(n/8),n%8,slot))
    total+=f.length
    files.push(f)
    sheet.writeUInt32BE(f.length,n*8)
    sheet.writeUInt32BE(crc32(f),n*8+4)
  }
  function post(fields){
    advance(50)
    const packet=JSON.stringify({orbit:'pack',id:token,q:q++,...fields})
    const before=messages.length
    socket.onmessage({data:packet})
    const ack=messages.slice(before).find(m=>m.orbit==='pack_ack')
    assert.ok(ack)
    assert.equal(ack.id,token)
    assert.equal(ack.q,q-1)
    return ack.result
  }
  assert.equal(post({op:'begin',total,crc:crc32(sheet)}),'ready')
  for(let n=0;n<48;n++) {
    const f=files[n]
    const status=post({op:'file',n,bytes:f.length,crc:crc32(f)})
    if(status==='saved')continue
    assert.equal(status,'send')
    for(let at=0;at<f.length;at+=540) {
      const part=f.subarray(at,at+540)
      if(damaged && n===3 && at===0)part[55]^=1
      const res=post({op:'chunk',n,at,body:part.toString('base64')})
      if(res!=='more'&&res!=='saved')return res
      assert.equal(res,at+540>=f.length?'saved':'more')
    }
    if(stopEarly && n===3)return 'stopped'
  }
  return post({op:'finish'})
}
Object.assign(cacheIO,{
  readArrayBuffer(o){
    readBacks++
    const file=cache.get(o.uri)
    if(!file)return o.fail({},301)
    o.success({buffer:new Uint8Array(file)})
  },
  delete(o){cache.delete(o.uri);o.success()},
  writeArrayBuffer(o){
    if(denyWrites)return o.fail({},300)
    assert.match(o.uri,/^internal:\/\/cache\/orbit[01]-[0-9]+\.png$/)
    edited++
    cache.set(o.uri,Buffer.from(o.buffer))
    o.success()
  }
})
assert.equal(serveChunks(2,'a1234567',false,false),'committed')
assert.equal(edited,48)
assert.equal(readBacks,96)
assert.equal(messages.at(-1).v,10)
assert.equal(messages.at(-1).skin,3)
assert.equal(messages.at(-1).pack,'a1234567')
assert.equal(messages.at(-1).assets,1)
assert.match(view.picture,/^internal:\/\/cache\/orbit0-/)
const packetCount=messages.length
socket.onmessage({data:{state:'done'}})
assert.equal(messages.at(-1).pack,'a1234567')
assert.equal(view.picture,'internal://cache/orbit0-32.png')
assert.equal(serveChunks(1,'a1234568',true,false),'invalid')
assert.match(view.picture,/^internal:\/\/cache\/orbit0-/)
denyWrites=true
assert.equal(serveChunks(0,'a1234569',false,false),'io')
denyWrites=false
assert.match(view.picture,/^internal:\/\/cache\/orbit0-/)
assert.equal(serveChunks(1,'a1234570',false,false),'committed')
assert.match(view.picture,/^internal:\/\/cache\/orbit1-/)
view.imageFailed()
assert.match(view.picture,/^internal:\/\/cache\/orbit0-/)
assert.equal(messages.at(-1).pack,'a1234567')
view.imageFailed()
assert.match(view.picture,/^\/common\/frames\//)
assert.equal(messages.at(-1).skin,0)
assert.equal(messages.at(-1).pack,undefined)
assert.equal(serveChunks(2,'a1234571',false,true),'committed') // 48-frame cache hit
assert.equal(serveChunks(0,'a1234572',false,true),'stopped')
view.onHide()
assert.equal(queue.size,0)
view.onShow()
socket.onmessage({data:{orbit:'pack',id:'a1234572',q:222,op:'finish'}})
assert.equal(messages.at(-1).result,'stale')
assert.equal(cache.size,96)
assert.equal(messages.filter(m=>m.orbit==='ack').at(-1).light,'held')
assert.ok(messages.length>packetCount)
assert.ok(now>nextAt+90000)
assert.equal(messages.filter(m=>m.orbit==='ack').at(-1).v,10)
view.leave()
assert.equal(queue.size,0)
console.log('PASS v10 after build: custom cache, 144 inputs, readback, cancellation, bad payload, rollback, foreground lighting')
