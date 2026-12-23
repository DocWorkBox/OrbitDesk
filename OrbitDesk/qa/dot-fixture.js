// QA only. A local, synthetic document with inert audio. No account, no devices,
// no permission grants and no real MediaStream source or media playback.
(() => {
  'use strict';
  if (location.origin !== 'https://orbit-fixture.invalid' || self!==top) return;
  const paired = '小米手环多功能桌搭01AF';
  const endpoint=(kind,label,deviceId)=>({kind,label,deviceId});
  const input=endpoint('audioinput','耳机式麦克风 ('+paired+' Hands-Free AG Audio) (Bluetooth)','qa-mic');
  const output=endpoint('audiooutput','扬声器 ('+paired+') (Bluetooth)','qa-speaker');
  const others=[
    endpoint('audioinput',input.label,'communications'),
    endpoint('audiooutput',output.label,'default'),
    endpoint('audioinput',input.label.replace('01AF','02AA'),'other-mic'),
    endpoint('audiooutput',output.label.replace('01AF','02AA'),'other-speaker'),
    endpoint('audiooutput','Display','screen')
  ];
  let listed=[...others,input,output],mode='SINGLE',result='LOADING',count=0,read=0,lists=0;
  const tracks=[],requests=[],outputs=[],plays=[],paused=new Set(),sinks=new WeakMap();
  let el,ctx,header,button,stream;
  class Track extends EventTarget {
    constructor(id) {super();this.id=id;this.stopped=false;this.kind='audio';tracks.push(this);}
    getSettings() {return {deviceId:this.id};}
    clone() {return new Track(this.id);}
    stop() {this.stopped=true;}
  }
  class Stream {
    constructor(id) {this.track=new Track(id);}
    getTracks() {return [this.track];}
    clone() {return new Stream(this.track.id);}
  }
  const media=Object.assign(new EventTarget(),{
    async enumerateDevices(){lists++;return listed.slice();},
    async getUserMedia(req){
      read++;
      const id=req.audio?.deviceId?.exact;
      if(req.video || req.audio?.advanced || req.audio?.groupId || id!=='qa-mic')throw Error('input');
      requests.push(id);
      return new Stream(mode==='FALLBACK'?'wrong':id);
    }
  });
  Object.defineProperty(navigator,'mediaDevices',{value:media});
  window.MediaStreamTrack=Track;
  window.MediaStream=Stream;
  const audio=HTMLMediaElement.prototype;
  Object.defineProperty(audio,'sinkId',{get(){return sinks.get(this)||'';},configurable:true});
  audio.setSinkId=async function(id){
    outputs.push(id);
    if(mode==='BLOCK')throw Error('output denied');
    if(id!=='qa-speaker')throw Error('route');
    sinks.set(this,id);
  };
  audio.play=async function(){
    if(this.sinkId!=='qa-speaker')throw Error('unrouted playback');
    plays.push(this.sinkId);
  };
  audio.pause=function(){paused.add(this);};
  // Exercise the engine's real silent AudioContext and statechange API.
  // The simulated sink setter never connects the graph to a physical output.
  const AC=window.AudioContext;
  if(AC?.prototype.setSinkId) {
    const descriptor=Object.getOwnPropertyDescriptor(AC.prototype,'sinkId');
    class SilentContext extends AC {
      constructor(opts){
        super({sinkId:{type:'none'}});
        if(descriptor.get.call(this).type!=='none')throw Error('context');
        if(typeof opts?.sinkId==='string') {
          outputs.push(opts.sinkId);
          sinks.set(this,opts.sinkId);
        }
      }
      get sinkId(){return sinks.get(this)||descriptor.get.call(this);}
      async setSinkId(id){
        if(this.state==='closed')throw Error('spent graph');
        if(id?.type==='none'){sinks.delete(this);return;}
        outputs.push(id);if(id!=='qa-speaker')throw Error('ctx');sinks.set(this,id);
      }
    }
    window.AudioContext=SilentContext;
    if(window.webkitAudioContext)window.webkitAudioContext=SilentContext;
  } else {
    result='NO_CONTEXT_ROUTING';
  }
  const tick=()=>new Promise(resolve=>setTimeout(resolve,8));
  async function init(){
    if(result!=='LOADING')return;
    try{
      header=document.getElementById('qa-name');
      button=document.getElementById('qa-call');
      el=document.createElement('audio');
      el.autoplay=true;
      ctx=new AudioContext();
      if(ctx.sinkId?.type!=='none'||el.autoplay){result='EARLY_OUTPUT';return;}
      try {await media.getUserMedia({audio:true}); result='EARLY_CAPTURE';return;}catch{}
      try {await el.play();result='EARLY_PLAY';return;}catch{}
      if(read||count||outputs.length||plays.length){result='EARLY_IO';return;}
      button.addEventListener('click',async()=>{
        count++;
        result='START';
        try{
          stream=await media.getUserMedia({audio:{deviceId:'default',advanced:[{deviceId:'other-mic'}],groupId:'elsewhere',echoCancellation:true}});
          stream.clone();stream.track.clone();
          await el.setSinkId('screen');
          await el.play();
          await ctx.setSinkId('screen');
          await tick();
          if(count!==1 || read!==1 || tracks.length!==3 || requests[0]!=='qa-mic' ||
             el.sinkId!=='qa-speaker'||ctx.sinkId!=='qa-speaker'||!el.autoplay||
             outputs.length<3||!outputs.every(id=>id==='qa-speaker')||
             plays.length!==1||plays[0]!=='qa-speaker') {
            result='BAD_ROUTE';return;
          }
          button.setAttribute('aria-label','结束通话');
          result='DUPLEX';
        }catch{result=tracks.length&&tracks.every(t=>t.stopped)?'REFUSED':'FAULT';}
      });
      result='IDLE';
    }catch{result='INIT_FAILURE';}
  }
  document.addEventListener('DOMContentLoaded',init,{once:true});
  window.__orbitLab=Object.freeze({
    result:()=>result,
    dormant:()=>!lists && !read && !count && !plays.length && !outputs.length?'DORMANT':'TOUCHED',
    untouched:()=>!read && !count && !plays.length?'UNTOUCHED':'TOUCHED',
    released:()=>tracks.length>0 && tracks.every(t=>t.stopped) && paused.has(el) &&
      !el.autoplay && ctx.state==='closed' ? 'CLOSED' : 'PENDING',
    set(name) {
      mode=name;
      switch(name) {
        case 'FADED':
          header.style.opacity='0';
          header.after(Object.assign(document.createElement('span'),{textContent:'小舟 ›'}));
          break;
        case 'GHOST':
          header.textContent='';
          const old=document.createElement('span');
          old.style.opacity='0';old.textContent='青禾 ›';header.append(old);
          header.after(Object.assign(document.createElement('span'),{textContent:'小舟 ›'}));
          break;
        case 'WRAPPER':
          const area=document.createElement('span');area.style.opacity='0';
          header.before(area);area.append(header);break;
        case 'DIM_CALL':button.style.opacity='0.02';break;
        case 'SPLIT':
          header.textContent='青';
          header.append(Object.assign(document.createElement('span'),{textContent:'禾 ›'}));break;
        case 'SWAP':header.textContent='小舟';break;
        case 'SINGLE':header.textContent='青禾 ›';break;
        case 'MISSING':listed=others;break;
        case 'DUPLICATE':listed=[...others,input,output,{...output,deviceId:'qa-clone'}];break;
        case 'LOST':listed=others;media.dispatchEvent(new Event('devicechange'));break;
        case 'SAME_GRAPH':
          if(result!=='FINISHED'||ctx.state==='closed'||ctx.sinkId?.type!=='none'||!paused.has(el)||el.autoplay||
             !tracks.every(t=>t.stopped)||!window.__orbitDock.parked())return 'DIRTY';
          count=read=lists=0;
          tracks.length=requests.length=outputs.length=plays.length=0;
          paused.clear();
          el=document.createElement('audio');
          el.autoplay=true;
          result='IDLE';
          break;
        case 'FRESH_MEDIA':
          if(result!=='FINISHED'||ctx.state!=='closed'||!paused.has(el)||el.autoplay||
             !tracks.every(t=>t.stopped)||window.__orbitDock.status()!=='IDLE')return 'DIRTY';
          count=read=lists=0;
          tracks.length=requests.length=outputs.length=plays.length=0;
          paused.clear();
          el=document.createElement('audio');
          el.autoplay=true;
          ctx=new AudioContext();
          if(ctx.sinkId?.type!=='none'||el.autoplay)return 'EARLY_IO';
          result='IDLE';
          break;
        case 'HANGUP':
          for(const track of tracks)track.stop();
          el.pause();
          button.setAttribute('aria-label','发起通话');
          result='FINISHED';
          break;
        case 'AMBIGUOUS':button.after(button.cloneNode(true));break;
        case 'SIDEBAR':button.remove();break;
        case 'OTHER':button.setAttribute('aria-label','与 小舟 通话');break;
        case 'DISABLED':button.disabled=true;break;
        case 'PUSH':history.pushState(null,'','/dots/other');break;
        case 'BLOCK':case 'FALLBACK':break;
        default:return 'UNKNOWN';
      }
      return 'OK';
    }
  });
})();
