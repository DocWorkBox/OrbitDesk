/* Deterministic foreground soak for our own compiled Vela pages.
 * No wall clock waits, network, persistent data, BLE, UI or host audio APIs.
 * Only pinned JS from the local signed application bundles may run here.
 */
'use strict';
const fs=require('node:fs'),vm=require('node:vm');
const assert=require('node:assert/strict'),crypto=require('node:crypto');
const pages={
  8:'4d7a4159c28770ce33443411a78aa8a2a08accbbdbc665703e7cbdba4983fdc4',
  11:'b6eef2f03e8b9bdf20892e3f77b779664f814d6da3263cc8b908f0431f0c3df0',
  12:'851afe2f76d600f2a1298c7b1dd0ccc7cc23927112cc33a1ea0f32bce450ff82',
  13:'7d6d58673029b1a6a96f4c33aef2bb34da94a074fb16af490e12fecbb3b99ce4',
  14:'18162b16a2c7a03687d164c773a81177dca0cda7615efab6c3c14d10356a30d8',
  15:'6ee8b583af92cd46ea601213047118d81735262bc07f7efc74aec3bc8f389859',
  16:'c512b2eb26748a7af3ea532bda432be5dd3c84209ad7b4e54a17250e9b7f20af',
    17:'4ec7925ac2c39be499444941ad401fb785fd6c5c059fd2b51126637ac63b57ca',
  18:'4f0888e67efc214acc563dae9c4211ea64409e9ea38cd71017655b3a9cec21c6',
  19:'1b8eac0fefcec3b8cce806527e6b42a0d0d33f55c4934cadc923f9d0e3bda41d'
};
const build=Number(process.argv[2]);
assert.ok([8,11,12,13,14,15,16,17,18,19].includes(build));
const code=fs.readFileSync(0);
assert.equal(crypto.createHash('sha256').update(code).digest('hex'),pages[build]);
const day=24*3600000;
const start=1720000000000;
const states=['idle','thinking','working','waiting','done','interrupted'];
const seen=new Set(), timers=new Map(), history=[];
let now=start, counter=0, requests=0, releases=0, lastHold=0, highestDelay=0;
let reads=0, maxTimers=0, power=false, failAt=start+day, exited=false;
let issued=0, beats=0, changes=0, renders=0, gap=0, late=null, total=0;
let picture, last, stage='soak', delayOnce=false;
function schedule(fn,delay) {
  assert.equal(typeof fn,'function');
  assert.ok(Number.isInteger(delay) && delay>0);
  const token=++counter;
  timers.set(token,{time:now+delay,fn});
  maxTimers=Math.max(maxTimers,timers.size);
  assert.ok(timers.size<=7,'timer/driver callback count kept bounded');
  return token;
}
function until(target) {
  assert.ok(target>=now);
  for(;;){
    let id, next;
    for(const [i,item] of timers) {
      if(item.time<=target && (!next || item.time<next.time)){id=i;next=item;}
    }
    if(!next)break;
    timers.delete(id);
    now=Math.max(now,next.time);
    next.fn();
  }
  now=target;
}
function advance(ms){until(now+ms);}
const screen={
  getValue(q){reads++;q.success({value:121});},
  setKeepScreenOn(q){
    if(!q.keepScreenOn){power=false;releases++;return;}
    if(stage==='soak' && lastHold)highestDelay=Math.max(highestDelay,now-lastHold);
    lastHold=now;
    requests++;
    if(now===failAt){
      schedule(()=>q.fail({},undefined),85);
    }else if(delayOnce){
      delayOnce=false;
      late=q;
    }else{
      schedule(()=>{power=true;q.success();},stage==='wait'?24:31+(requests*37)%70);
    }
  }
};
const timeoutEvents=[],waitEvents=[];
const peer={
  send(q){
    const data=q.data;
    assert.equal(data.orbit,'ack');
    assert.ok(states.includes(data.state));
    assert.equal(data.build||data.v,build);
    assert.equal(data.seq,++total);
    if(stage==='timeout')timeoutEvents.push(data);
    if(stage==='wait')waitEvents.push(data);
    if(stage==='soak'){
      assert.equal(data.pending,0);
      assert.equal(data.fail,0);
      assert.equal(data.phase,1);
      assert.equal(data.ms,now-start);
      if(last)assert.ok(data.frames>=last.frames && data.ok>=last.ok);
    }
    if(data.event==='beat')beats++;
    if(data.event==='gap')gap++;
    if(data.event==='state')seen.add(data.state);
    last=data;
    history.push(data);
    if(history.length>8)history.shift();
    q.success();
  }
};
const env={
  ArrayBuffer,Uint8Array,
  Date:{now:()=>now},
  setTimeout:schedule,clearTimeout:id=>timers.delete(id),
  interconnect:{instance:()=>peer},brightness:screen,
  file:{readArrayBuffer(q){q.fail({},301);},writeArrayBuffer(){throw Error('unexpected write');}}
};
env.$app_require$=id=>{
  assert.ok(['@app-module/system.brightness','@app-module/system.interconnect','@app-module/system.file','@app-module/system.sensor'].includes(id));
  return env[id.split('.').at(-1)];
};
const output={},defs={};
const text=code.toString('utf8').replace(/^export default function\(/,'function boot(');
vm.runInNewContext(text+'\n;boot',env,{timeout:1000})(env,env,env,output);
output.entry(defs);
const ui=Object.assign(defs.default,defs.default.data);
Object.defineProperty(ui,'picture',{get(){return picture;},set(path){
  assert.equal(typeof path,'string');
  assert.match(path,/^\/common\/[a-z0-9_-]+\/(?:idle|thinking|working|waiting|done|interrupted)-[0-7]\.png$/);
  picture=path; renders++;
}});
ui.$app={exit(){exited=true;}};
function send(name){
  const prior=total;
  peer.onmessage({data:{state:name}});
  assert.equal(total,prior+1);
  assert.equal(last.state,name);
  assert.equal(last.event,'state');
  issued++;
}
ui.onShow();
advance(300);
assert.ok(power);
for(let t=300;t<day-1000;t+=build>=16?10000:30000) {
  until(start+t);
  send(states[changes++%6]);
  if(t%3600000===300){
    for(let burst=0;burst<16;burst++)send(states[(burst+changes)%6]);
  }
}
until(start+day-300);
send('working');send('idle');
until(start+day);
assert.equal(last.event,'beat');
assert.equal(last.light,'held');
assert.equal(last.ms,day);
assert.equal(last.ok,34560);
assert.equal(highestDelay,2500);
assert.equal(gap,0);
assert.ok(power && renders>200000);
assert.equal(seen.size,6);
const steady={elapsed_ms:last.ms,requests_ok:last.ok,highest_delay_ms:highestDelay,
  renders,beats,level_reads:reads,changes:issued,face_count:seen.size,max_timers:maxTimers,
  final_frames:last.frames,receipts:total};
stage='fault';
advance(85);
assert.equal(last.light,'failed');
assert.equal(last.event,'light');
advance(15);
ui.onHide();
assert.equal(last.event,'hide');
assert.equal(last.reason,1);
assert.equal(last.fail,1);
assert.equal(last.light,'failed');
assert.equal(timers.size,0);
assert.ok(!power);
const fault=history.slice(-3);
assert.equal(fault[0].frames,fault[2].frames);
const stopped=total;
advance(15100);
assert.equal(total,stopped);
ui.onShow();
advance(400);
send('working');advance(1000);send('waiting');
const resume=history.slice(-2);
assert.ok(resume[1].frames>resume[0].frames);
assert.ok(power);
// A lost callback cannot affect a later visible phase or re-enable timers.
delayOnce=true;advance(1600);assert.ok(late);
ui.onHide();
const back=total;
late.success();
advance(250);
assert.equal(total,back);
assert.equal(timers.size,0);
assert.ok(!power);
ui.onShow();
advance(1200);
now+=50000; // Device suspended, no JS ticks. A message arrives before stale timers.
peer.onmessage({data:{state:'thinking'}});
advance(1500);
assert.ok(power);
assert.ok(gap>0);
const before=total;
if(build>=11){assert.equal(ui.onBackPress(),false);advance(100);ui.onHide();}
else ui.leave();
assert.equal(last.event,'exit');
assert.equal(last.reason,3);
assert.ok(total>before);
assert.equal(timers.size,0);
const byBack=build>=11;
const exit=last;
// A missed callback increments "pending" for the lifetime of the phase.
// Later successes change the lamp, not that counter. Keep every reply here.
stage='timeout';
ui.onShow();
advance(1000);send('idle');
late=null;delayOnce=true;
advance(1900);assert.ok(late);
advance(2700);
assert.equal(last.pending,1);
assert.equal(last.light,'held');
const markAfterLate=total;
late.success();
assert.equal(total,markAfterLate);
send('working');
advance(2700);send('thinking');
advance(2800);send('done');
assert.ok(last.ok>=4 && last.frames>20);
assert.equal(last.pending,1);
assert.equal(last.light,'held');
stage='fault';
ui.onHide();
assert.equal(timers.size,0);
assert.ok(!power);
// Delay only the refresh timer. Animation still runs in the foreground.
// The regular draw callback should renew the request before the delayed
// timer fires. No lost callback and no page hide are necessary.
exited=false;
stage='wait';
advance(500);
ui.onShow();
advance(1800);
send('working');
const waitingAt=lastHold+2500;
const refresh=[...timers.values()].filter(item=>item.time===waitingAt);
assert.equal(refresh.length,1);
refresh[0].time+=1800;
const waitBaseline=requests;
advance(2100);
assert.equal(requests,waitBaseline+1);
assert.ok(lastHold>waitingAt+500 && lastHold<waitingAt+1800);
send('waiting');
assert.equal(last.pending,0);
assert.ok(power);
assert.deepEqual(waitEvents.slice(-4).map(x=>x.light),['held','pending','held','held']);
const transient=waitEvents.slice(-4);
assert.equal(transient[2].ms-transient[1].ms,24);
advance(600);
assert.equal(requests,waitBaseline+1);
stage='fault';
ui.onHide();
assert.equal(timers.size,0);
assert.ok(!power);
exited=false;
advance(2000);
ui.onShow();advance(1600);
if(build>=13){
  ui.pressStart();advance(1400);assert.ok(!exited && power);
  ui.pressEnd();ui.cycle();
}else{advance(1400);ui.leave();}
assert.equal(last.event,'exit');
assert.ok(exited);
ui.onDestroy();
assert.equal(timers.size,0);
assert.ok(!power);
console.log(JSON.stringify({build,...steady,fault,resume,exit,timeoutEvents,transient,back_exit:byBack,
  app_exit:exited,timed_release:build>=13,timer_leak:timers.size,release_count:releases,late_response_ignored:true,
  repaired_gap:gap}));
