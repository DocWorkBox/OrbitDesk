// Local studio for the closed, application-owned model. No external resources.
import * as T from './three/three.module.min.js';
import {GLTFLoader} from './three/GLTFLoader.js';

const clamp=(n,min=0,max=1)=>Math.min(max,Math.max(min,n));
const tau=Math.PI*2;
const shade={
  yellow:{HelmetPaint:[0xffcb00,.035,.227],BodyPaint:[0x505053,.54,.345],RacingStripe:[0x17171b,.18,.265]},
  silver:{HelmetPaint:[0xd0d2d5,.64,.253],BodyPaint:[0xd3d4d6,.67,.309],RacingStripe:[0xffcc12,.135,.244]}
};
const need=ok=>{if(!ok)throw new Error('MODEL_DATA');};

function validate(data){
  need(data instanceof ArrayBuffer && data.byteLength>28 && data.byteLength<10*1024*1024);
  const f=new DataView(data),u32=n=>f.getUint32(n,true);
  need(u32(0)===0x46546c67 && u32(4)===2 && u32(8)===data.byteLength && u32(16)===0x4e4f534a);
  const start=u32(12)+20;
  need(start+8<data.byteLength && u32(start+4)===0x004e4942 && start+8+u32(start)===data.byteLength);
  const json=JSON.parse(new TextDecoder().decode(new Uint8Array(data,20,start-20)));
  need(json.asset.version==='2.0' && json.buffers.length===1 && json.buffers[0].uri===undefined &&
    Math.abs(json.buffers[0].byteLength-u32(start))<=3 && json.images.length<=12 &&
    json.images.every(img=>img.mimeType==='image/png' && img.uri===undefined && Number.isInteger(img.bufferView)) &&
    json.textures.every(t=>Number.isInteger(t.source) && json.images[t.source]) &&
    (json.extensionsUsed||[]).every(k=>['KHR_materials_clearcoat','KHR_materials_ior'].includes(k)));
}
const decodePNG=blob=>createImageBitmap(blob,{colorSpaceConversion:'none',premultiplyAlpha:'none'});
export async function parseModel(data,decode=decodePNG){
  validate(data);
  const manager=new T.LoadingManager();
  manager.setURLModifier(()=>{throw new Error('MODEL_EXTERNAL');});
  const loader=new GLTFLoader(manager);
  // Read the six PNG buffer views directly. An unmodified GLTFLoader would
  // fetch object URLs. The desktop WebView intentionally has connect-src none.
  const images=new Set();
  loader.register(parser=>({
    name:'OrbitMemoryImages',
    async loadTexture(index){
      const t=parser.json.textures[index], img=parser.json.images[t.source];
      const bytes=await parser.getDependency('bufferView',img.bufferView);
      const image=await decode(new Blob([bytes],{type:'image/png'}));
      images.add(image);
      const map=new T.Texture(image);
      map.name=t.name;map.flipY=false;map.needsUpdate=true;
      map.wrapS=map.wrapT=T.RepeatWrapping;map.anisotropy=4;
      return map;
    }
  }));
  const {scene}=await loader.parseAsync(data,'');
  const pivot=scene.getObjectByName('VisorPivot'),display=scene.getObjectByName('Display');
  need(pivot && pivot.getObjectByName('Visor') && display?.isMesh && display.geometry.attributes.uv);
  const paints={},materials=new Set(),textures=new Set(),geometry=new Set();
  scene.traverse(node=>{
    if(!node.isMesh)return;
    const mat=node.material;
    if(shade.yellow[mat.name])paints[mat.name]=mat;
    geometry.add(node.geometry);materials.add(mat);
    for(const value of Object.values(mat))if(value?.isTexture)textures.add(value);
    if(mat.transparent){
      mat.depthWrite=false;
      node.renderOrder=mat.name==='DisplayGlass'?1:mat.name==='VisorGlass'?2:3;
      if(mat.name==='VisorGlass' || mat.name==='VisorRim'){
        const rim=mat.name==='VisorRim';
        mat.side=T.DoubleSide;
        mat.forceSinglePass=true;
        mat.onBeforeCompile=shader=>{
          shader.fragmentShader=shader.fragmentShader.replace('#include <opaque_fragment>',`
            float edge = pow(1.0 - abs(dot(normalize(vViewPosition),normal)), 3.6);
            vec3 reflected = reflectedLight.directSpecular + reflectedLight.indirectSpecular;
            float gleam = dot(reflected,vec3(.299,.587,.114));
            float intensity = clamp(gleam * 1.25,0.0,.62);
            diffuseColor.a = clamp(diffuseColor.a + edge * ${rim?'.51':'.62'} + intensity,0.,.86);
            outgoingLight = reflected * 2.6 + vec3(.60,.74,.96) * (.028 + edge * .33);
            #include <opaque_fragment>
          `);
        };
        mat.customProgramCacheKey=()=>rim?'orbit-rim':'orbit-visor';
      }
    }
  });
  need(Object.keys(paints).length===3);
  return {scene,pivot,display,paints,
    setCover(t){pivot.rotation.x=clamp(t)*Math.PI/2;},
    setFinish(id){
      for(const [name,[color,metal,rough]] of Object.entries(id==='silver'?shade.silver:shade.yellow)){
        const mat=paints[name];mat.color.setHex(color);mat.metalness=metal;mat.roughness=rough;
      }
    },
    dispose(){
      for(const group of [geometry,materials,textures])for(const item of group)item.dispose();
      for(const img of images)img.close?.();
    }
  };
}
export function screenPose(w,h,dpr){
  const k=Math.min(2.25,Math.max(dpr,1.35),1800/Math.max(1,w,h));
  return {width:Math.max(1,Math.round(w*k)),height:Math.max(1,Math.round(h*k))};
}
export function drawFrame(ctx,img){
  if(!img || img.hidden){ctx.fillStyle='black';ctx.fillRect(0,0,490,192);return true;}
  if(!img.complete || img.naturalWidth!==192 || img.naturalHeight!==490)return false;
  ctx.save();ctx.fillStyle='black';ctx.fillRect(0,0,490,192);
  ctx.translate(0,192);ctx.rotate(-Math.PI/2);ctx.drawImage(img,0,0,192,490);ctx.restore();
  return true;
}
export function turnPose(progress){
  const t=clamp(progress);
  return tau*t*t*(3-2*t);
}

