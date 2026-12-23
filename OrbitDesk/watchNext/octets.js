// file.readArrayBuffer may expose signed octets on some Vela runtimes.
// Keep the original view and its offset. No second frame-sized allocation.
// crc() already consumes only the low eight bits of each byte.
function pngByte(x) {
  return x < 0 && x >= -128 ? x + 256 : x
}

function word(data, i) {
  return (pngByte(data[i]) * 16777216 + pngByte(data[i+1]) * 65536 +
          pngByte(data[i+2]) * 256 + pngByte(data[i+3])) >>> 0
}
