// Some Vela runtimes deliver touchstart, touchend, click without longpress.
// Keep the native event. For those runtimes only, finish the gesture on release.
// No extra timer or new output. All coordinates remain in this page.
let pressAt = null
let pressPoint = null

function forgetPress() {
  pressAt = null
  pressPoint = null
}

function touchPoint(event) {
  if (!event) return null
  const list = event.changedTouches && event.changedTouches.length ? event.changedTouches : event.touches
  if (!list || list.length !== 1 || !list[0]) return null
  const p = list[0]
  if (typeof p.clientX !== 'number' || typeof p.clientY !== 'number') return null
  return { x:p.clientX, y:p.clientY, id:p.identifier }
}

function isSingle(event) {
  return !event || ((!event.touches || event.touches.length <= 1) &&
    (!event.changedTouches || event.changedTouches.length <= 1))
}

function withinPress(p) {
  if (!p || !pressPoint) return false
  if (p.id !== undefined && pressPoint.id !== undefined && p.id !== pressPoint.id) return false
  const x = p.x - pressPoint.x
  const y = p.y - pressPoint.y
  return x * x + y * y <= 324
}