// Window-shaped emitters and a cool overhead sweep. Generate the small
// equirectangular studio once and let Three prefilter the material roughness.
function lighting(renderer){
  const w=512,h=256,px=new Float32Array(w*h*4);
  const panels=[
    [-.98,.58,.52,.52,3.4,1,.96,.91],
    [.78,.40,.38,.77,2.4,.97,.985,1],
    [1.92,.32,.20,.84,6.9,.74,.86,1],
    [-1.90,.20,.12,.92,6,.95,.97,1],
    [.1,1.32,2.9,.29,3.2,1,1,1],
    [3,.45,.75,.51,3.8,.72,.84,1],
    [0,-.64,1.21,.10,.4,1,.94,.91]
  ];
  for(let y=0;y<h;y++){
    const phi=((y+.5)/h-.5)*Math.PI;
    for(let x=0;x<w;x++){
      const theta=Math.PI/2-((x+.5)/w-.5)*tau;
      const i=(y*w+x)*4;
      const sky=.078+Math.max(0,Math.sin(phi))*.28;
      px[i]=sky;px[i+1]=sky;px[i+2]=sky*1.05;px[i+3]=1;
      for(const [a,b,u,v,power,r,g,bl] of panels){
        const dx=Math.abs(((theta-a+tau*2+Math.PI)%tau)-Math.PI)/u,dy=Math.abs(phi-b)/v;
        if(dx>=1.6 || dy>=1.6)continue;
        const f=power*Math.exp(-(dx**8+dy**10));
        px[i]+=f*r;px[i+1]+=f*g;px[i+2]+=f*bl;
      }
    }
  }
  const ibl=new T.DataTexture(px,w,h,T.RGBAFormat,T.FloatType);
  ibl.mapping=T.EquirectangularReflectionMapping;ibl.needsUpdate=true;
  const gen=new T.PMREMGenerator(renderer);
  try{return gen.fromEquirectangular(ibl);}finally{ibl.dispose();gen.dispose();}
}

