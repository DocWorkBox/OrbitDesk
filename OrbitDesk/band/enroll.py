"""Owner-initiated enrollment for a never-bound N66 NFC.

Only a peripheral explicitly offering APP_LOCAL plus BUTTON_CONFIRM is eligible.
Never issue a bind after a failed login. No alternate mode or repeated attempt.
The desktop keeps a DPAPI receipt through a loss of the final response.
"""
from __future__ import annotations

import ctypes as c
import hmac
import os
import re
import socket

from OrbitDesk.localdata import local_data
from . import BandError, wire, windows
from .transport import _Session
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESCCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


def _paths(device_id):
    if type(device_id) is not str or not re.fullmatch("[a-f0-9]{16}", device_id):
        raise BandError("SELECT_DEVICE")
    root = local_data() / "OrbitDesk" / "BandGrants"
    paths = [root/(device_id+suffix) for suffix in (".grant", ".pending")]
    for p in (root.parent, root, *paths):
        if p.is_symlink() or p.is_junction() or p.resolve() != p:
            raise BandError("AUTH_STORE_FAILED")
    return paths


def available(device_id):
    return not any(path.exists() for path in _paths(device_id))


def protect(raw: bytearray, context: bytes) -> bytes:
    """Current Windows user only. Match BandVault for owner-confirmed recovery."""
    if os.name != "nt":
        raise BandError("WINDOWS_REQUIRED")

    class Blob(c.Structure):
        _fields_ = [("size", c.c_uint32), ("data", c.c_void_p)]

    seal = c.WinDLL("crypt32.dll", use_last_error=True, winmode=0x800).CryptProtectData
    pt = c.POINTER(Blob)
    seal.argtypes = (pt, c.c_wchar_p, pt, c.c_void_p, c.c_void_p, c.c_uint32, pt)
    seal.restype = c.c_int
    release = c.WinDLL("kernel32.dll", use_last_error=True, winmode=0x800).LocalFree
    release.argtypes, release.restype = (c.c_void_p,), c.c_void_p
    inp = (c.c_ubyte * len(raw)).from_buffer(raw)
    scope = c.create_string_buffer(context)
    encrypted = Blob()
    src, extra = Blob(len(raw), c.addressof(inp)), Blob(len(context), c.addressof(scope))
    try:
        if not seal(c.byref(src), None, c.byref(extra), None, None, 1, c.byref(encrypted)):
            raise BandError("AUTH_STORE_FAILED")
        if not encrypted.data or not 32 <= encrypted.size <= 8192:
            raise BandError("AUTH_STORE_FAILED")
        return c.string_at(encrypted.data, encrypted.size)
    finally:
        if encrypted.data:
            release(encrypted.data)


def stage(target, grant, client_id):
    """Fail closed before finalizing if durable, non-overwriting storage fails."""
    if (len(grant) != 16 or not re.fullmatch("[a-f0-9]{32}", client_id)
            or not 0 < target.address < 2**48-1):
        raise BandError("AUTH_STORE_FAILED")
    device_id = target.identifier
    if not available(device_id):
        raise BandError("ENROLL_PROTECTED")
    raw = bytearray(f"{grant.hex()}.{target.address:012x}.{client_id}", "ascii")
    try:
        cipher = protect(raw, ("OrbitDesk/Band/N66/v1/"+device_id).encode("ascii"))
    finally:
        raw[:] = bytes(len(raw))
    _publish(device_id, cipher, pending=True)


def store_verified_owner(device_id, address, grant):
    """Called only after the selected account device has authenticated over SPP."""
    if (type(address) is not int or not 0 < address < 2**48-1 or
            windows.Device(address, False, False, False).identifier != device_id or
            not isinstance(grant, (bytes, bytearray)) or len(grant) != 16):
        raise BandError("AUTH_STORE_FAILED")
    if not available(device_id):
        raise BandError("ENROLL_PROTECTED")
    raw = bytearray(f"{grant.hex()}.{address:012x}", "ascii")
    try:
        cipher = protect(raw, ("OrbitDesk/Band/N66/v1/"+device_id).encode("ascii"))
    finally:
        raw[:] = bytes(len(raw))
    _publish(device_id, cipher, pending=False)


def _publish(device_id, cipher, *, pending):
    dest = _paths(device_id)[1 if pending else 0]
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not available(device_id):
        raise BandError("ENROLL_PROTECTED")
    tmp = dest.with_name(os.urandom(16).hex()+".tmp")
    created = False
    try:
        with tmp.open("xb") as stream:
            created = True
            if stream.write(cipher) != len(cipher):
                raise BandError("AUTH_STORE_FAILED")
            stream.flush()
            os.fsync(stream.fileno())
        if not available(device_id):
            raise BandError("ENROLL_PROTECTED")
        # Windows rename is no-replace. Never replace someone else's grant.
        if os.name != "nt":
            raise BandError("WINDOWS_REQUIRED")
        tmp.rename(dest)
        created = False
        if dest.read_bytes() != cipher:
            raise BandError("AUTH_STORE_FAILED")
    finally:
        if created:
            tmp.unlink(missing_ok=True)


def candidates():
    return windows.paired_devices(discover=False)


