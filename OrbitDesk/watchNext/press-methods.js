  pressStart(event) {
    forgetPress()
    if (!visible || !isSingle(event)) return
    pressAt = Date.now()
    pressPoint = touchPoint(event)
  },

  pressMove(event) {
    if (pressAt !== null && (!isSingle(event) || !withinPress(touchPoint(event)))) forgetPress()
  },

  pressEnd(event) {
    if (pressAt === null) return
    const age = Date.now() - pressAt
    const p = touchPoint(event)
    const released = !event || !event.touches || event.touches.length === 0
    const valid = visible && released && isSingle(event) && (!p || !pressPoint || withinPress(p))
    forgetPress()
    if (valid && age >= 1200 && age <= 10000) this.leave()
  },

