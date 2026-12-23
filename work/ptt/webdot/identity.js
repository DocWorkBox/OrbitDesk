// Only fixed codes leave this script. When used in the call view, the local
// continuation consumes the verified controls in this same JavaScript turn.
((nickname, onHeader) => {
  if (location.origin!=='https://chatgpt.com' || self!==top) return 'OTHER';
  const normalized=v=>String(v||'').normalize('NFC').trim().replace(/\s+/g,' ').toLowerCase();
  if(typeof nickname!=='string'||!nickname.trim()||nickname.length>64||
      /[\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/.test(nickname))return 'INVALID_NAME';
  const chosen=normalized(nickname);
  const excluded='article,aside,nav,footer,[data-message-id],[role="menu"],[role="dialog"],[role="log"],[aria-hidden="true"],[hidden],[inert],[data-testid*="sidebar"]';
  // A fading page can still have layout, text and a generic call button.
  // Cache computed opacity only within this synchronous header check.
  const painted=new WeakMap();
  const opacity=(node,depth=0)=>{
    if(!node)return 1;
    if(depth>96)return 0;
    if(painted.has(node))return painted.get(node);
    const style=getComputedStyle(node);
    const own=Number(style.opacity??1);
    const value=style.display==='none'||style.visibility!=='visible'||style.contentVisibility==='hidden'||
        !(own>0.05)?0:own*opacity(node.parentElement,depth+1);
    painted.set(node,value);
    return value;
  };
  const readable=node=>{
    if(!node.childElementCount)return node.textContent||'';
    let remaining=64, value='';
    const walk=(element,depth)=>{
      if(depth>10||!element.childNodes)return false;
      for(const child of element.childNodes){
        if(--remaining<0)return false;
        if(child.nodeType===3)value+=child.nodeValue||'';
        else if(child.nodeType===1&&opacity(child)>0.05&&!child.matches?.(excluded)){
          if(child.childElementCount){if(!walk(child,depth+1))return false;}
          else value+=child.textContent||'';
        }
        if(value.length>512)return false;
      }
      return true;
    };
    return walk(node,0)?value:null;
  };
  const nearTop = e => {
    if(e.closest(excluded)) return false;
    const r=e.getBoundingClientRect();
    const center=r.left+r.width/2;
    return r.height>0 && r.width>0 && r.top>=-10 && r.bottom>0 && r.bottom<=230 &&
      center>innerWidth*.26 && center<innerWidth && opacity(e)>0.05;
  };
  const phone = [...document.querySelectorAll('button,[role=button]')].filter(b=>{
    if(!nearTop(b)||b.disabled||b.getAttribute('aria-disabled')==='true')return false;
    let ok=/^(?:dot-call-button|start-dot-call|dot-start-call-button)$/.test(normalized(b.getAttribute('data-testid')));
    const label=b.childElementCount&&b.innerText ? readable(b) : b.innerText;
    const labels=['aria-label','title','data-tooltip'].map(k=>b.getAttribute(k)).concat(label);
    for(const raw of labels) {
      if(!raw)continue;
      const text=normalized(raw);
      if(/^(?:发起(?:语音)?通话|开始(?:语音)?通话|拨打(?:语音)?电话|呼叫|通话|call(?: your dot)?|start(?: a)?(?: voice)? call|voice call)$/.test(text)) {
        ok=true;
        continue;
      }
      const named=text.match(/^(?:与|和)\s*(.+?)\s*通话$|^(?:呼叫\s*|call )(.+)$/);
      if(named) {
        if(normalized(named[1]||named[2])!==chosen)return false;
        ok=true;
      }
    }
    return ok;
  });
  const name = [...document.querySelectorAll('button,[role=button],h1,h2,header span,span,div')].some(el=>{
    if(el.childElementCount>5 || !nearTop(el) || phone.some(b=>b===el || b.contains?.(el)))return false;
    const text=readable(el);
    if(text===null)return false;
    const labels=normalized(text) ? [text] : [el.getAttribute('aria-label'),el.getAttribute('title')];
    return labels.some(l=>l && (normalized(l)===chosen||normalized(l.replace(/\s*[›>▸]\s*$/,''))===chosen));
  });
  if(typeof onHeader==='function')return name?onHeader(phone):'NO_DOT_CALL';
  if(name && phone.length===1)return 'VERIFIED';
  if(name)return 'NAME_ONLY';
  return phone.length?'PHONE_ONLY':'NO_MATCH';
})
