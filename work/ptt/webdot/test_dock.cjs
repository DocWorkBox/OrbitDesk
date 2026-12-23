// All devices, streams, elements and contexts in these tests are in-memory fakes.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const script = fs.readFileSync(require('node:path').join(__dirname, 'dock.js'), 'utf8');
const tick = () => new Promise(resolve => setImmediate(resolve));
const input = {kind:'audioinput', deviceId:'mic', label:'耳机式麦克风 (小米手环多功能桌搭8352)'};
const output = {kind:'audiooutput', deviceId:'dock', label:'扬声器（小米手环 多功能桌搭8352）'};
const alias = {...input,deviceId:'communications'};
const unrelated = {kind:'audioinput', deviceId:'foreign',label:'Realtek'};
const defaults = [input, output, alias, {...output,deviceId:'default'}, unrelated];

function load(opts = {}) {
  const logs = {requests:[],outputs:[],play:[],captured:[]};
  class Track extends EventTarget {
    constructor(id) { super(); this.id=id; this.kind='audio'; this.stopped=false; }
    getSettings() { return {deviceId:this.id}; }
    stop() {this.stopped=true;}
    clone() { return new Track(this.id); }
  }
  class Stream {
    constructor(id) { this.track=new Track(id); }
    getTracks() { return [this.track]; }
    clone() {return new Stream(this.track.id);}
  }
  class Media {
    constructor() { this.sinkId=''; this.paused=true; this.auto=false; }
    get autoplay() { return this.auto; }
    set autoplay(v) { this.auto=v; }
    get srcObject() { return this.source; }
    set srcObject(value) { this.source=value; }
    async setSinkId(id) {
      logs.outputs.push(id);
      if (opts.sinkFailure) throw Error('missing');
      if (!opts.sinkIgnored) this.sinkId=id;
    }
    async play() { logs.play.push(this.sinkId); this.paused=false; }
    pause() { this.paused=true; }
  }
  class Context extends EventTarget {
    constructor(o) { super(); this.sinkId=o.sinkId; this.state='running'; }
    async setSinkId(id) {
      if (this.state==='closed') throw new DOMException('closed','InvalidStateError');
      if (id?.type==='none' && opts.badPark) throw Error('sink lost');
      if (id?.type==='none' && opts.parkWait) await opts.parkWait;
      this.sinkId=id;
    }
    async close() { this.state='closed'; }
  }
  const md = Object.assign(new EventTarget(), {
    async enumerateDevices() { return opts.list || defaults; },
    async getUserMedia(request) {
      logs.requests.push(request);
      if (opts.pending) await opts.pending;
      if (opts.openErrors?.length) throw new DOMException('private',opts.openErrors.shift());
      const stream = new Stream(opts.actual || request.audio.deviceId.exact);
      logs.captured.push(stream.track);
      return stream;
    },
  });
  const w = Object.assign(new EventTarget(), {
    location:{origin:opts.origin || 'https://chatgpt.com'},
    document:Object.assign(new EventTarget(),{createElement:()=>new Media()}),
    HTMLMediaElement:Media, AudioContext:Context, MediaStream:Stream, MediaStreamTrack:Track,
    navigator:{mediaDevices:md}, DOMException, setTimeout,
  });
  w.window = w.self = w;
  w.top = opts.frame ? {} : w;
  vm.runInNewContext(script.replace('__ORBIT_DOCK_SUFFIX__',opts.suffix ?? '8352'),w);
  return {w,md,api:w.__orbitDock,logs};
}

