// One delay per frame (ms). Long holds keep the display quiet between blinks.
export const states = ['idle', 'thinking', 'working', 'waiting', 'done', 'interrupted']
export const delays = [
  [1240, 125, 610, 155, 100, 90, 95, 320],
  [260, 165, 220, 180, 290, 160, 190, 240],
  [120, 115, 115, 115, 120, 115, 115, 115],
  [510, 165, 155, 210, 420, 175, 140, 170],
  [155, 130, 125, 160, 180, 250, 380, 580],
  [620, 140, 225, 160, 640, 130, 250, 180]
]

export function stateIndex(input) {
  // Accept a system.interconnect event, a JSON message, or one literal name.
  // The strict allowlist keeps received data out of asset paths and timers.
  for (let depth = 0; depth < 5; depth++) {
    if (typeof input === 'string') {
      if (input.length > 256) return -1
      const s = input.trim()
      const i = states.indexOf(s)
      if (i >= 0) return i
      if (s[0] !== '{' && s[0] !== '"') return -1
      try { input = JSON.parse(s) } catch (err) { return -1 }
    } else if (input && typeof input === 'object') {
      if (input.orbit === 'ack') return -1
      input = typeof input.state === 'string' ? input.state : input.data
    } else return -1
  }
  return -1
}

export function framePath(index, frame, skin) {
  const base = skin === 1 ? 'theme1' : skin === 2 ? 'theme2' : 'frames'
  return '/common/' + base + '/' + states[index] + '-' + frame + '.png'
}

export function skinIndex(data) {
  for(let i=0;i<5;i++) {
    if(typeof data==='string') {
      if(data.length>256)return -1
      try {data=JSON.parse(data)} catch (e) {return -1}
    } else if(data && typeof data==='object') {
      if(data.orbit==='ack')return -1
      if(data.skin===0 || data.skin===1 || data.skin===2)return data.skin
      data=data.data
    } else return -1
  }
  return -1
}
