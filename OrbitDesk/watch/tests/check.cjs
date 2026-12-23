// Offline verification. No network connection, Bluetooth adapter or USB port.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const { PNG } = require('pngjs')
const { createHash } = require('node:crypto')
const manifest = require('../src/manifest.json')
assert.equal(manifest.package, 'com.local.orbitpet')
assert.equal(manifest.config.designWidth, 192)
assert.deepEqual(manifest.features, [{name: 'system.interconnect'}, {name: 'system.brightness'}])
assert.equal(manifest.versionCode,9)
const sequence = fs.readFileSync('src/common/sequence.js','utf8').replace(/\bexport /g, '')
const { states, delays, framePath, stateIndex } = vm.runInNewContext(sequence + '\n;({ states, delays, framePath, stateIndex })')
assert.equal(states.join(), 'idle,thinking,working,waiting,done,interrupted')
for (const [i,state] of states.entries()) {
  for (const value of [state, {state}, JSON.stringify({state}), JSON.stringify(state)]) {
    assert.equal(stateIndex(value), i)
    assert.equal(stateIndex({ data: value }), i)
  }
  assert.equal(delays[i].length, 8)
  const hashes = new Set()
  for (let f=0;f<8;f++) {
    const bytes = fs.readFileSync('src'+framePath(i,f))
    const png = PNG.sync.read(bytes)
    assert.deepEqual([png.width, png.height],[192,490])
    assert(delays[i][f]>=80)
    hashes.add(createHash('sha256').update(bytes).digest('hex'))
    // Any luminous pixel must be inside the racetrack display footprint.
    for (let y=0;y<490;y++) for (let x=0;x<192;x++) {
      const p = 4*(x+192*y)
      if (Math.max(...png.data.subarray(p,p+3))<5) continue
      const dy = Math.max(95.5-y, 0, y-393.5)
      assert(Math.hypot(x-95.5,dy)<96)
    }
  }
  assert(hashes.size>=4)
}
const cyclic = {}
cyclic.data = cyclic
for (const bad of [null, 3, {}, cyclic, 'busy', 'WORKING', false, '__proto__', '{"state":"/../"}', '{bad', ' '.repeat(300)]) assert.equal(stateIndex(bad), -1)
console.log('OK — six modes, 48 PNGs, screen bounds, durations, input allowlist')

const page = fs.readFileSync('src/pages/Face/index.ux','utf8').split('<script>')[1].split('</script>')[0]
  .replace(/^import .+$/gm,'').replace('export default', 'const controls =')