function addLight(scene,color,level,x,y,z){
  const light=new T.DirectionalLight(color,level);
  light.position.set(x,y,z);scene.add(light);
}
function seat(){
  const shadow=new T.Mesh(new T.PlaneGeometry(.17,.122),new T.ShaderMaterial({
    vertexShader:'varying vec2 pos;void main(){pos=uv*2.-1.;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
    fragmentShader:`varying vec2 pos;
      void main(){
        float r=dot(pos,pos);
        float glow=smoothstep(.04,.19,r)*exp(-r*6.);
        float base=(.16*exp(-r*4.)+glow*.46)*(1.-smoothstep(.62,1.,r));
        gl_FragColor=vec4(vec3(.25,.29,.37),base);
      }`,transparent:true,depthWrite:false
  }));
  shadow.rotation.x=-Math.PI/2;shadow.position.y=-.0461;
  return shadow;
}
function disposeMaterial(mesh){
  mesh.geometry.dispose();mesh.material.dispose();
}
export async function mount(data){
  const $=id=>document.getElementById(id);
  const home=$('dock-model'),small=$('pack-model'),modal=$('model-stage'),large=$('model-space');
  const tools=$('model-actions');
  if(home.dataset.model==='live' || !window.WebGL2RenderingContext || !window.createImageBitmap)return;
  const canvas=document.createElement('canvas');
  canvas.className='dock-canvas';canvas.tabIndex=0;canvas.draggable=false;
  canvas.setAttribute('role','group');
  canvas.setAttribute('aria-label','桌搭三维模型。拖动或按方向键旋转，Home 键回到正面，空格键开合面罩。');
  canvas.setAttribute('aria-keyshortcuts','ArrowLeft ArrowRight ArrowUp ArrowDown Home Space');
  const context=canvas.getContext('webgl2',{alpha:true,antialias:true,powerPreference:'low-power',preserveDrawingBuffer:false});
  if(!context)return;
  const rig=await parseModel(data);
  const renderer=new T.WebGLRenderer({canvas,context,alpha:true,antialias:true});
  renderer.setClearColor(0x000000,0);
  renderer.toneMapping=T.NeutralToneMapping;renderer.toneMappingExposure=1;
  renderer.outputColorSpace=T.SRGBColorSpace;
  const scene=new T.Scene(),pitch=new T.Group(),heading=new T.Group();
  scene.add(pitch);pitch.add(heading);heading.add(rig.scene);rig.scene.position.y=-.046;
  const glow=seat();pitch.add(glow);
  const env=lighting(renderer);scene.environment=env.texture;scene.environmentIntensity=.95;
  addLight(scene,0xfff7eb,1.37,-2,3.3,3.1);
  addLight(scene,0xeaf3ff,.62,2,1,2);
  addLight(scene,0xe1eeff,1.54,2,1,-2.2);
  const camera=new T.PerspectiveCamera(26,1,.008,1);
  const eyes=document.createElement('canvas');eyes.width=490;eyes.height=192;
  const ctx=eyes.getContext('2d',{alpha:false});
  const screen=new T.CanvasTexture(eyes);
  screen.colorSpace=T.SRGBColorSpace;screen.flipY=false;screen.anisotropy=Math.min(8,renderer.capabilities.getMaxAnisotropy());
  const unlit=new T.MeshBasicMaterial({map:screen,toneMapped:false});
  rig.display.material=unlit;
  const motion=matchMedia('(prefers-reduced-motion: reduce)');
  const listener=new AbortController();
  const on=(el,event,fn,opts={})=>el.addEventListener(event,fn,{...opts,signal:listener.signal});
  const pose={yaw:-.21,tilt:.052,cover:0,zoom:1};
  let rest={...pose}, tween=null, drag=null, host=null, frame=0, dead=false, color=null;
  let visible=true, lastSize='', artDirty=true;
  const thumb=()=>host===small;
  const giant=()=>host===large;
  const closed=()=>rest.cover===1;
  function invalidate(){if(!dead && !frame && host && visible && !document.hidden)frame=requestAnimationFrame(render);}
  function stop(){
    if(dead)return;
    dead=true;cancelAnimationFrame(frame);
    resize.disconnect();updates.disconnect();intersect.disconnect();listener.abort();
    if(modal.open)modal.close();
    for(const el of [home,small,large]){el.classList.remove('in-3d');el.dataset.model='fallback';}
    tools.hidden=true;
    canvas.remove();screen.dispose();unlit.dispose();disposeMaterial(glow);env.dispose();rig.dispose();renderer.dispose();
  }
  function render(now){
    frame=0;
    if(dead || !visible || document.hidden || !host)return;
    try{
      if(tween){
        const t=clamp((now-tween.at)/tween.ms),f=turnPose(t)/tau;
        for(const name in rest)pose[name]=tween.start[name]+(rest[name]-tween.start[name])*f;
        if(t>=1){tween=null;pose.yaw=rest.yaw=Math.atan2(Math.sin(rest.yaw),Math.cos(rest.yaw));}
        else invalidate();
      }
      const {width:w,height:h}=host.getBoundingClientRect();
      if(w<4||h<4)return;
      const {width,height}=screenPose(w,h,window.devicePixelRatio||1);
      const dimensions=width+'x'+height;
      if(lastSize!==dimensions){
        lastSize=dimensions;
        renderer.setSize(width,height,false);camera.aspect=w/h;camera.updateProjectionMatrix();
      }
      if(artDirty){
        artDirty=false;
        if(drawFrame(ctx,$(thumb()?'preview-eyes':'dock-eyes')))screen.needsUpdate=true;
      }
      const finish=$('finish-silver').getAttribute('aria-pressed')==='true'?'silver':'yellow';
      if(color!==finish){
        color=finish;rig.setFinish(finish);
        for(const k of ['silver','yellow'])$('model-'+k).setAttribute('aria-pressed',String(k===finish));
      }
      camera.position.z=(giant() ? .241 : .252)*Math.max(1,.83/camera.aspect)/(giant()?pose.zoom:1);
      heading.rotation.y=thumb()?0:pose.yaw;pitch.rotation.x=thumb() ? .03 : pose.tilt;
      rig.setCover(thumb()?0:pose.cover);
      glow.visible=pose.tilt>-.05 || thumb();
      renderer.render(scene,camera);
      host.classList.add('in-3d');host.dataset.model='live';tools.hidden=false;
      canvas.dataset.kind=color;canvas.dataset.angle=Math.round(heading.rotation.y*180/Math.PI);
      canvas.dataset.cover=Math.round(rig.pivot.rotation.x*180/Math.PI);
    }catch{stop();}
  }
  function updateLabels(){
    for(const button of [$('model-visor'),$('stage-visor')]){
      button.textContent=closed()?'升起面罩':'放下面罩';
      button.setAttribute('aria-pressed',String(closed()));
    }
    $('model-turn').textContent=motion.matches?'转动 90°':'旋转一周';
    $('model-zoom').value=String(Math.round(100*rest.zoom));
  }
  function move(changes,ms=350){
    rest={...rest,...changes};
    rest.tilt=clamp(rest.tilt,-1.48,1.48);rest.zoom=clamp(rest.zoom,1,1.75);
    if(!ms || motion.matches){
      Object.assign(pose,rest);
      pose.yaw=rest.yaw=Math.atan2(Math.sin(rest.yaw),Math.cos(rest.yaw));
      tween=null;
    }else tween={start:{...pose},at:performance.now(),ms};
    updateLabels();invalidate();
  }
  function reset(){
    move({yaw:pose.yaw-Math.atan2(Math.sin(pose.yaw),Math.cos(pose.yaw)),tilt:.03,zoom:1});
  }
  function cover(){move({cover:closed()?0:1,yaw:pose.yaw,tilt:pose.tilt},720);}
  function zoom(delta){if(giant())move({zoom:pose.zoom+delta},0);}
  const intersect=new IntersectionObserver(es=>{for(const entry of es)if(entry.target===host){visible=entry.isIntersecting;invalidate();}});
  const resize=new ResizeObserver(invalidate);
  function attach(){
    const next=modal.open?large:!$('overview').hidden?home:!$('faces').hidden?small:null;
    if(host===next)return;
    if(host){host.classList.remove('in-3d');resize.unobserve(host);intersect.unobserve(host);}
    drag=null;tween=null;rest={...pose,cover:rest.cover};
    pose.cover=rest.cover;
    host=next;artDirty=true;
    if(!host){canvas.remove();return;}
    visible=true;
    if(thumb()){canvas.tabIndex=-1;canvas.setAttribute('aria-hidden','true');}
    else {canvas.tabIndex=0;canvas.removeAttribute('aria-hidden');}
    host.append(canvas);resize.observe(host);intersect.observe(host);
    updateLabels();invalidate();
  }
  const updates=new MutationObserver(records=>{
    for(const r of records){
      if(r.target===$('overview') || r.target===$('faces'))attach();
      else if(r.target.tagName==='IMG')artDirty=true;
    }
    invalidate();
  });
  for(const item of [$('overview'),$('faces'),$('preview-eyes'),$('dock-eyes')]){
    updates.observe(item,{attributes:true,attributeFilter:['hidden']});
    if(item.tagName==='IMG')on(item,'load',()=>{if((item.id==='preview-eyes')===thumb()){artDirty=true;invalidate();}});
  }
  updates.observe($('finish-silver'),{attributes:true,attributeFilter:['aria-pressed']});
  on(canvas,'webglcontextlost',stop);
  on(window,'pagehide',event=>{if(!event.persisted)stop();});
  on(document,'visibilitychange',()=>{if(document.hidden){drag=null;return;}artDirty=true;attach();invalidate();});
  on(window,'resize',invalidate);
  on(motion,'change',()=>{move({},0);});
  on(canvas,'pointerdown',e=>{
    if(e.button!==0 || !e.isPrimary || thumb())return;
    canvas.setPointerCapture(e.pointerId);drag={x:e.clientX,y:e.clientY,id:e.pointerId};
    canvas.classList.add('moving');
  });
  on(canvas,'pointermove',e=>{
    if(!drag || e.pointerId!==drag.id)return;
    const k=tau/Math.max(230,Math.min(canvas.clientWidth,canvas.clientHeight)*1.2);
    move({yaw:pose.yaw+(e.clientX-drag.x)*k,tilt:pose.tilt+(e.clientY-drag.y)*k},0);
    drag.x=e.clientX;drag.y=e.clientY;
  });
  on(canvas,'lostpointercapture',()=>{drag=null;canvas.classList.remove('moving');});
  on(canvas,'dblclick',reset);
  on(canvas,'wheel',e=>{
    if(!giant() || e.ctrlKey || !e.deltaY)return;
    e.preventDefault();zoom(-Math.sign(e.deltaY)*.075);
  },{passive:false});
  on(canvas,'keydown',e=>{
    if(e.ctrlKey || e.metaKey || e.altKey)return;
    let step=(e.shiftKey?90:15)*Math.PI/180;
    switch(e.key){
      case 'ArrowRight':move({yaw:pose.yaw+step},0);break;
      case 'ArrowLeft':move({yaw:pose.yaw-step},0);break;
      case 'ArrowUp':move({tilt:pose.tilt+step},0);break;
      case 'ArrowDown':move({tilt:pose.tilt-step},0);break;
      case 'Home':reset();break;
      case ' ':if(!e.repeat)cover();break;
      case '+':case '=':zoom(.1);break;
      case '-':zoom(-.1);break;
      default:return;
    }
    e.preventDefault();
  });
  on($('model-open'),'click',()=>{
    modal.showModal();attach();canvas.focus({preventScroll:true});
  });
  on($('model-close'),'click',()=>modal.close());
  on(modal,'close',()=>{attach();$('model-open').focus({preventScroll:true});});
  on($('model-turn'),'click',()=>move({yaw:pose.yaw+(motion.matches?tau/4:tau),tilt:pose.tilt},3550));
  on($('model-reset'),'click',reset);
  on($('model-visor'),'click',cover);on($('stage-visor'),'click',cover);
  on($('model-zoom'),'input',e=>move({zoom:Number(e.target.value)/100},0));
  for(const id of ['silver','yellow'])on($('model-'+id),'click',()=>$('finish-'+id).click());
  attach();
}