test('three calls reuse the site audio graph without keeping a single track or output between them',async()=>{
  const {w,md,api,logs}=load();
  const graph=new w.AudioContext(),el=new w.HTMLMediaElement();
  for(let n=1;n<=3;++n){
    assert.equal(graph.sinkId.type,'none');
    assert.notEqual(graph.state,'closed');
    assert.equal(api.parked(),true);
    await assert.rejects(md.getUserMedia({audio:true}));
    assert.equal(await api.prepare(),'READY');
    assert.equal(graph.sinkId.type,'none');
    assert.equal(api.arm(),true);
    const stream=await md.getUserMedia({audio:true});
    await graph.setSinkId('default');
    await el.play();
    assert.equal(graph.sinkId,'dock');
    assert.equal(el.sinkId,'dock');
    stream.track.stop();
    assert.equal(api.park(),true);
    await tick();
    assert.equal(el.paused,true);
    assert.equal(api.status(),'IDLE');
    assert.ok(logs.captured.every(t=>t.stopped));
    assert.equal(logs.requests.length,n);
    assert.equal(logs.play.length,n);
    assert.equal(api.arm(),false);
  }
  api.disarm();
  assert.equal(graph.state,'closed');
});
test('a silent sink must be confirmed before reuse and a late completion cannot revive the graph',async()=>{
  let accept;
  const {w,api}=load({parkWait:new Promise(r=>{accept=r;})});
  await api.prepare();api.arm();const graph=new w.AudioContext();
  assert.equal(api.park(),true);
  assert.equal(api.parked(),false);
  assert.notEqual(await api.prepare(),'READY');
  assert.equal(api.arm(),false);
  api.disarm();accept();await tick();
  assert.equal(graph.state,'closed');
  assert.equal(api.status(),'IDLE');
});
test('failed silent routing or an unretired mic forces a cold page',async()=>{
  for(const live of [false,true]){
    const {w,api,md}=load({badPark:true});
    await api.prepare();api.arm();const graph=new w.AudioContext();
    const s=live&&await md.getUserMedia({audio:true});
    assert.equal(api.park(),!live);
    await tick();
    assert.equal(graph.state,'closed');
    if(s) assert.equal(s.track.stopped,true);
    assert.equal(api.parked(),false);
    assert.equal(api.arm(),false);
  }
});
test('a second owner only hears the explicitly selected dock, without a default fallback',async()=>{
  const alternate=[{...input,label:input.label.replace('8352','01AF'),deviceId:'mic2'},
    {...output,label:output.label.replace('8352','01AF'),deviceId:'dock2'}];
  const {api,md,w,logs}=load({suffix:'01AF',list:[...defaults,...alternate]});
  assert.equal(await api.prepare(),'READY');
  assert.equal(api.arm(),true);
  await md.getUserMedia({audio:true});
  await new w.HTMLMediaElement().play();
  assert.equal(logs.requests[0].audio.deviceId.exact,'mic2');
  assert.ok(logs.outputs.length && logs.outputs.every(v=>v==='dock2'));
  assert.equal(await load({suffix:'01AF'}).api.prepare(),'OFFLINE');
  for(const suffix of ['','12345','ZZZZ','*','abcd'])assert.equal(load({suffix}).api,undefined);
});

test('only ChatGPT top document gets the fixed, data-free host API', () => {
  assert.equal(load({origin:'https://chatgpt.com.example'}).api,undefined);
  assert.equal(load({frame:true}).api,undefined);
  const {api}=load();
  assert.deepEqual(Object.keys(api).sort(),['arm','captureState','detail','disarm','park','parked','prepare','status']);
  assert.equal(api.status(),'IDLE');
  assert.equal(api.arm(),false);
});

test('no capture or playback before arm, including after silent preparation',async()=>{
  const {api,md,logs,w}=load();
  await assert.rejects(md.getUserMedia({audio:true}));
  assert.equal(await api.prepare(),'READY');
  assert.equal(api.status(),'READY');
  await assert.rejects(md.getUserMedia({audio:true}));
  await assert.rejects(new w.HTMLMediaElement().play());
  assert.deepEqual(logs.requests,[]);
  assert.deepEqual(logs.play,[]);
  assert.deepEqual(logs.outputs,['dock']);
});

test('Windows WebView Bluetooth label suffix retains the dock identity',async()=>{
  const {api}=load({list:[{...input,label:input.label+' (Bluetooth)'},{...output,label:output.label+' (Bluetooth)'}]});
  assert.equal(await api.prepare(),'READY');
  assert.equal(api.detail(),'OK_OK');
});
test('aliases alone do not suggest the user renamed their actual device',async()=>{
  const {api}=load({list:[alias,{...output,deviceId:'default'},unrelated,{...output,deviceId:'monitor',label:'Display'}]});
  assert.equal(await api.prepare(),'OFFLINE');
  assert.equal(api.detail(),'ABSENT_ABSENT');
});
test('aliases, missing labels, duplicates and lookalikes cannot authorize a route',async()=>{
  for(const list of [[alias,output],[input,output,{...input,deviceId:'extra'}],
    [{...input,label:input.label.replace('8352','83523')},output],[input,{...output,label:''}],
    [input,output,{...output,deviceId:'speaker2'}],[input,unrelated]]) {
    const {api}=load({list});
    assert.equal(await api.prepare(),'OFFLINE');
    assert.equal(api.arm(),false);
  }
});

test('Sinks must be supported and verified before arm',async()=>{
  for(const option of [{sinkFailure:true},{sinkIgnored:true}]) {
    const {api,logs}=load(option);
    assert.equal(await api.prepare(),'ERROR');
    assert.equal(api.arm(),false);
    assert.deepEqual(logs.requests,[]);
  }
});