const messages = []
const socket = {send: opts => messages.push(opts.data)}
const queue = new Map()
const attempts = []
let id = 0, now = 0
let respond = o => { if (o.keepScreenOn) o.success() }
const env = {
  Date: {now:()=>now},
  brightness: {setKeepScreenOn: opts => { attempts.push({opts,now}); respond(opts) }},
  interconnect: { instance: () => socket },
  setTimeout: (fn,ms)=>{assert(ms>0);queue.set(++id,{fn,ms,at:now+ms});return id},
  clearTimeout: token => queue.delete(token)
}
function loadPage(compiled) {
  if (!compiled) return vm.runInNewContext(sequence + '\n' + page + '\n;Object.assign(controls,controls.data)',env)
  const js = fs.readFileSync(compiled,'utf8').replace(/^export default function\(/, 'function init(')
  env.$app_require$ = name => {
    assert(['@app-module/system.interconnect','@app-module/system.brightness'].includes(name))
    return env[name.split('.').at(-1)]
  }
  const exports = {}, controls = {}
  vm.runInNewContext(js+'\n;init',env)(env,env,env,exports)
  exports.entry(controls)
  console.log('Executing the RPK page in a mock Vela runtime')
  return Object.assign(controls.default,controls.default.data)
}
const view = loadPage(process.argv[2])
function advance(ms) {
  const end = now + ms
  for (;;) {
    const tick = Array.from(queue.entries()).sort((a,b)=>a[1].at-b[1].at)[0]
    if (!tick || tick[1].at > end) break
    assert(queue.size <= 3)
    now = tick[1].at
    queue.delete(tick[0])
    tick[1].fn()
  }
  now = end
}
const green='#54FABA', quiet='#18303B', yellow='#FFC45D', red='#FF6A70'
view.onShow()
const firstHandler = socket.onmessage
view.onShow()
assert.equal(attempts.length,2,'a second onShow without onHide must immediately reapply the foreground request')
assert.equal(socket.onmessage,firstHandler)
assert.equal(messages[0].event,'show')
assert.equal(messages[0].light,'pending')
assert.equal(messages[0].v,9)
assert.equal(messages[0].phase,1)
assert.equal(messages.find(m=>m.event==='resume').reason,4)
assert.equal(messages.at(-1).ok,1)
assert.equal(view.lampColor,green)
for (let i=0;i<6;i++) {
  for (let f=0;f<8;f++) {
    assert.equal(view.picture,framePath(i,f))
    assert.equal(queue.size,2)
    advance(delays[i][f])
  }
  assert.equal(view.picture,framePath(i,0))
  view.cycle()
}
assert.equal(view.picture,framePath(0,0))
socket.onmessage({data:'{"state":"waiting"}'})
assert.equal(messages.at(-1).state,'waiting')
assert.equal(view.linkColor,green)
assert.equal(view.picture,framePath(3,0))
const count = attempts.length
for(let k=0;k<60;k++) {
  socket.onmessage({data:'waiting'})
  advance(500)
}
assert.equal(attempts.length-count,12)
assert.equal(messages.filter(m=>m.event==='state').length,61)
socket.onmessage(messages.at(-1))
socket.onmessage({data:'bad'})
assert.equal(messages.filter(m=>m.event==='state').length,61)
assert.equal(queue.size,3)
advance(104499)
assert.equal(view.linkColor,green)
advance(1)
assert.equal(view.linkColor,quiet)
assert.match(view.picture,/idle-/)
assert.equal(queue.size,2)
advance(12*60*60*1000)
assert.equal(queue.size,2)
assert.equal(view.lampColor,green)
assert(attempts.every(({opts,now},i)=>opts.keepScreenOn && (!i || now-attempts[i-1].now<=2500)))
assert(now-attempts.at(-1).now<=2500)
assert.equal(messages.filter(m=>m.event==='light').length,2)
const beats=messages.filter(m=>m.event==='beat')
assert(beats.length>=2880 && beats.length<2910)
assert(beats.at(-1).ok>17000 && beats.at(-1).frames>10000)
assert(messages.every((msg,i)=>msg.seq===i+1 && JSON.stringify(msg).length<=256))
console.log('OK - 12h simulated continuous foreground, no companion traffic, repeated messages and all frame timings')
socket.onmessage('working')
assert.match(view.picture,/working-/)
socket.onclose()
assert.equal(view.linkColor,quiet)
assert.match(view.picture,/idle-/)
advance(20000)
assert.equal(view.lampColor,green)
socket.onmessage('done')
assert.match(view.picture,/done-/)
const old=socket.onmessage
view.onHide()
view.onDestroy()
assert.equal(messages.at(-1).event,'hide')
assert.equal(messages.at(-1).reason,1)
assert.equal(socket.onmessage,null)
assert.equal(queue.size,0)
assert.equal(attempts.filter(a=>!a.opts.keepScreenOn).length,1)
const stopped=attempts.length
advance(60000)
assert.equal(attempts.length,stopped)
env.interconnect.instance=()=>{throw new Error('offline')}
respond=()=>{}
view.onShow()
const late=attempts.at(-1).opts
assert.equal(view.lampColor,yellow)
old('working')
assert.match(view.picture,/idle-/)
advance(180000)
assert.equal(attempts.length,stopped+73)
assert.equal(view.lampColor,yellow)
late.success()
assert.equal(view.lampColor,yellow)
respond=opts=>opts.fail({},203)
advance(2500)
assert.equal(view.lampColor,red)
respond=()=>{throw Error('transient failure')}
advance(2500)
assert.equal(view.lampColor,red)
respond=opts=>{opts.success();opts.fail({},203)}
env.interconnect.instance=()=>socket
advance(20000)
assert.equal(view.lampColor,green)
socket.onmessage('thinking')
assert.equal(view.linkColor,green)
assert.match(view.picture,/thinking-/)
respond=()=>{}
advance(5000)
assert.equal(view.lampColor,yellow)
socket.onmessage('working')
assert(messages.at(-1).pending>=1)
const stale=attempts.at(-1).opts
const pendingRefresh = Array.from(queue.values()).find(x=>x.ms===2500)
const lastPicture=view.picture
const beforeResume=attempts.length
const beforeResumeHandler=socket.onmessage
view.onShow()
assert.equal(attempts.length,beforeResume+1)
assert.equal(view.picture,lastPicture)
assert.equal(socket.onmessage,beforeResumeHandler)
assert.equal(view.linkColor,green)
assert.equal(queue.size,3)
pendingRefresh.fn()
stale.success()
assert.equal(attempts.length,beforeResume+1)
assert.equal(view.lampColor,yellow)
attempts.at(-1).opts.success()
assert.equal(view.lampColor,green)
assert.equal(queue.size,3)
console.log('OK - repeated onShow, no duplicate timers or listeners, stale requests discarded')
view.onHide()
assert.equal(attempts.at(-1).opts.keepScreenOn,false)
assert.equal(queue.size,0)
view.onShow()
stale.success()
assert.equal(view.lampColor,yellow)
attempts.at(-1).opts.fail({},203)
assert.equal(messages.at(-1).code,203)
assert.equal(view.lampColor,red)
respond=opts=>opts.success({value:-1,mode:-1})
advance(2500)
assert.equal(view.lampColor,red,'a negative result in the success callback must never be reported as held')
assert.equal(messages.at(-1).light,'failed')
assert.equal(messages.at(-1).code,-1)
assert(messages.at(-1).fail>=2)
respond=opts=>opts.success({value:0})
advance(2500)
assert.equal(view.lampColor,green)
respond=opts=>opts.success(-1)
advance(2500)
assert.equal(view.lampColor,red)
console.log('OK - negative foreground responses are errors, zero and ordinary success are accepted')
respond=()=>{}
socket.onmessage('working')
advance(2500)
const oldReply=attempts.at(-1).opts
const oldPoll=Array.from(queue.values()).find(x=>x.ms===2500)
const oldCount=attempts.length
now+=35000 // system suspends page timers but dispatches a new interconnect message
socket.onmessage('junk')
assert.equal(attempts.length,oldCount)
socket.onmessage('working')
assert.equal(attempts.length,oldCount+1,'valid state resumes requests when the app timers stall')
assert.equal(messages.at(-1).reason,6)
assert(messages.at(-1).gap>=35000)
assert(messages.some(m=>m.event==='gap' && m.gap>=35000))
assert.equal(view.lampColor,yellow)
oldPoll.fn()
oldReply.success()
assert.equal(view.lampColor,yellow)
for(let i=0;i<60;i++)socket.onmessage('working')
assert.equal(attempts.length,oldCount+1)
assert.equal(queue.size,3)
assert(Array.from(queue.values()).every(x=>x.at>now),'all suspended timers must be replaced')
attempts.at(-1).opts.success({value:0})
assert.equal(view.lampColor,green)
advance(2499)
assert.equal(attempts.length,oldCount+1)
advance(1)
assert.equal(attempts.length,oldCount+2)
console.log('OK - foreground timer stall, missed refresh, message recovery, stale response and burst suppression')
delete env.brightness.setKeepScreenOn
advance(5000)
assert.equal(messages.at(-1).light,'unsupported')
assert.equal(messages.at(-1).code,undefined)
socket.send = () => {throw new Error('no Bluetooth')}
socket.onmessage({data:'{"state":"done"}'})
assert.equal(view.linkColor,green)
view.onDestroy()
assert.equal(queue.size,0)
console.log('OK - disconnect, reconnect, missing/late/duplicate callbacks, exception, recovery, background release')
socket.send = opts => messages.push(opts.data)

// Visible milestones describe the animation scheduler only, never screen power.
const bars = () => [view.bar1,view.bar2,view.bar3,view.bar4,view.bar5]
const lit = () => bars().filter(x=>x===green).length
env.brightness.setKeepScreenOn=opts=>{attempts.push({opts,now}); if(opts.keepScreenOn)opts.success()}
view.onShow()
assert.deepEqual(bars(),Array(5).fill(quiet))
for(let k=1;k<=5;k++){
  advance(300000)
  assert.equal(lit(),k)
  assert.equal(queue.size,2)
}
assert.equal(view.lampColor,green)
advance(300000)
assert.deepEqual(bars(),Array(5).fill('#000000'))
view.onShow()
assert.deepEqual(bars(),Array(5).fill(quiet))
advance(300000)
assert.equal(lit(),1)
const orphan=Array.from(queue.entries()).find(pair=>pair[1].ms===2500)
queue.delete(orphan[0])
const prior=attempts.length
advance(4800)
assert.equal(attempts.length,prior+1,'animation repairs a lost foreground keep-awake timer')
assert.equal(queue.size,2)
orphan[1].fn()
assert.equal(attempts.length,prior+1)
assert.equal(lit(),1)
now+=35000
socket.onmessage('working')
assert.equal(lit(),0,'a 35-second gap invalidates accumulated animation time')
assert.equal(queue.size,3)
advance(300000)
assert.equal(lit(),1)
view.onHide()
const snapshot=messages.at(-1)
advance(45000)
view.onShow()
const resumed=messages.find(m=>m.event==='resume' && m.phase===snapshot.phase+1)
assert.equal(resumed.reason,1)
assert.equal(resumed.prev,snapshot.prev)
assert(resumed.gap>=45000 && resumed.ms===0 && resumed.frames===0)
assert.equal(lit(),0)
console.log('OK - 5/10/15/20/25 min markers, dim after 30, frame continuity, lost timer and visibility reset')
let exits=0
view.$app={exit(){exits++;view.onHide();view.onDestroy()}}
view.leave()
assert.equal(exits,1)
assert.equal(messages.at(-1).event,'exit')
assert.equal(messages.at(-1).reason,3)
assert.equal(queue.size,0)
assert.equal(attempts.at(-1).opts.keepScreenOn,false)
assert.equal(socket.onmessage,null)
assert.match(fs.readFileSync('src/pages/Face/index.ux','utf8'),/onlongpress="leave"/)
assert.equal(view.onBackPress,undefined)
console.log('OK - long press triggers app exit and releases lock request, system back not intercepted')

view.onShow()
for(const skin of [1,2,0]) {
  socket.onmessage({data:JSON.stringify({state:'thinking',skin})})
  assert.equal(view.picture,framePath(1,0,skin))
  assert.equal(messages.at(-1).skin,skin)
  for(let j=0;j<6;j++)for(let f=0;f<8;f++){
    const pic=PNG.sync.read(fs.readFileSync('src'+framePath(j,f,skin)))
    assert.equal(pic.width,192)
    assert.equal(pic.height,490)
  }
}
for(const bad of [true,'1',-1,8,'../test']) {
  socket.onmessage({data:{state:'idle',skin:bad}})
  assert.equal(messages.at(-1).skin,0)
}
console.log('PASS 144 frames, 3 skins and invalid selection')
