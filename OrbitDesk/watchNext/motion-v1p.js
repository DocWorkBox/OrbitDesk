// Only explicit, current-session Windows commands can subscribe. All samples
// stay on the band. The same quiet timer that marks link loss releases it.
let motionStatus = 'off'
let sensorEpoch = 0
let sensorSince = 0
let reactionEnd = 0
let reactionMode = 0
let pendingId = null
let allowMotion = false
let motionLevel = 1
let motionConfig = 0

function controlFields(data, next) {
  for (let depth = 0; depth < 5; depth++) {
    if (typeof data === 'string') {
      if (data.length > 256) return null
      try { data = JSON.parse(data) } catch (err) { return null }
    } else if (data && typeof data === 'object') {
      if (typeof data.state === 'string') {
        if (states[next] !== data.state || typeof data.cid !== 'string' ||
            data.cid.length !== 16 || !/^[0-9a-f]+$/.test(data.cid)) return null
        return { id:data.cid, enable:data.sense === 1, free:data.free === 1, block:data.free === 0,
          level:data.level === 0 ? 0 : data.level === 2 ? 2 : 1 }
      }
      data = data.data
    } else return null
  }
  return null
}

function stopMotion(status) {
  sensorEpoch++
  motionConfig++
  allowMotion = false
  pendingId = null
  reactionEnd = 0
  const active = motionStatus === 'listening' || motionStatus === 'starting'
  motionStatus = status
  if (active) {
    try { sensor.unsubscribeAccelerometer() } catch (err) {}
  }
}

// Ordinary desktop updates are deferred during a local reaction. A call,
// disconnection, explicit preview, manual cycle or opt-out wins immediately.
// Never send a state receipt for a command while a different face is active.
function releaseReaction() {
  pendingId = null
  reactionEnd = 0
  allowMotion = false
  motionConfig++
}
function motionCommand(view, next, ctrl) {
  const enabled = ctrl && ctrl.enable
  const free = !!(enabled && next !== 5 && (ctrl.free || (next === 0 && !ctrl.block)))
  const level = enabled ? ctrl.level : 1
  if (free !== allowMotion || level !== motionLevel) motionConfig++
  allowMotion = free
  motionLevel = level
  const now = Date.now()
  reactionMode = next
  if (free && reactionEnd > now && reactionEnd - now <= 1500) {
    pendingId = ctrl.id
    return
  }
  pendingId = null
  reactionEnd = 0
  view.change(next)
  setMotion(view, enabled)
  ack('state', ctrl && ctrl.id)
}

// Measure motion relative to the local gravity vector. No assumption about
// axis order, wearing orientation, mounting angle or g vs m/s2. No sample
// arrays, timers, additional sensors or independent render loops.
function setMotion(view, enable) {
  if (!enable) {
    if (motionStatus !== 'off') stopMotion('off')
    return
  }
  if (motionStatus !== 'off') return
  if (typeof sensor === 'undefined' || !sensor || typeof sensor.subscribeAccelerometer !== 'function'
      || typeof sensor.unsubscribeAccelerometer !== 'function') {
    motionStatus = 'unavailable'
    return
  }
  const generation = ++sensorEpoch
  motionStatus = 'starting'
  sensorSince = Date.now()
  let config = -1, x = 0, y = 0, z = 0, norm = 0, count = 0
  let last = -1, until = 0, start = 0, tail = 0, turn = 0
  let ax = 0, ay = 0, az = 0, peaks = 0, high = 0, edge = 0
  let px = 0, py = 0, pz = 0
  function react(action, now) {
    until = now + 1450
    peaks = 0
    count = 0
    pendingId = null
    reactionEnd = now + 1350
    view.change(action === 'shake' ? 1 : 4)
    ack('beat', null, action, now)
  }
  function sample(data) {
    if (generation !== sensorEpoch || !visible || !connection || !data) return
    const a = data.x, b = data.y, c = data.z
    if (typeof a !== 'number' || typeof b !== 'number' || typeof c !== 'number' ||
        !(Math.abs(a) < 1000000 && Math.abs(b) < 1000000 && Math.abs(c) < 1000000)) return
    const now = Date.now()
    motionStatus = 'listening'
    sensorSince = now
    if (config !== motionConfig || !allowMotion || now < until || last < 0 || now < last || now-last > 220) {
      config = motionConfig
      count = 0
      peaks = 0
      if (now < last) until = 0
    }
    const step = now-last
    last = now
    if (!allowMotion || now < until || reactionEnd) return
    const da = a-px, db = b-py, dc = c-pz
    px = a
    py = b
    pz = c
    if (!count) {
      x = a
      y = b
      z = c
      norm = x*x + y*y + z*z
      if (norm > 0.000001) count = 1
      return
    }
    const dx = a-x, dy = b-y, dz = c-z
    const power = (dx*dx + dy*dy + dz*dz) / norm
    const jump = (da*da + db*db + dc*dc) / norm
    const threshold = motionLevel === 2 ? 0.026 : motionLevel === 0 ? 0.145 : 0.055
    const impulse = motionLevel === 2 ? 0.045 : motionLevel === 0 ? 0.28 : 0.096
    // Settle briefly on resume. Follow slow turns, but freeze the reference
    // during one burst so the next opposite peak has the same baseline.
    if (count < 7 || (!peaks && power < threshold)) {
      const gain = count < 7 ? 1 / ++count : Math.min(.40, Math.max(.08, step/130))
      x += dx*gain
      y += dy*gain
      z += dz*gain
      norm = x*x + y*y + z*z
      if (!(norm > 0.000001)) count = 0
      return
    }
    if (peaks && (now-start > 940 || (now-tail > 370 && power >= threshold))) {
      peaks = 0
      count = 0
      return
    }
    if (power >= threshold) {
      const dot = dx*ax + dy*ay + dz*az
      tail = now
      if (!peaks) {
        start = now
        high = power
        edge = jump
      } else {
        if (power > high) high = power
        if (jump > edge && now-start <= 90) edge = jump
      }
      if (!peaks || (now-turn >= 55 && dot < 0 && dot*dot > .18*norm*power*(ax*ax+ay*ay+az*az))) {
        turn = now
        ax = dx
        ay = dy
        az = dz
        peaks++
      }
      // A fast third lobe may cross the guard while it is still moving.
      if (peaks >= 3 && now-start >= 120) react('shake', now)
    } else if (peaks && now-tail >= 190 && power < .018) {
      // Count an isolated impact and short mechanical rebound as one tap.
      if (peaks <= 2 && tail-start <= 95 && high >= impulse && edge >= impulse*.55)
        react('tap', now)
      peaks = 0
    }
  }
  function fail() {
    if (generation === sensorEpoch) stopMotion('unavailable')
  }
  try { sensor.subscribeAccelerometer({ interval:'game', callback:sample, fail:fail }) }
  catch (err) { fail() }
}

function motionFrame(now) {
  if (reactionEnd && (now >= reactionEnd || reactionEnd-now > 1500)) {
    reactionEnd = 0
    mode = reactionMode
    frame = 0
    const id = pendingId
    pendingId = null
    if (id && visible && connection) ack('state', id)
  }
  if ((motionStatus === 'starting' || motionStatus === 'listening') && now-sensorSince > 3000)
    stopMotion('unavailable')
}