test('capture uses only the unique exact input, no alternate constraints or video',async()=>{
  const {api,md,logs}=load();
  await api.prepare();
  assert.equal(api.arm(),true);
  assert.equal(api.arm(),false);
  await assert.rejects(md.getUserMedia({video:true,audio:true}));
  await assert.rejects(md.getUserMedia({audio:false}));
  const s=await md.getUserMedia({audio:{deviceId:'default',groupId:'foreign',
    advanced:[{deviceId:'foreign'}],echoCancellation:true}});
  assert.equal(api.status(),'CAPTURE');
  assert.deepEqual(JSON.parse(JSON.stringify(logs.requests)),[
    {video:false,audio:{deviceId:{exact:'mic'},echoCancellation:true}}]);
  const clones = [s.track.clone(),s.clone().track];
  s.track.stop();
  assert.equal(api.status(),'CAPTURE');
  assert.equal(api.disarm(),'IDLE');
  assert.ok(clones.every(t=>t.stopped));
  assert.equal(s.track.stopped,true);
});

test('disarm cancels an in-flight enumeration even if it resolves later',async()=>{
  const {api}=load();
  const prep=api.prepare();
  assert.equal(api.status(),'BUSY');
  api.disarm();
  await prep;
  assert.equal(api.status(),'IDLE');
  assert.equal(api.arm(),false);
});

test('late permission completion never reopens a previous session',async()=>{
  let finish;
  const {api,md,logs}=load({pending:new Promise(r=>{finish=r;})});
  await api.prepare(); api.arm();
  const old=md.getUserMedia({audio:true});
  await tick();
  assert.equal(logs.requests.length,1);
  api.disarm(); await api.prepare(); assert.equal(api.arm(),false);
  finish();
  await assert.rejects(old);
  assert.equal(logs.captured[0].stopped,true);
  assert.equal(api.status(),'READY');
  assert.equal(api.arm(),true);
  assert.equal(api.status(),'ARMED');
});

test('monitor hotplug and default alias changes keep the exact live pair',async()=>{
  const display={kind:'audiooutput',label:'Display',deviceId:'screen'};
  const opts={list:[input,output,display,{...display,deviceId:'default'}]};
  const {api,md,w,logs}=load(opts);
  assert.equal(await api.prepare(),'READY');assert.equal(api.arm(),true);
  const stream=await md.getUserMedia({audio:true});
  const el=new w.HTMLMediaElement();
  for(const list of [[input,output],defaults,[input,output,alias,display,{...display,deviceId:'default'}]]){
    opts.list=list;md.dispatchEvent(new Event('devicechange'));await tick();
    await el.play();
    assert.equal(api.status(),'CAPTURE');assert.equal(stream.track.stopped,false);
    assert.equal(el.sinkId,'dock');
  }
  assert.ok(logs.outputs.every(id=>id==='dock'));
  assert.equal(logs.captured.length,1);
});

test('driver fallback or lost endpoint closes capture',async()=>{
  const a=load({actual:'elsewhere'});
  await a.api.prepare(); a.api.arm();
  await assert.rejects(a.md.getUserMedia({audio:true}));
  assert.equal(a.api.status(),'ERROR');
  assert.equal(a.logs.captured[0].stopped,true);
  const options={};
  const {api,md}=load(options);
  await api.prepare(); api.arm();
  const stream=await md.getUserMedia({audio:true});
  options.list=[input,unrelated];
  md.dispatchEvent(new Event('devicechange'));
  await tick();
  assert.equal(api.status(),'OFFLINE');
  assert.equal(stream.track.stopped,true);
});

test('a reused remote element restores autoplay only for a new stream after a fresh arm',async()=>{
  const {w,api,logs}=load();
  await api.prepare();api.arm();
  const el=new w.HTMLMediaElement();
  el.autoplay=true;
  el.srcObject={id:'first'};
  await tick();
  await el.play();
  api.disarm();
  assert.equal(el.autoplay,false);
  assert.equal(el.paused,true);
  await api.prepare();api.arm();
  await tick();
  assert.equal(el.autoplay,false);
  el.srcObject={id:'second'};
  await tick();
  assert.equal(el.autoplay,true);
  assert.equal(el.sinkId,'dock');
  assert.equal(logs.play.length,1);
  el.autoplay=false;
  el.srcObject={id:'third'};
  await tick();
  assert.equal(el.autoplay,false);
  api.disarm();
});

