"""Band 9 wire data types, implemented from the published SPP format.

No OS calls, cryptography, file names, arbitrary device command API or radio here.
Only the parent protocol client decides what messages may be sent.
"""
from __future__ import annotations

import hashlib
import struct
import zlib
from functools import cache
from typing import Iterator

from . import BandError, CHUNK_SIZE, PACKAGE, block_count

HEADER = struct.Struct("<2sBBHH")
ACK, SETUP, DATA = 1, 2, 3
PLAIN, CIPHER, MASS = b"\x01\x01", b"\x01\x02", b"\x02\x01"
NEGOTIATE = bytes.fromhex("0101030001000002020000fc03020020000402001027")


@cache
def _arc_table() -> tuple:
    def step(index):
        for _ in range(8):
            bit = index & 1
            index = (index >> 1) ^ (bit * 0xA001)
        return index
    return tuple(map(step, range(256)))


def crc16(payload: bytes) -> int:
    value = 0
    table = _arc_table()
    for octet in payload:
        value = table[(value ^ octet) & 0xff] ^ (value >> 8)
    return value


def encode(kind: int, sequence: int, payload: bytes = b"") -> bytes:
    if len(payload) > 65535 or kind not in (ACK, SETUP, DATA):
        raise BandError("INVALID_FRAME")
    return HEADER.pack(b"\xa5\xa5", kind, sequence % 256, len(payload), crc16(payload)) + payload


class Decoder:
    """A connection is discarded if framing fails. Do not resynchronize past bad data."""
    def __init__(self):
        self.buffer = bytearray()

    def read(self, chunk: bytes = b""):
        self.buffer.extend(chunk)
        if len(self.buffer) > 131072:
            raise BandError("OVERFLOW")
        if len(self.buffer) < HEADER.size:
            return None
        magic, kind, sequence, length, crc = HEADER.unpack_from(self.buffer)
        if magic != b"\xa5\xa5" or (kind & 15) not in (ACK, SETUP, DATA):
            raise BandError("INVALID_FRAME")
        end = HEADER.size + length
        if len(self.buffer) < end:
            return None
        body = bytes(self.buffer[HEADER.size:end])
        del self.buffer[:end]
        if crc16(body) != crc:
            raise BandError("CRC_MISMATCH")
        return kind & 15, sequence, body


def _uint(number):
    if type(number) is not int or not 0 <= number < 2**64:
        raise BandError("INVALID_INTEGER")
    out = bytearray()
    while number >= 128:
        out.append(number % 128 + 128)
        number //= 128
    out.append(number)
    return bytes(out)


def message(*pairs: tuple[int, int | bytes | float]) -> bytes:
    buf = bytearray()
    for field, value in pairs:
        if not 0 < field < 2**29:
            raise BandError("INVALID_FIELD")
        if isinstance(value, bytes):
            buf.extend(_uint(field * 8 + 2))
            buf.extend(_uint(len(value)))
            buf.extend(value)
        elif isinstance(value, float):
            buf.extend(_uint(field * 8 + 5))
            buf.extend(struct.pack("<f", value))
        else:
            buf.extend(_uint(field * 8))
            buf.extend(_uint(value))
    return bytes(buf)


def unpack(payload: bytes) -> dict:
    if not isinstance(payload, bytes) or len(payload) > 65535:
        raise BandError("INVALID_MESSAGE")
    i = 0

    def integer():
        nonlocal i
        result = 0
        for offset in range(0, 70, 7):
            if i == len(payload):
                break
            byte = payload[i]
            i += 1
            result |= (byte & 127) << offset
            if byte < 128 and result < 2**64:
                return result
        raise BandError("INVALID_INTEGER")

    fields = {}
    for _ in range(4096):
        if i == len(payload):
            return fields
        field_id, kind = divmod(integer(), 8)
        if not 0 < field_id < 2**29 or kind not in (0, 1, 2, 5):
            raise BandError("INVALID_FIELD")
        if kind == 0:
            value = integer()
        else:
            length = integer() if kind == 2 else 8 if kind == 1 else 4
            if i + length > len(payload):
                raise BandError("INVALID_LENGTH")
            value = payload[i:i + length]
            i += length
        fields.setdefault(field_id, []).append(value)
    raise BandError("TOO_MANY_FIELDS")


def one(fields: dict, field: int, datatype=bytes):
    values = fields.get(field, ())
    if len(values) != 1 or type(values[0]) is not datatype:
        raise BandError("MISSING_FIELD")
    return values[0]


def nested(fields: dict, *path: int) -> dict:
    for field_id in path:
        fields = unpack(one(fields, field_id))
    return fields


def list_pet(fields: dict) -> tuple[bytes, int | None] | None:
    apps = nested(fields, 22, 1)
    matches = []
    for item in apps.get(1, []):
        app = unpack(item)
        if one(app, 1) == PACKAGE.encode():
            signature = one(app, 2)
            if len(signature) != 20:
                raise BandError("INVALID_APP_SIGNATURE")
            version = one(app, 3, int) if 3 in app else None
            matches.append((signature, version))
    if len(matches) > 1:
        raise BandError("DUPLICATE_PACKAGE")
    return matches[0] if matches else None


def md5_for_device(data: bytes) -> bytes:
    # Only the legacy wire checksum, never a trust decision.
    return hashlib.md5(data, usedforsecurity=False).digest()


def fragments(bundle: bytes) -> Iterator[bytes]:
    header = struct.pack("<BB16sI", 0, 64, md5_for_device(bundle), len(bundle))
    body = header + bundle
    body += struct.pack("<I", zlib.crc32(body))
    total = block_count(len(bundle))
    for index, offset in enumerate(range(0, len(body), CHUNK_SIZE), 1):
        yield MASS + struct.pack("<HH", total, index) + body[offset:offset + CHUNK_SIZE]
