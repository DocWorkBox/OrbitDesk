// Included in the Vela page, not a background service. Never change the
// brightness setting. A reading cannot establish optical display output.
let returnAt = null
let level = null
let measuredAt = null
let readAt = null
let readReady = true

function beginDisplay() {
  returnAt = null
  level = null
  measuredAt = null
  readAt = null
  readReady = true
}

function closingReason(fallback) {
  const elapsed = returnAt === null ? -1 : Date.now() - returnAt
  returnAt = null
  return elapsed >= 0 && elapsed <= 2000 ? 3 : fallback
}

function sampleDisplay() {
  if (!visible || !readReady) return
  const when = Date.now()
  if (readAt !== null && when - readAt < 30000) return
  readAt = when
  readReady = false
  const sequence = phase
  let pendingRead = true
  function complete(value) {
    if (!pendingRead) return
    pendingRead = false
    if (!visible || phase !== sequence) return
    const now = Date.now()
    if (now < when || now - when > 3000) return
    if (typeof value !== 'number' || value < 0 || value > 255 || Math.floor(value) !== value) return
    level = value
    measuredAt = now
    readReady = true
  }
  try {
    if (brightness && typeof brightness.getValue === 'function') {
      brightness.getValue({
        success: function(data) { complete(data && typeof data === 'object' ? data.value : null) },
        fail: function() { complete(null) }
      })
    }
  } catch (err) { complete(null) }
}

function includeDisplay(data) {
  if (measuredAt === null) return
  const age = Date.now() - measuredAt
  if (age >= 0 && age <= 45000) {
    data.level = level
    data.levelAge = age
  }
}
