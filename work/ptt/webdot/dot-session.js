// This code runs only in Orbit's isolated view, on the conversation selected
// by the user. It sends no DOM text, URL, device identifier or messages to the host.
((action,expected,nickname,identity) => {
  if (self !== top || location.origin !== 'https://chatgpt.com' ||
      location.pathname.replace(/\/$/,'') !== expected) return 'DIFFERENT_PAGE';
  const dock = window.__orbitDock;
  if (!dock) return 'MEDIA_UNAVAILABLE';
  if (action === 'STOP') { dock.disarm(); return 'ENDED'; }
  if (action === 'PARK') return dock.park?.()===true ? 'ENDED' : 'FAILED';
  if (action === 'PARKED') return dock.parked?.()===true ? 'CLEAN' : 'BUSY';
  if (action === 'CAPTURE_STATE') {
    const code=dock.captureState?.();
    return ['NOT_ASKED','PENDING','OPENED','DENIED','MISSING','BUSY','FAILED'].includes(code) ? code : 'UNKNOWN';
  }
  if (!['CHECK','PREPARE','PROBE','DIAL','LIVE'].includes(action)) return 'INVALID_STATE';
  if(typeof nickname!=='string'||!nickname.trim()||nickname.length>64||
      /[\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/.test(nickname))return 'INVALID_NAME';
  const buttons = [...document.querySelectorAll('button,[role="button"]')].filter(
    b => b.getClientRects().length && getComputedStyle(b).visibility === 'visible' &&
      !b.disabled && b.getAttribute('aria-disabled') !== 'true' &&
      !b.closest('article,aside,nav,[data-message-id],[role="log"],[aria-hidden="true"],[inert],[data-testid*="sidebar"]'));
  const labels = b => ['aria-label','title','data-tooltip'].map(k => b.getAttribute(k) || '')
    .concat([b.innerText || '']).map(s => s.trim().replace(/\s+/g,' '));
  const matches = (b,re) => labels(b).some(s => s.length < 80 && re.test(s));
  const end = buttons.some(b => matches(b,/^(挂断(通话)?|结束(语音)?通话|退出语音(模式)?|end (voice|call|voice mode|voice call)|hang up|leave call|exit voice( mode)?)$/i));
  const phase=dock.status();
  if(action==='PROBE' && phase==='OFFLINE' && dock.detail)return 'DOCK_'+dock.detail();
  if (action === 'LIVE') {
    if (!['ARMED','CAPTURE'].includes(phase)) return 'MEDIA_LOST';
    if (end) return 'CALL_UI';
    if (phase==='CAPTURE') return 'MIC';
    // The microphone track is gone. Only a unique, visible call action for
    // the same bound Dot can confirm that the idle conversation has returned.
    if (typeof identity!=='function') return 'DIALING';
    return identity(nickname,possible => possible.length===1 ? 'RETURNED' : 'DIALING')==='RETURNED'
      ? 'RETURNED' : 'DIALING';
  }
  if (end) return 'IN_USE';
  if (typeof identity!=='function') return 'NO_DOT_CALL';
  return identity(nickname,possible=>{
    if (!possible.length) return 'NO_DOT_CALL';
    if (possible.length!==1) return 'AMBIGUOUS';
    // CHECK must never touch device enumeration, media grants or audio sinks.
    if (action==='CHECK') return phase==='IDLE' ? 'PRESENT' : 'INVALID_STATE';
    if (action==='PREPARE') {
      if (phase!=='BUSY') void dock.prepare();
      return 'PREPARING';
    }
    if (phase!=='READY') return phase;
    if (action==='DIAL') {
      if (!dock.arm()) return 'DEVICE_CHANGED';
      try { possible[0].click(); return 'DIALING'; }
      catch { dock.disarm(); return 'DIAL_FAILED'; }
    }
    return 'READY';
  });
})
