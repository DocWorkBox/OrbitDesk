// v10 experiment. One outstanding packet, no remote file names, no external URLs.
// Retain the current artwork until all 48 alternatives pass read-back.
const maxFrame = 28672
const maxPack = 1048576
const block = 540
const count = 48
const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
const header = [137,80,78,71,13,10,26,10,0,0,0,13,73,72,68,82,0,0,0,192,0,0,1,234,8,2,0,0,0]
let table = null

function integer(value, limit) {
  return typeof value === 'number' && value >= 0 && value <= limit && value === Math.floor(value)
}

function exact(doc, fields) {
  let size = 0
  for (const name in doc) {
    if (fields.indexOf(name) < 0) return false
    size++
  }
  return size === fields.length
}

function crc(bytes, at, end, start) {
  if (!table) {
    table = []
    for (let i = 0; i < 256; i++) {
      let word = i
      for (let n = 0; n < 8; n++) word = (word >>> 1) ^ (word & 1 ? 0xedb88320 : 0)
      table.push(word)
    }
  }
  let value = ~start
  for (let i = at; i < end; i++) value = table[(value ^ bytes[i]) & 255] ^ (value >>> 8)
  return (~value) >>> 0
}

function word(data, i) {
  return (data[i] * 16777216 + data[i+1] * 65536 + data[i+2] * 256 + data[i+3]) >>> 0
}

function png(data, meta) {
  if (!data || data.length !== meta.bytes || data.length < 58 || data.length > maxFrame) return false
  for (let j = 0; j < header.length; j++) if (data[j] !== header[j]) return false
  if (crc(data, 0, data.length, 0) !== meta.crc) return false
  let pos = 8, payload = 0
  for (let i = 0; i < 64 && pos + 12 <= data.length; i++) {
    const size = word(data, pos)
    const kind = word(data, pos + 4)
    const end = pos + size + 8
    if (end + 4 > data.length || word(data, end) !== crc(data, pos + 4, end, 0)) return false
    if (i > 0) {
      if (kind === 0x49454e44) return payload > 0 && size === 0 && end + 4 === data.length
      if (kind !== 0x49444154) return false
      payload += size
    }
    pos = end + 4
  }
  return false
}

// Strict RFC 4648 standard base64, exact length and padding, at most 540 output bytes.
function unpack(text, out, at) {
  const amount = Math.min(out.length - at, block)
  if (typeof text !== 'string' || amount < 1 || text.length !== Math.ceil(amount / 3) * 4) return false
  const end = at + amount
  for (let i = 0; i < text.length; i += 4) {
    const a = alphabet.indexOf(text[i]), b = alphabet.indexOf(text[i+1])
    const c = alphabet.indexOf(text[i+2]), d = alphabet.indexOf(text[i+3])
    if (a < 0 || b < 0) return false
    out[at++] = (a << 2) | (b >>> 4)
    if (at === end) return (b & 15) === 0 && text[i+2] === '=' && text[i+3] === '='
    if (c < 0) return false
    out[at++] = (b << 4) | (c >>> 2)
    if (at === end) return (c & 3) === 0 && text[i+3] === '='
    if (d < 0) return false
    out[at++] = (c << 6) | d
  }
  return at === end
}

function extract(packet) {
  for (let i = 0; i < 5; i++) {
    if (typeof packet === 'string') {
      if (packet.length > 900) return null
      try { packet = JSON.parse(packet) } catch (err) { return null }
    } else if (packet && typeof packet === 'object') {
      if (packet.orbit === 'pack') return packet
      packet = packet.data
    } else return null
  }
  return null
}

function uri(slot, n) {
  return 'internal://cache/orbit' + slot + '-' + n + '.png'
}