test('media and contexts stay on the dock, even if default is requested',async()=>{
  const {w,api,logs}=load();
  const before=new w.AudioContext();
  assert.equal(before.sinkId.type,'none');
  await api.prepare(); api.arm();
  const el=new w.HTMLMediaElement();
  el.autoplay=true;
  assert.equal(el.autoplay,false);
  await tick();
  assert.equal(el.autoplay,true);
  assert.equal(el.sinkId,'dock');
  await el.setSinkId('');
  await el.play();
  assert.deepEqual(logs.play,['dock']);
  const ctx=new w.AudioContext({sinkId:'other'});
  await ctx.setSinkId('');
  assert.equal(ctx.sinkId,'dock');
  assert.equal(before.sinkId,'dock');
  assert.ok(logs.outputs.every(id=>id==='dock'));
  w.dispatchEvent(new Event('pagehide'));
  assert.equal(el.paused,true);
  assert.equal(ctx.state,'closed');
  assert.equal(before.state,'closed');
  assert.equal(api.status(),'IDLE');
});

test('WebRTC autoplay prepared before arm and markup autoplay both wait for the dock',async()=>{
  const {w,api}=load();
  const before=new w.HTMLMediaElement();
  before.autoplay=true;
  assert.equal(before.autoplay,false);
  const html=new w.HTMLMediaElement();
  html.auto=true; // Simulate native markup bypassing the property setter.
  html.srcObject={};
  assert.equal(html.autoplay,false);
  await api.prepare(); api.arm();
  await tick();
  for(const el of [before,html]) {
    assert.equal(el.autoplay,true);
    assert.equal(el.sinkId,'dock');
  }
  api.disarm();
  assert.equal(before.autoplay,false);
  assert.equal(html.autoplay,false);
});


test('a completed capture no longer hides the returned header when ended arrives late', async()=>{
  const {api,md}=load();
  await api.prepare();assert.equal(api.arm(),true);
  const stream=await md.getUserMedia({audio:true});
  stream.track.readyState='live';
  assert.equal(api.status(),'CAPTURE');
  stream.track.muted=true;
  assert.equal(api.status(),'CAPTURE');
  stream.track.readyState='ended';
  assert.equal(api.status(),'ARMED');
  assert.equal(api.arm(),false);
  api.disarm();
});

test('a busy capture request retries just its selected input once, not the call',async()=>{
  const {api,md,logs}=load({openErrors:['NotReadableError']});
  assert.equal(await api.prepare(),'READY');assert.equal(api.arm(),true);
  assert.equal(api.captureState(),'NOT_ASKED');
  const stream=await md.getUserMedia({audio:true});
  assert.equal(api.captureState(),'OPENED');
  assert.deepEqual(logs.requests.map(row=>row.audio.deviceId.exact),['mic','mic']);
  stream.track.stop();api.disarm();assert.equal(api.parked(),true);
  assert.equal(await api.prepare(),'READY');assert.equal(api.arm(),true);
  assert.equal(api.captureState(),'NOT_ASKED');
});
test('an access denial or disconnected microphone is never silently retried',async()=>{
  for(const [name,status] of [['NotAllowedError','DENIED'],['NotFoundError','MISSING'],['UnknownError','FAILED']]){
    const {api,md,logs}=load({openErrors:[name]});
    await api.prepare();api.arm();
    await assert.rejects(md.getUserMedia({audio:true}));
    assert.equal(api.captureState(),status);
    assert.equal(logs.requests.length,1);
  }
});
test('a spent session cannot retry even a temporary input conflict',async()=>{
  const {api,md,logs}=load({openErrors:['NotReadableError']});
  await api.prepare();api.arm();
  const open=md.getUserMedia({audio:true});await tick();assert.equal(logs.requests.length,1);
  api.disarm();assert.equal(api.parked(),false);
  await assert.rejects(open);
  assert.equal(logs.requests.length,1);assert.equal(api.parked(),true);
});
test('persistent device busy never causes a third request or fallback microphone',async()=>{
  const {api,md,logs}=load({openErrors:['NotReadableError','NotReadableError']});
  await api.prepare();api.arm();
  await assert.rejects(md.getUserMedia({audio:true}));
  assert.equal(api.captureState(),'BUSY');
  assert.deepEqual(logs.requests.map(r=>r.audio.deviceId.exact),['mic','mic']);
});
test('routing changes on a busy microphone forbid a second attempt',async()=>{
  const opts={openErrors:['NotReadableError']};
  const {api,md,logs}=load(opts);
  await api.prepare();api.arm();const open=md.getUserMedia({audio:true});
  await tick();opts.list=[unrelated,output];
  await assert.rejects(open);assert.equal(logs.requests.length,1);
});
test('a late track can never be mistaken for audio on a new call',async()=>{
  let accept;const pending=new Promise(res=>{accept=res});
  const {api,md,logs}=load({pending});
  await api.prepare();api.arm();const promise=md.getUserMedia({audio:true});
  await tick();assert.equal(api.captureState(),'PENDING');
  api.disarm();assert.equal(api.parked(),false);accept();await assert.rejects(promise);
  assert.equal(logs.captured[0].stopped,true);assert.equal(api.parked(),true);
});