def _exchange(session, command, field, payload, reply_field=None, timeout=12):
    request = wire.message((1, 1), (2, command), (3, wire.message((field, payload))))
    session._data(wire.PLAIN + request)
    channel = session._expect(1, command, field=3, timeout=timeout, binding=True)
    account = wire.nested(channel, 3)
    if reply_field is None:
        if account and (set(account) != {3} or wire.one(account, 3, int) != 0):
            raise BandError("BIND_UNCERTAIN")
        return
    if set(account) != {reply_field}:
        raise BandError("BIND_DECLINED")
    return wire.nested(account, reply_field)


def _require_button(info, target):
    # Match the precise advertised model and physical address. Ignore account
    # identifiers and serial numbers; neither is displayed, stored or transmitted.
    if wire.one(info, 4) != b"miwear.watch.n66nfc":
        raise BandError("DEVICE_CHANGED")
    address = wire.one(info, 3).lower()
    expected = target.address.to_bytes(6, "big")
    if address not in (expected.hex().encode("ascii"), expected.hex(":").encode("ascii")):
        raise BandError("DEVICE_CHANGED")
    mode = wire.one(info, 1, int)
    if mode == 1:
        raise BandError("SERVER_REQUIRED")
    if mode != 2 or wire.one(info, 5, int) != 3:
        raise BandError("LOCAL_UNSUPPORTED")


def _confirm(session, client):
    # One ephemeral P-256 exchange. Use the library's point validation, key
    # agreement, KDF and AEAD. No numeric-code guessing or server fallback.
    local = ec.generate_private_key(ec.SECP256R1())
    public = local.public_key().public_bytes(serialization.Encoding.X962,
                                             serialization.PublicFormat.UncompressedPoint)
    hello = wire.message((1, client.encode("ascii")), (2, public[1:]))
    device = _exchange(session, 18, 17, hello, 18, timeout=30)
    peer, nonce, signature = (wire.one(device, k) for k in (1, 2, 3))
    if len(peer) != 64 or len(nonce) != 16 or len(signature) != 32 or peer == public[1:]:
        raise BandError("BIND_DECLINED")
    try:
        key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b"\x04"+peer)
        secret = local.exchange(ec.ECDH(), key)
    except ValueError:
        raise BandError("BIND_DECLINED") from None
    if not hmac.compare_digest(hmac.digest(secret, nonce, "sha256"), signature):
        raise BandError("BIND_DECLINED")
    mine = os.urandom(16)
    if mine == nonce:
        raise BandError("BIND_DECLINED")
    answer = wire.message((1, mine), (2, hmac.digest(secret, mine, "sha256")))
    decision = _exchange(session, 19, 19, answer, 20, timeout=20)
    if wire.one(decision, 1, int) != 1:
        raise BandError("BIND_DECLINED")
    block = HKDF(algorithm=hashes.SHA256(), length=64, salt=mine+nonce,
                 info=b"miwear-bind").derive(secret)
    return block[40:56], block[16:32]


def _finish(session, target):
    session.setup()
    _require_button(_exchange(session, 17, 11, wire.message((1, 0)), 12), target)
    client = os.urandom(16).hex()
    grant, seal = _confirm(session, client)
    # OTHER is the protocol's generic companion type. This PC has no Xiaomi
    # account to assert. This single-use result key never encrypts other data.
    companion = wire.message((1, 15), (3, b"OrbitDesk"))
    owner = wire.message((1, b""), (2, companion))
    wrapped = AESCCM(seal, tag_length=4).encrypt(bytes(range(16, 28)), owner, b"bind-data")
    try:
        stage(target, grant, client)
    except (OSError, ValueError):
        raise BandError("AUTH_STORE_FAILED") from None
    try:
        _exchange(session, 25, 29, wire.message((1, wrapped)))
        session.authenticate(grant, client_id=client, established=True)
    except (BandError, OSError, ValueError):
        raise BandError("BIND_UNCERTAIN") from None
    result = dict(enrolled=True, authenticated=True)
    try:
        pet = session.pet()
    except (BandError, OSError, ValueError):
        # A confirmed identity and a matching, responding application are
        # different outcomes. Keep the profile and require a separate check.
        return result
    return dict(result, installed=pet is not None, installed_version=pet[1] if pet else None)


def first_use(args):
    if (type(args) is not dict or set(args) != {"device_id", "confirmed", "save_here", "new_nfc"}
            or not all(args[k] is True for k in ("confirmed", "save_here", "new_nfc"))):
        raise BandError("CANCELLED")
    device_id = args["device_id"]
    if type(device_id) is not str or not re.fullmatch("[a-f0-9]{16}", device_id):
        raise BandError("SELECT_DEVICE")
    if not available(device_id):
        raise BandError("ENROLL_PROTECTED")
    matches = [item for item in candidates() if item.identifier == device_id]
    if len(matches) != 1:
        raise BandError("DEVICE_NOT_FOUND")
    target = matches[0]
    if target.paired or target.remembered or target.connected or target.previous_use:
        raise BandError("ENROLL_PROTECTED")
    with socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM) as sock:
        sock.settimeout(25)
        sock.connect(target.endpoint())
        return _finish(_Session(sock), target)
