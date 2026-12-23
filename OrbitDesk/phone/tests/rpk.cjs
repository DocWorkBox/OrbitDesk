// Run a pinned RPK's page code in a mock Vela device. No radio, media or file access for the page.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const readline = require('node:readline');
const [page, version, protocol] = process.argv.slice(2);
const run = fs.readFileSync(page,'utf8').replace(/^export default function\(/,'function init(');
const v=Number(version);
assert.ok([8,9,10,11,12,13,14,15].includes(v));
let now=0, id=0, rounds=0, ended=false;
const returns=[], timers=new Map();
const interconnect={send: options=>returns.push(options.data)};
const env={
  Date:{now:()=>now},
  setTimeout(fn,ms){assert.ok(ms>0);timers.set(++id,{fn,time:now+ms});return id;},
  clearTimeout(token){timers.delete(token);},
  brightness:{getValue(options){options.success({value:148})},setKeepScreenOn(options){if(options.keepScreenOn)options.success();}},
  interconnect:{instance:()=>interconnect},
  file:{readArrayBuffer(){},writeArrayBuffer(){},delete(){}}
};
env.$app_require$=key=>{
  assert.ok(['@app-module/system.interconnect','@app-module/system.brightness','@app-module/system.file'].includes(key),key);
  return env[key.split('.').at(-1)];
};
const pkg={}, defs={};
vm.runInNewContext(run+'\n;init',env)(env,env,env,pkg);
pkg.entry(defs);
const ui=Object.assign(defs.default,defs.default.data);
ui.$app={exit(){ended=true;}};
function tick(ms){
  const until=now+ms;
  for(;;){
    const next=[...timers.entries()].sort((a,b)=>a[1].time-b[1].time)[0];
    if(!next || next[1].time>until)break;
    timers.delete(next[0]);now=next[1].time;
    assert.ok(timers.size<9);next[1].fn();
  }
  now=until;
}
readline.createInterface({input:process.stdin}).on('line',msg=>{
  returns.length=0;
  if(msg==='OPEN'){
    assert.equal(rounds,0);
    ui.onShow();
  }else{
    const {state,skin}=JSON.parse(msg);
    tick(880);
    interconnect.onmessage({data:msg});
    const last=returns.at(-1);
    assert.equal(last.v,v>10?([12,14,15].includes(v)?10:9):v);
    if(v>10){assert.equal(last.build,v);assert.equal(last.level,148)}
    assert.equal(last.event,'state');
    assert.equal(last.state,state);
    assert.ok(last.light==='held' && last.ok>0);
    assert.ok(last.frames>0);
    if(v>=9)assert.equal(last.skin,skin);
    const dir=v===8 || skin===0?'frames':'theme'+skin;
    assert.ok(ui.picture.startsWith('/common/'+dir+'/'+state+'-'),ui.picture);
    rounds++;
    if(rounds===3 && protocol==='observe'){
      const start=returns.length;
      ui.onHide();
      assert.equal(timers.size,0);
      tick(63000);
      const regular=env.brightness.setKeepScreenOn;
      let stale=null;
      env.brightness.setKeepScreenOn=o=>{if(o.keepScreenOn)stale=o.success;};
      ui.onShow();
      assert.equal(typeof stale,'function');
      tick(18);ui.onHide();assert.equal(timers.size,0);
      env.brightness.setKeepScreenOn=regular;
      tick(275);ui.onShow();stale();
      tick(10130);
      const local=returns.slice(start);
      assert.deepEqual(local.map(item=>item.event),['hide','resume','hide','resume','light','beat','beat']);
      assert.equal(local[4].ok,1);
      assert.equal(local[4].phase,3);
      assert.ok(local[5].frames>local[4].frames);
      assert.equal(local[5].ok,2);
      assert.ok(local[6].frames>local[5].frames);
    }
    if(rounds===6){
      if(v>=13){ui.pressStart();tick(1375);ui.pressEnd();ui.cycle();}
      else{tick(350);ui.leave();}
      assert.ok(ended);
      assert.equal(returns.at(-1).event,'exit');
    }
  }
  process.stdout.write(JSON.stringify(returns)+'\n');
});
