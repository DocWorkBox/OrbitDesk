/* Pinned legacy and V1 pages run on an in-memory Vela fixture. No native device access. */
"use strict";
const fs=require("node:fs"),vm=require("node:vm"),assert=require("node:assert/strict");
const {createHash}=require("node:crypto");
const page=fs.readFileSync(process.argv[2]);
const pins=[
  "4d7a4159c28770ce33443411a78aa8a2a08accbbdbc665703e7cbdba4983fdc4",
  "751ee2d946509722331c3c925e7bfc2eed0029273bcf9453fe49acf086859259",
  "9d30c93c24ea5b36327b6020c9b2696c5a7743c5bd993af4025269a9d32a3aa5",
  "b6eef2f03e8b9bdf20892e3f77b779664f814d6da3263cc8b908f0431f0c3df0",
  "851afe2f76d600f2a1298c7b1dd0ccc7cc23927112cc33a1ea0f32bce450ff82",
  "7d6d58673029b1a6a96f4c33aef2bb34da94a074fb16af490e12fecbb3b99ce4",
  "18162b16a2c7a03687d164c773a81177dca0cda7615efab6c3c14d10356a30d8",
  "6ee8b583af92cd46ea601213047118d81735262bc07f7efc74aec3bc8f389859",
  "c512b2eb26748a7af3ea532bda432be5dd3c84209ad7b4e54a17250e9b7f20af",
  "4ec7925ac2c39be499444941ad401fb785fd6c5c059fd2b51126637ac63b57ca",
  "4f0888e67efc214acc563dae9c4211ea64409e9ea38cd71017655b3a9cec21c6",
  "1b8eac0fefcec3b8cce806527e6b42a0d0d33f55c4934cadc923f9d0e3bda41d"
];
assert.ok(pins.includes(createHash("sha256").update(page).digest("hex")));
const script=page.toString("utf8").replace(/^export default function\(/,"function init(");
let now=10000,seq=0,ended=false,writes=0,picture,custom=false;
let messages=[];
const frames=new Set(),states=[],timers=new Map(),cache=new Map();
function path(uri){
  assert.match(uri,/^internal:\/\/cache\/orbit0-([0-9]|[1-3][0-9]|4[0-7])\.png$/);
  return uri;
}
function hashFrames(){
  const sum=createHash("sha256");
  for(let i=0;i<48;i++) sum.update(cache.get("internal://cache/orbit0-"+i+".png"));
  return sum.digest("hex");
}
const socket={
  send(o){
    const d=o.data;
    if(d.orbit==="ack" && d.skin===3){
      custom=true;
      if(states.at(-1)!==d.state)states.push(d.state);
    }
    messages.push(d);
    if(o.success)o.success();
  }
};
const env={
  Uint8Array,ArrayBuffer,
  Date:{now:()=>now},
  setTimeout(fn,ms){assert.ok(ms>0);timers.set(++seq,{fn,at:now+ms});return seq},
  clearTimeout(key){timers.delete(key)},
  interconnect:{instance:()=>socket},
  brightness:{getValue(o){o.success({value:147})},setKeepScreenOn(o){if(o.keepScreenOn)o.success()}},
  file:{
    readArrayBuffer(o){
      const b=cache.get(path(o.uri));
      if(!b)return o.fail({},301);
      assert.ok(o.length<=28673);
      o.success({buffer:new Uint8Array(b.subarray(0,o.length))});
    },
    writeArrayBuffer(o){
      assert.equal(o.append,false);
      assert.ok(o.buffer instanceof Uint8Array && o.buffer.length<=28672);
      cache.set(path(o.uri),Buffer.from(o.buffer));writes++;o.success();
    },
    delete(o){if(cache.delete(path(o.uri)))o.success();else o.fail({},301)}
  }
};
env.$app_require$=id=>{
  assert.ok(["@app-module/system.brightness","@app-module/system.interconnect","@app-module/system.file","@app-module/system.sensor"].includes(id));
  return env[id.split(".").at(-1)];
};
const pkg={},defs={};
vm.runInNewContext(script+"\n;init",env,{timeout:1000})(env,env,env,pkg);
pkg.entry(defs);
const ui=Object.assign(defs.default,defs.default.data);
Object.defineProperty(ui,"picture",{get(){return picture},set(v){
  picture=v;
  if(v.startsWith("internal://")){
    assert.ok(cache.has(path(v)));
    frames.add(v);
  }
}});
ui.$app={exit(){ended=true}};
function advance(span){
  const until=now+span;
  for(;;){
    const next=[...timers.entries()].sort((a,b)=>a[1].at-b[1].at)[0];
    if(!next || next[1].at>until)break;
    timers.delete(next[0]);now=next[1].at;
    assert.ok(timers.size<=8);
    next[1].fn();
  }
  now=until;
}
require("node:readline").createInterface({input:process.stdin}).on("line",line=>{
  const req=JSON.parse(line);
  messages=[];
  if(req.action==="open"){ui.onShow();advance(200)}
  else if(req.action==="exit"){
    advance(2000)
    if(typeof ui.pressEnd==="function"){ui.pressStart();advance(1400);ui.pressEnd();ui.cycle()}
    else{advance(1400);ui.leave()}
  }
  else if(req.action==="tick"){advance(270)}
  else{
    assert.equal(req.action,"send");
    advance(custom && req.payload.state?3400:270);
    socket.onmessage({data:JSON.stringify(req.payload)});
  }
  const out={elapsed:now-10000,messages};
  if(ended)Object.assign(out,{writes,unique:frames.size,states,ended,timers:timers.size,sha256:cache.size===48?hashFrames():null});
  process.stdout.write(JSON.stringify(out)+"\n");
});
