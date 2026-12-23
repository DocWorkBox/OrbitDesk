// No network, browser, user settings or graphics driver are needed.
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const file=name=>fs.readFileSync(path.join(__dirname,name));
const raw=file('../model3d/OrbitDesk.glb');
const copy=()=>raw.buffer.slice(raw.byteOffset,raw.byteOffset+raw.length);
const studio=()=>import('./studio.js');
test('embedded GLB parses with six local textures and never resolves an external resource',async()=>{
  const {parseModel}=await studio();
  let count=0;
  const rig=await parseModel(copy(),async blob=>{
    const bytes=new Uint8Array(await blob.arrayBuffer());
    assert.equal(blob.type,'image/png');
    assert.deepEqual(Array.from(bytes.subarray(0,8)),[137,80,78,71,13,10,26,10]);
    count++;return {width:1,height:1};
  });
  assert.equal(count,6);
  assert.equal(rig.pivot.name,'VisorPivot');
  assert.equal(rig.display.name,'Display');
  assert.ok(rig.display.geometry.attributes.uv);
  assert.equal(rig.pivot.parent.name,'Head');
  assert.equal(rig.pivot.getObjectByName('Display'),undefined);
  assert.ok(rig.pivot.getObjectByName('Visor'));
  assert.ok(rig.pivot.getObjectByName('RolledOpticalEdge'));
  const original=rig.pivot.position.clone(), screen=rig.display.position.clone();
  rig.setCover(1);
  assert.equal(rig.pivot.rotation.x,Math.PI/2);
  rig.setCover(.5);
  assert.equal(rig.pivot.rotation.x,Math.PI/4);
  rig.setCover(5);assert.equal(rig.pivot.rotation.x,Math.PI/2);
  rig.setCover(-1);assert.equal(rig.pivot.rotation.x,0);
  assert.deepEqual(rig.pivot.position,original);assert.deepEqual(rig.display.position,screen);
  const {paints}=rig;
  const bodyTexture=paints.BodyPaint.normalMap;
  assert.ok(bodyTexture);
  rig.setFinish('silver');
  assert.equal(paints.HelmetPaint.color.getHexString(),'d0d2d5');
  assert.equal(paints.BodyPaint.color.getHexString(),'d3d4d6');
  assert.equal(paints.RacingStripe.color.getHexString(),'ffcc12');
  rig.setFinish('yellow');
  assert.equal(paints.HelmetPaint.color.getHexString(),'ffcb00');
  assert.equal(paints.RacingStripe.color.getHexString(),'17171b');
  assert.equal(paints.BodyPaint.normalMap,bodyTexture);
  assert.equal(rig.scene.getObjectByName('Visor').material.depthWrite,false);
  rig.dispose();
});
test('corrupt or URI-bearing scenes fall back before the first loader request',async()=>{
  const {parseModel}=await studio();
  let calls=0;
  const reject=async f=>{await assert.rejects(parseModel(f,()=>{calls++}));assert.equal(calls,0);};
  await reject(copy().slice(0,128));
  const bad=Buffer.from(raw);
  const start=bad.indexOf(Buffer.from('"mimeType":"image/png"'));
  assert.ok(start>0);
  bad.write('"uri":"https://x.test"'.padEnd(22),start,'ascii');
  await reject(bad.buffer.slice(bad.byteOffset,bad.byteOffset+bad.length));
});
test('renderer uses bounded GPU resolution and a single turn, normal orientation for the 192 by 490 artwork',async()=>{
  const {screenPose,drawFrame,turnPose}=await studio();
  for(const [w,h,d] of [[238,238,1.5],[900,620,3],[1260,820,1],[300,2500,4]]){
    const dims=screenPose(w,h,d);
    assert.ok(dims.width<=1800 && dims.height<=1800);
    assert.ok(dims.width>0 && dims.height>0);
  }
  const ops=[];
  const ctx=new Proxy({},{get:(o,k)=>(...args)=>ops.push([k,...args])});
  const img={naturalWidth:192,naturalHeight:490,complete:true,hidden:false};
  drawFrame(ctx,img);
  assert.ok(ops.some(x=>x[0]==='rotate' && x[1]===-Math.PI/2));
  assert.ok(ops.some(x=>x[0]==='translate' && x[1]===0 && x[2]===192));
  assert.ok(ops.some(x=>x[0]==='drawImage' && x[1]===img));
  assert.equal(turnPose(0),0);assert.equal(turnPose(1),2*Math.PI);
  assert.equal(turnPose(.5),Math.PI);
});
test('only local read-only data is passed and model controls are present in the app',()=>{
  const page=file('index.html').toString(), app=file('app.js').toString();
  assert.match(page,/connect-src 'none'/);assert.match(page,/script-src 'self'/);
  for(const id of ['pack-model','model-stage','model-open','model-visor','model-turn','model-reset','model-close'])
    assert.ok(page.includes('id="'+id+'"'),id);
  assert.match(app,/OrbitModel/);
  assert.match(app,/import\('\.\/studio\.js'\)/);
  const code=file('studio.js').toString();
  assert.doesNotMatch(code,/fetch\(|XMLHttpRequest|WebSocket|\.postMessage|localStorage|eval\(|innerHTML/);
  assert.match(code,/webglcontextlost/);
  assert.match(code,/prefers-reduced-motion/);
  assert.match(file('three/LICENSE.txt').toString(),/MIT License/);
});