export function createReceiver(file, clock, reply, apply) {
  let tx = null, active = null, backup = null, previous = null
  let pending = false
  const capable = !!file && typeof file.readArrayBuffer === 'function' &&
    typeof file.writeArrayBuffer === 'function' && typeof file.delete === 'function'

  function cancel() {
    tx = null
    previous = null
  }
  function send(p, result, remember) {
    const ack = {orbit:'pack_ack', v:10, id:p.id, q:p.q, result:result}
    if (remember) {
      previous = {data:JSON.stringify(p), at:clock(), ack:ack}
      if (tx) {tx.q++; tx.at = clock()}
    }
    reply(ack)
  }
  function reject(p, reason) {
    cancel()
    send(p, reason, false)
  }
  function record(p) {
    const meta = tx.meta
    const pair = [meta.bytes, meta.crc]
    const packed = []
    for (let j = 0; j < 2; j++) {
      for (let i = 3; i >= 0; i--) packed.push((pair[j] >>> (8*i)) & 255)
    }
    tx.signature = crc(packed, 0, 8, tx.signature)
    tx.bytes += meta.bytes
    tx.n++
    tx.meta = null
    tx.buf = null
    send(p, 'saved', true)
  }
  function io(owner, method, opts, done) {
    pending = true
    let called = false
    function complete(ok, value) {
      if (called) return
      called = true
      pending = false
      if (owner !== tx) return
      if (clock() < owner.at || clock() - owner.at >= 30000) {cancel();return}
      try {done(ok, value)} catch (err) {cancel()}
    }
    opts.success = function(data) {complete(true, data)}
    opts.fail = function() {complete(false, null)}
    try {file[method](opts)} catch (err) {complete(false, null)}
  }
  function verify(p, readback) {
    const owner = tx
    io(owner, 'readArrayBuffer', {uri:uri(owner.slot, owner.n), length:owner.meta.bytes + 1}, function(ok, data) {
      if (ok && data && png(data.buffer, owner.meta)) {
        record(p)
      } else if (readback) {
        reject(p, 'verify')
      } else {
        owner.buf = new Uint8Array(owner.meta.bytes)
        owner.offset = 0
        send(p, 'send', true)
      }
    })
  }
  function write(p) {
    const owner = tx
    const target = uri(owner.slot, owner.n)
    // A shorter replacement must not retain the old PNG tail. A new file
    // normally does not exist, so read-back is always the authoritative check.
    io(owner, 'delete', {uri:target}, function() {
      io(owner, 'writeArrayBuffer', {uri:target, buffer:owner.buf, append:false}, function(ok) {
        owner.buf = null
        if (!ok) reject(p, 'io')
        else verify(p, true)
      })
    })
  }
  function handle(p) {
    const now = clock()
    if (!capable) {send(p, 'unsupported', false);return}
    if (p.op === 'abort' && tx && p.id === tx.id) {
      reject(p, 'cancelled')
      return
    }
    if (pending) return
    if (previous && previous.ack.q === p.q && previous.ack.id === p.id &&
        now >= previous.at && now - previous.at < 30000 && previous.data === JSON.stringify(p)) {
      reply(previous.ack)
      return
    }
    if (tx && (now < tx.at || now - tx.at >= 30000)) cancel()
    if (p.op === 'begin' && p.q === 0) {
      if (!exact(p,['orbit','op','q','id','total','crc']) || !integer(p.total,maxPack) ||
          p.total < 58*count || !integer(p.crc,4294967295)) {
        send(p,'invalid',false)
        return
      }
      if (tx) {send(p,'busy',false);return}
      backup = null
      tx = {id:p.id, slot:active && active.slot === 0 ? 1 : 0,
        total:p.total, crc:p.crc, q:0, n:0, bytes:0, signature:0, meta:null, at:now}
      send(p,'ready',true)
      return
    }
    if (!tx || tx.id !== p.id) {send(p,'stale',false);return}
    if (tx.q !== p.q) {send(p,'order',false);return}
    if (p.op === 'file') {
      if (tx.meta || tx.n >= count || p.n !== tx.n) {send(p,'order',false);return}
      if (!exact(p,['orbit','op','q','id','n','bytes','crc']) || !integer(p.bytes,maxFrame) ||
          p.bytes < 58 || tx.bytes + p.bytes > tx.total || !integer(p.crc,4294967295)) {
        reject(p,'invalid')
        return
      }
      tx.meta = {bytes:p.bytes, crc:p.crc}
      verify(p, false)
    } else if (p.op === 'chunk') {
      if (!tx.meta || !tx.buf || p.n !== tx.n || p.at !== tx.offset) {send(p,'order',false);return}
      if (!exact(p,['orbit','op','q','id','n','at','body']) || !unpack(p.body,tx.buf,p.at)) {
        reject(p,'invalid')
        return
      }
      tx.offset = Math.min(tx.offset + block, tx.meta.bytes)
      if (tx.offset < tx.meta.bytes) send(p,'more',true)
      else if (png(tx.buf,tx.meta)) write(p)
      else reject(p,'invalid')
    } else if (p.op === 'finish') {
      if (!exact(p,['orbit','op','q','id']) || tx.n !== count || tx.meta || tx.bytes !== tx.total ||
          tx.signature !== tx.crc) {
        reject(p,'verify')
        return
      }
      backup = active
      active = {slot:tx.slot, id:tx.id}
      tx = null
      send(p,'committed',true)
      apply()
    } else send(p,'order',false)
  }
  return {
    supported: function() {return capable},
    receive: function(input) {
      const p = extract(input)
      if (!p) return false
      if (typeof p.id !== 'string' || !/^[0-9a-f]{8}$/.test(p.id) || !integer(p.q,4096)) return true
      try {handle(p)} catch (err) {reject(p,'io')}
      return true
    },
    active: function() {return active ? active.id : null},
    path: function(n) {return active && integer(n,47) ? uri(active.slot,n) : null},
    failed: function() {
      cancel()
      active = backup
      backup = null
    },
    cancel: cancel
  }
}
