// Both Vela file implementations. Exercise complete transfers through the
// receiver in the staged source and in the JS unpacked from its actual RPK.
view.onHide()
view.onShow()
cache.clear()
const normalRead=cacheIO.readArrayBuffer
let outcome='signed'
let signedReads=0
const originalWrites=edited
cacheIO.readArrayBuffer=function(o){
  const image=cache.get(o.uri)
  if(!image)return o.fail({},301)
  const size=image.length+(outcome==='tail'?1:outcome==='short'?-1:0)
  const store=new Int8Array(size+19)
  const b=store.subarray(11,11+size)
  b.set(image.subarray(0,size))
  assert.equal(b[0],-119)
  if(outcome==='flip')b[49]^=1
  if(outcome==='header')b[0]=-118
  if(outcome==='end')b[b.length-1]^=1
  signedReads++
  o.success({buffer:b})
}
assert.equal(serveChunks(2,'b1000001',false,false),'committed','signed file readback must preserve PNG bytes')
assert.equal(edited-originalWrites,48)
assert.equal(signedReads,48)
assert.equal(messages.at(-1).skin,3)
assert.equal(messages.at(-1).pack,'b1000001')
const kept=view.picture
for(const invalid of ['tail','short','flip','header','end']) {
  outcome=invalid
  assert.equal(serveChunks(1,'b1000002',false,false),'verify',invalid)
  socket.onmessage({data:{state:'idle'}})
  assert.equal(messages.at(-1).skin,3)
  assert.equal(messages.at(-1).pack,'b1000001')
  assert.equal(kept.split('-')[0],view.picture.split('-')[0])
}
outcome='signed'
assert.equal(serveChunks(1,'b1000003',false,false),'committed')
const prior=edited
assert.equal(serveChunks(2,'b1000004',false,true),'committed')
assert.equal(edited,prior,'all frames in earlier bank are reusable')
cacheIO.readArrayBuffer=normalRead
const old=edited
assert.equal(serveChunks(1,'b1000005',false,true),'committed')
assert.equal(edited,old,'reuse with unsigned representation')
view.onHide()
assert.equal(queue.size,0)
console.log('PASS signed and unsigned cache entries, nonzero offsets, five rejections and reuse')
