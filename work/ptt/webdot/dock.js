// Audio policy for the dedicated, top-level Orbit Desk WebView2 only.
// No page content, storage, messages, microphone probes or network I/O.
(() => {
  'use strict';
  if (self !== top || location.origin !== 'https://chatgpt.com' || window.__orbitDock) return;
  const selected = '__ORBIT_DOCK_SUFFIX__';
  if (!/^[0-9A-F]{4}$/.test(selected)) return;

  const devices = navigator.mediaDevices;
  const get = devices?.getUserMedia?.bind(devices);
  const list = devices?.enumerateDevices?.bind(devices);
  const media = window.HTMLMediaElement?.prototype;
  const sink = media?.setSinkId;
  const play = media?.play;
  const pause = media?.pause;
  const tracks = new Set(), speakers = new Set(), contexts = new Set(), deferred = new Set();
  // Preserve the element's autoplay preference across calls, never its stream.
  const preferredAutoplay = new WeakSet();
  const auto = media && Object.getOwnPropertyDescriptor(media, 'autoplay');
  const fail = () => new DOMException('Dock unavailable', 'NotAllowedError');
  const live = token => active && token === epoch;
  const status = () => {
    // A WebRTC track can have ended before its queued event reaches this
    // document. A muted or disabled track can still become live again.
    if (!active) return state;
    for (const t of tracks) if (t.readyState === 'ended') tracks.delete(t);
    return tracks.size ? 'CAPTURE' : 'ARMED';
  };
  let state = 'IDLE', epoch = 0, active = false, pair = null;

  // Follow DotCallMeter's endpoint name policy. Windows exposes aliases for
  // the default and communications devices, which can change mid-call.
  function matches(d, kind) {
    if (d.kind !== kind || !d.deviceId || /^(default|communications)$/i.test(d.deviceId)) return false;
    const label = (d.label || '').normalize('NFKC').replace(/\s+/g, '').toUpperCase()
      .replace(/\((BLUETOOTH|蓝牙|BLUETOOTHAUDIO|BTHENUM|[A-F0-9]{4}:[A-F0-9]{4})\)$/,'');
    const input = kind === 'audioinput';
    const prefixes = input
      ? ['麦克风','耳机','头戴式耳机','耳麦','耳机麦克风','耳机式麦克风','MICROPHONE','HEADSET','HEADSETMICROPHONE']
      : ['耳机','扬声器','头戴式耳机','立体声','耳麦','HEADPHONES','HEADSET','SPEAKERS'];
    return ['', 'HANDS-FREE', 'HANDS-FREEAGAUDIO', '免提', 'HANDSFREE', 'STEREO'].some(tail => {
      if (input && tail === 'STEREO') return false;
      const name = '小米手环多功能桌搭' + selected + tail;
      return name === label || prefixes.some(prefix => label === prefix + '(' + name + ')');
    });
  }

  let details='NOT_TESTED';
  async function endpoints() {
    const all = await list();
    const input = all.filter(d => matches(d, 'audioinput'));
    const output = all.filter(d => matches(d, 'audiooutput'));
    function kindInfo(kind, matched){
      const values=all.filter(d=>d.kind===kind && !/^(default|communications)$/i.test(d.deviceId));
      if(matched.length>1)return 'MANY';
      if(matched.length===1)return 'OK';
      if(!values.length)return 'NONE';
      if(!values.some(d=>d.label))return 'HIDDEN';
      if(values.some(d=>d.label.includes(selected)))return 'FORMAT';
      return 'ABSENT';
    }
    details=kindInfo('audioinput',input)+'_'+kindInfo('audiooutput',output);
    if (input.length !== 1 || output.length !== 1) return null;
    return {mic:input[0].deviceId, speaker:output[0].deviceId};
  }
  function stop(track) { try { track.stop(); } catch {} }
  function close(context) { try { context.close().catch(() => {}); } catch {} }
  function hush(el) { try { pause.call(el); } catch {} }
  let parking = false, pinning = 0;
  function reset(reason, keepGraph=false) {
    parking=false;
    ++epoch;
    active = false;
    state = reason;
    pair = null;
    for (const t of tracks) stop(t);
    for (const el of speakers) {
      if (auto?.set) auto.set.call(el, false);
      hush(el);
    }
    if (!keepGraph) for (const c of contexts) close(c);
    tracks.clear();
    speakers.clear();
    if (!keepGraph) contexts.clear();
    deferred.clear();
    return state;
  }
  // A site can keep its AudioContext in a singleton. close() is irreversible:
  // the next call can open a mic briefly and still fail to build its graph.
  // Only a user-ended, drained call may retain it, with NO physical sink.
  function park() {
    if (!active || status()!=='ARMED' || waiting || pinning || contexts.size>6) {
      reset('ERROR');
      return false;
    }
    reset('IDLE',true);
    const token=epoch;
    parking=true;
    Promise.all([...contexts].map(async ctx=>{
      if (ctx.state==='closed') { contexts.delete(ctx); return; }
      if (ctx.sinkId?.type!=='none') await contextSink.call(ctx,{type:'none'});
      if (ctx.state==='closed') { contexts.delete(ctx); return; }
      if (ctx.sinkId?.type!=='none') throw fail();
    })).then(()=>{
      if (epoch===token) parking=false;
    }).catch(()=>{
      if (epoch===token) reset('ERROR');
    });
    return true;
  }
  async function prepare() {
    if (parking || active || state === 'BUSY') return status();
    if (!list || !get || !sink || !play || !pause || !installed) return reset('ERROR');
    const token = ++epoch;
    state = 'BUSY';
    pair = null;
    try {
      const found = await endpoints();
      if (token !== epoch) return status();
      if (!found) return reset('OFFLINE');
      // Check that selecting this output is actually allowed, without playing
      // anything. The host grants permission only through the user's setup.
      const probe = document.createElement('audio');
      await sink.call(probe, found.speaker);
      if (token !== epoch) return status();
      if (probe.sinkId !== found.speaker) return reset('ERROR');
      pair = found;
      return state = 'READY';
    } catch {
      return token === epoch ? reset('ERROR') : status();
    }
  }
  async function current(token) {
    const found = await endpoints().catch(() => null);
    if (epoch !== token) return false;
    if (!pair || !found || found.mic !== pair.mic || found.speaker !== pair.speaker) {
      reset('OFFLINE');
      return false;
    }
    return true;
  }
  function recordTrack(t) {
    tracks.add(t);
    t.addEventListener('ended', () => tracks.delete(t), {once:true});
    const nativeStop = t.stop.bind(t);
    t.stop = () => { tracks.delete(t); nativeStop(); };
  }
  // Only bounded states cross the app boundary. No labels, messages, device
  // identifiers, recorded audio or page content are part of a diagnosis.
  let waiting = 0, captureState = 'NOT_ASKED';
  const parked = () => installed && !active && state === 'IDLE' && !pair &&
    !parking && !pinning && !waiting && !tracks.size && !speakers.size &&
    [...contexts].every(c=>c.state==='closed' || c.sinkId?.type==='none');
  async function capture(request) {
    const token = epoch;
    if (!active || !request?.audio || request.video) throw fail();
    const {advanced, groupId, deviceId, mandatory, optional, ...constraints} =
      typeof request.audio === 'object' ? request.audio : {};
    ++waiting;
    captureState = 'PENDING';
    const start = Date.now();
    try {
      if (!await current(token) || !live(token)) throw fail();
      const selected = pair.mic;
      const open = () => get({audio:{...constraints, deviceId:{exact:selected}}, video:false});
      let stream;
      try { stream = await open(); }
      catch (error) {
        // Bluetooth may still be retiring the wake reader. Retry the same
        // pending input only. No new call click, permission prompt or fallback.
        if (error?.name !== 'NotReadableError' || !live(token) || tracks.size || waiting!==1 ||
            Date.now()-start<0 || Date.now()-start>700) throw error;
        await new Promise(done => setTimeout(done,180));
        if (!live(token) || !await current(token) || !live(token) || selected!==pair.mic ||
            tracks.size || waiting!==1 || Date.now()-start<0 || Date.now()-start>1000) throw error;
        stream = await open();
      }
      try {
        const incoming = stream.getTracks();
        if (!live(token) || incoming.length !== 1 || incoming[0].kind !== 'audio' ||
            incoming[0].getSettings().deviceId !== selected) throw fail();
        recordTrack(incoming[0]);
        captureState = 'OPENED';
        return stream;
      } catch {
        for (const track of stream.getTracks()) stop(track);
        if (live(token)) reset('ERROR');
        throw fail();
      }
    } catch (error) {
      if (live(token)) captureState = error?.name==='NotAllowedError' ? 'DENIED' :
        error?.name==='NotFoundError' ? 'MISSING' : error?.name==='NotReadableError' ? 'BUSY' : 'FAILED';
      throw error;
    } finally { --waiting; }
  }

  async function route(element, token) {
    if (!live(token)) throw fail();
    const id = pair.speaker;
    try {
      if (element.sinkId !== id) await sink.call(element, id);
      if (!live(token) || element.sinkId !== id) throw fail();
      speakers.add(element);
    } catch {
      if (live(token)) reset('ERROR');
      throw fail();
    }
  }
  function pinContext(context, token, nativeSet) {
    const id = pair.speaker;
    ++pinning;
    return Promise.resolve().then(async () => {
      if (!live(token)) throw fail();
      if (context.sinkId !== id) await nativeSet.call(context, id);
      if (!live(token) || context.sinkId !== id) throw fail();
    }).catch(() => {
      close(context);
      if (live(token)) reset('ERROR');
      throw fail();
    }).finally(()=>{ --pinning; });
  }
  const AC = window.AudioContext || window.webkitAudioContext;
  const contextSink = AC?.prototype.setSinkId;
  function autoplay(el, enabled) {
    auto.set.call(el, false);
    if (enabled) preferredAutoplay.add(el); else preferredAutoplay.delete(el);
    if (!enabled) { deferred.delete(el); return; }
    deferred.add(el);
    if (!active) return;
    const token = epoch;
    route(el, token).then(() => {
      if (live(token) && deferred.delete(el)) auto.set.call(el, true);
    }).catch(() => {});
  }
  function arm() {
    if (active || state !== 'READY' || !pair || waiting) return false;
    captureState = 'NOT_ASKED';
    active = true;
    for (const el of deferred) autoplay(el, true);
    for (const c of contexts) {
      if (c.state !== 'closed') pinContext(c, epoch, contextSink).catch(() => {});
    }
    return true;
  }
  function install() {
    if (!get || !list || !sink || !play || !pause) return false;
    devices.getUserMedia = capture;
    for (const name of ['getUserMedia','webkitGetUserMedia','mozGetUserMedia']) {
      if (typeof navigator[name] === 'function') {
        navigator[name] = (opts, ok, no) => { capture(opts).then(ok, no); };
      }
    }
    for (const type of [window.MediaStream, window.MediaStreamTrack]) {
      const clone = type?.prototype.clone;
      if (!clone) continue;
      type.prototype.clone = function (...args) {
        const result = clone.apply(this, args);
        if (active && (tracks.has(this) || this.getTracks?.().some(t => tracks.has(t)))) {
          for (const t of result.getTracks?.() || [result]) {
            if (t.kind === 'audio' && t.getSettings().deviceId === pair.mic) recordTrack(t);
          }
        }
        return result;
      };
    }
    devices.addEventListener('devicechange', () => { if (pair) void current(epoch); });
    window.addEventListener('pagehide', () => reset('IDLE'));
    media.setSinkId = function () { return route(this, epoch); };
    media.play = async function () {
      const token = epoch;
      await route(this, token);
      if (!live(token)) throw fail();
      return play.call(this);
    };
    // Native autoplay (e.g. a WebRTC srcObject) need not call play().
    if (auto?.set && auto.configurable) {
      Object.defineProperty(media, 'autoplay', {...auto, set(value) {
        autoplay(this, value);
      }});
      const stream = Object.getOwnPropertyDescriptor(media, 'srcObject');
      if (stream?.set && stream.configurable) {
        Object.defineProperty(media, 'srcObject', {...stream, set(source) {
          // Handles markup / React setting the attribute instead of the property.
          if (source && (auto.get?.call(this) || preferredAutoplay.has(this))) autoplay(this, true);
          stream.set.call(this, source);
        }});
      }
    }
    document.addEventListener('play', e => {
      const el = e.target;
      if (!(el instanceof window.HTMLMediaElement)) return;
      if (!active || el.sinkId !== pair.speaker) {
        hush(el);
        if (active) el.play().catch(() => {});
      } else speakers.add(el);
    }, true);
    if (AC) {
      if (contextSink) AC.prototype.setSinkId = function () {
        return active ? pinContext(this, epoch, contextSink) : Promise.reject(fail());
      };
      const Routed = class extends AC {
        constructor(options) {
          // Never instantiate a context using the OS default device.
          if (!contextSink) throw fail();
          super({...options, sinkId:active ? pair.speaker : {type:'none'}});
          if (active ? this.sinkId !== pair.speaker : this.sinkId?.type !== 'none') {
            close(this);
            throw fail();
          }
          contexts.add(this);
          this.addEventListener('statechange', () => {
            if (this.state === 'closed') contexts.delete(this);
          });
        }
      };
      if (window.AudioContext) window.AudioContext = Routed;
      if (window.webkitAudioContext) window.webkitAudioContext = Routed;
    }
    return true;
  }
  let installed = false;
  try { installed = install(); } catch { state = 'ERROR'; }
  Object.defineProperty(window, '__orbitDock', {
    value:Object.freeze({prepare, status, arm, park, parked, captureState:()=>captureState, detail:()=>details, disarm:() => reset('IDLE')})
  });
})();
