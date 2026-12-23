// Only explicit, current-session Windows commands can subscribe. All samples
// stay on the band. The same quiet timer that marks link loss releases it.
let motionStatus = 'off'
let sensorEpoch = 0
let sensorSince = 0
let reactionEnd = 0

function controlFields(data, next) {
  for (let depth = 0; depth < 5; depth++) {
    if (typeof data === 'string') {
      if (data.length > 256) return null
      try { data = JSON.parse(data) } catch (err) { return null }
    } else if (data && typeof data === 'object') {
      if (typeof data.state === 'string') {
        if (states[next] !== data.state || typeof data.cid !== 'string' ||
            data.cid.length !== 16 || !/^[0-9a-f]+$/.test(data.cid)) return null
        return { id:data.cid, enable:data.sense === 1 }
      }
      data = data.data
    } else return null
  }
  return null
}

function stopMotion(status) {
  sensorEpoch++
  const active = motionStatus === 'listening' || motionStatus === 'starting'
  motionStatus = status
  if (active) {
    try { sensor.unsubscribeAccelerometer() } catch (err) {}
  }
}

// Compare with the measured resting vector rather than presuming m/s2 or g.
// Three alternating lobes indicate a shake. Only after settling can a short
// isolated impulse count as a tap. Long movements and bad samples are ignored.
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
  let x = 0, y = 0, z = 0, norm = 0, count = 0
  let last = -1, until = 0, start = 0, tail = 0, turn = 0
  let ax = 0, ay = 0, az = 0, peaks = 0
  function react(action, now) {
    until = now + 1500
    peaks = 0
    reactionEnd = now + 1250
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
    if (mode !== 0 || now < until || last < 0 || now < last || now-last > 180) {
      count = 0
      peaks = 0
    }
    last = now
    if (mode !== 0 || now < until) return
    if (count === 0) {
      x = a
      y = b
      z = c
      norm = x*x + y*y + z*z
      if (norm > 0.000001) count = 1
      return
    }
    const dx = a-x, dy = b-y, dz = c-z
    const power = (dx*dx + dy*dy + dz*dz) / norm
    if (power < 0.12 || count < 12) {
      const gain = count < 12 ? (1 / ++count) : 0.09
      x += dx*gain
      y += dy*gain
      z += dz*gain
      norm = x*x + y*y + z*z
      if (!(norm > 0.000001)) count = 0
    }
    if (count < 12) return
    if (peaks && now-start > 640) {
      peaks = 0
      count = 0
      return
    }
    if (power >= 0.28) {
      tail = now
      if (!peaks || (now-turn >= 50 && dx*ax+dy*ay+dz*az < -0.18*norm)) {
        if (!peaks) start = now
        turn = now
        ax = dx
        ay = dy
        az = dz
        if (++peaks >= 3) react('shake',now)
      }
    } else if (peaks && now-tail >= 260 && power < 0.04) {
      if (peaks === 1 && tail-start <= 70) react('tap',now)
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
  if (reactionEnd && now >= reactionEnd) {
    reactionEnd = 0
    mode = 0
    frame = 0
  }
  if ((motionStatus === 'starting' || motionStatus === 'listening') && now-sensorSince > 3000)
    stopMotion('unavailable')
}
