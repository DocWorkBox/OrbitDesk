"""Short-lived authenticated Band 9 NFC session.

Only the Windows worker owns the socket. No credential store, reconnect loop,
firmware writer, uninstall/reinstall, caller-defined package or generic command.
"""
from __future__ import annotations

from . import CACHE_BUILDS

import hmac
import os
from pathlib import Path
import socket
import sys
import time

from . import BandError, CERT_ID, PACKAGE, VERSION, PREVIEW_VERSION, verified_bundle, block_count
from . import wire
from .windows import Device

# Prefer the hash-pinned application-local Windows wheels. Never auto-install.
_local = Path(__file__).resolve().parent / ".deps"
if _local.is_dir() and not _local.is_symlink() and str(_local) not in sys.path:
    sys.path.insert(0, str(_local))
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESCCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


def _cipher(key: bytes, data: bytes) -> bytes:
    # Device-specific compatibility. Do not use this legacy CTR layout for
    # credentials at rest or any newly designed application traffic.
    transform = Cipher(algorithms.AES(key), modes.CTR(key)).encryptor()
    return transform.update(data) + transform.finalize()


def _digest(key: bytes, data: bytes) -> bytes:
    return hmac.digest(key, data, "sha256")


def _challenge(secret: bytes, mine: bytes, answer: dict) -> tuple[bytes, bytes, bytes]:
    values = wire.nested(answer, 3, 31)
    theirs, proof = wire.one(values, 1), wire.one(values, 2)
    if len(secret) != 16 or len(theirs) != 16 or len(proof) != 32 or theirs == mine:
        raise BandError("INVALID_CHALLENGE")
    material = HKDF(algorithm=hashes.SHA256(), length=64,
                    salt=mine + theirs, info=b"miwear-auth").derive(secret)
    incoming, outgoing = material[:16], material[16:32]
    if not hmac.compare_digest(_digest(incoming, theirs + mine), proof):
        raise BandError("AUTH_FAILED")
    # The documented 9 NFC wire compatibility values. Identify this client by
    # its own name; do not forward any real machine identifiers.
    client = wire.message((1, 0), (2, 36.0), (3, b"OrbitDesk"), (4, 25171686), (5, b"CN"))
    encrypted = AESCCM(outgoing, tag_length=4).encrypt(material[36:40] + bytes(8), client, None)
    response = wire.message((1, _digest(outgoing, mine + theirs)), (2, encrypted))
    return incoming, outgoing, response


class _Session:
    def __init__(self, sock):
        self.sock = sock
        self.decoder = wire.Decoder()
        self.seq = 0
        self.rx = self.tx = None

    def _write(self, packet):
        self.sock.settimeout(6)
        self.sock.sendall(packet)

    def _data(self, body):
        self._write(wire.encode(wire.DATA, self.seq, body))
        self.seq = (self.seq + 1) % 256

    def _next(self, deadline):
        packet = self.decoder.read()
        while packet is None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError()
            self.sock.settimeout(remaining)
            part = self.sock.recv(4096)
            if not part:
                raise BandError("DISCONNECTED")
            packet = self.decoder.read(part)
        kind, number, payload = packet
        if kind == wire.DATA:
            self._write(wire.encode(wire.ACK, number))
        return kind, payload

    def _expect(self, family: int, sub: int | None, *, timeout=8, field=None, nested=None, binding=False):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            kind, body = self._next(deadline)
            if kind != wire.DATA or len(body) < 3 or body[0] != 1:
                continue
            if body[:2] == wire.CIPHER and self.rx:
                plain = _cipher(self.rx, body[2:])
            elif body[:2] == wire.PLAIN and family == 1:
                plain = body[2:]
            else:
                continue
            data = wire.unpack(plain)
            if wire.one(data, 1, int) != family:
                continue
            if sub is not None and wire.one(data, 2, int) != sub:
                continue
            if 100 in data and wire.one(data, 100, int) != 0:
                raise BandError("AUTH_REJECTED" if family == 1 else "DEVICE_REJECTED")
            if family == 1 and 3 in data:
                account = wire.nested(data, 3)
                if 3 in account and wire.one(account, 3, int) != 0:
                    if binding:
                        if wire.one(account, 3, int) in (1, 8, 9, 10):
                            raise BandError("ENROLL_PROTECTED")
                        raise BandError("BIND_DECLINED")
                    raise BandError("AUTH_REJECTED")
            if field is not None and field not in data:
                continue
            if nested is not None and nested not in wire.nested(data, field):
                continue
            return data
        raise TimeoutError()

    def setup(self):
        self._write(wire.encode(wire.SETUP, 0, wire.NEGOTIATE))
        limit = time.monotonic() + 4
        while True:
            if time.monotonic() >= limit:
                raise TimeoutError()
            kind, params = self._next(limit)
            if kind == wire.SETUP and params:
                break

    def authenticate(self, key, *, client_id=None, established=False):
        if self.rx is not None or self.tx is not None:
            raise BandError("SESSION_IN_USE")
        if not established:
            self.setup()
        mine = os.urandom(16)
        identity = wire.message((1, mine))
        if client_id is not None:
            identity += wire.message((2, client_id.encode("ascii")), (3, 0))
        request = wire.message((1, 1), (2, 26), (3, wire.message((30, identity))))
        self._data(wire.PLAIN + request)
        response = self._expect(1, 26, field=3, nested=31)
        incoming, outgoing, proof = _challenge(key, mine, response)
        self._data(wire.PLAIN + wire.message((1, 1), (2, 27), (3, wire.message((32, proof)))))
        decision = wire.nested(self._expect(1, 27, field=3), 3)
        if set(decision) != {33} or wire.one(wire.nested(decision, 33), 1, int) != 1:
            raise BandError("AUTH_REJECTED")
        self.rx, self.tx = incoming, outgoing

    def _send(self, *pairs):
        if not self.tx:
            raise BandError("AUTH_REQUIRED")
        self._data(wire.CIPHER + _cipher(self.tx, wire.message(*pairs)))

    def pet(self, timeout=6):
        self._send((1, 20), (2, 0))
        found = wire.list_pet(self._expect(20, None, field=22, nested=1, timeout=timeout))
        if found is not None and found[0] != CERT_ID:
            raise BandError("APP_IDENTITY_MISMATCH")
        return found

    def open_pet(self):
        record = self.pet()
        if record is None:
            raise BandError("NOT_INSTALLED")
        info = wire.message((1, PACKAGE.encode()), (2, record[0]))
        self.launch_installed(info)
        self.pet_version = record[1]
        return info

    def launch_installed(self, info):
        if info != wire.message((1, PACKAGE.encode()), (2, CERT_ID)):
            raise BandError("APP_IDENTITY_MISMATCH")
        target = wire.message((1, info), (2, b"pages/Face"))
        self._send((1, 20), (2, 4), (22, wire.message((6, target))))

    def _pace(self):
        # Drain acknowledgements while pacing. Never retry an uncertain write.
        limit = time.monotonic() + 0.07
        while time.monotonic() < limit:
            try:
                kind, payload = self._next(limit)
            except TimeoutError:
                break
            if kind == wire.DATA and payload.startswith(wire.CIPHER):
                event = wire.unpack(_cipher(self.rx, payload[2:]))
                if event.get(1) in ([20], [22]) and 100 in event and wire.one(event, 100, int) != 0:
                    raise BandError("UPLOAD_REJECTED")

    def install_verified(self, *, update=False,preview=False,progress=None):
        # Never uninstall. A user-requested update must be from a known
        # lower version with the same pinned application identity.
        if preview and not update:raise BandError("PREVIEW_REQUIRED")
        version=PREVIEW_VERSION if preview else VERSION
        blob = verified_bundle(preview=preview)
        checksum = wire.md5_for_device(blob)
        current = self.pet()
        if update:
            if current is None:
                raise BandError("NOT_INSTALLED")
            if not current[1]:
                raise BandError("UNKNOWN_VERSION")
            if current[1] >= version:
                raise BandError("NO_UPGRADE")
            if current[1] in CACHE_BUILDS and version not in CACHE_BUILDS:
                # Keep the custom-image branch intact during a regular upgrade.
                raise BandError("KEEP_PREVIEW")
        elif current is not None:
            raise BandError("ALREADY_INSTALLED")
        try:
            info = wire.message((1, PACKAGE.encode()), (2, version), (3, len(blob)))
            self._send((1, 20), (2, 1), (22, wire.message((2, info))))
            accepted = self._expect(20, None, field=22, nested=3)
            if wire.one(wire.nested(accepted, 22, 3), 1, int) != 0:
                raise BandError("INSTALL_REFUSED")
            upload = wire.message((1, 64), (2, checksum), (3, len(blob)))
            self._send((1, 22), (2, 0), (24, wire.message((1, upload))))
            ack = wire.nested(self._expect(22, None, field=24, nested=2), 24, 2)
            if wire.one(ack, 1) != checksum or (4 in ack and wire.one(ack, 4, int) != 0):
                raise BandError("UPLOAD_ACK_INVALID")
        except TimeoutError:raise BandError("UPLOAD_PREP_TIMEOUT") from None
        except OSError:raise BandError("UPLOAD_PREP_ERROR") from None
        # 2,021 x 70 ms can exceed 156 s with Windows socket timer rounding
        # alone. Leave room for Bluetooth and scheduling without speeding up
        # writes or retrying any data. The native worker deadline is 600 s.
        end = time.monotonic() + 360
        total = block_count(len(blob))
        def report(sent):
            nonlocal progress
            if progress is not None:
                try:
                    progress(sent, total)
                except Exception:
                    # A closed UI or broken progress pipe cannot cancel an
                    # install already accepted by the device.
                    progress = None
        report(0)
        try:
            for sent, piece in enumerate(wire.fragments(blob), 1):
                if time.monotonic() >= end:
                    raise TimeoutError()
                self._data(piece)
                if sent == total or sent % 64 == 0:
                    report(sent)
                self._pace()
            # Device flash completion is asynchronous. Never re-send data.
            for delay in (2, 3, 5):
                time.sleep(delay)
                item = self.pet()
                if item is not None and (item[1] == version or (not update and item[1] is None)):
                    return item[1]
        except (OSError, BandError) as exc:
            if isinstance(exc, BandError) and str(exc) == "UPLOAD_REJECTED":
                raise
            raise BandError("INSTALL_UNVERIFIED") from exc
        raise BandError("INSTALL_UNVERIFIED")


def run(device: Device, secret: bytes, *, client_id=None, install=False, nfc_confirmed=False, allow_session=False,
        launch=False, update=False, preview=False, link=None, progress=None, before_redial=None, resume=False, cancel=None):
    """Open only our service. Never unpair, disconnect another client or change a bond."""
    resuming=(resume is True and callable(link) and callable(before_redial) and allow_session is True
              and nfc_confirmed is True and not (install or update or launch or preview))
    if device.connected and not resuming:
        raise BandError("DEVICE_BUSY")
    if len(secret) != 16:
        raise BandError("USER_KEY_REQUIRED")
    if (install or update or launch or link) and not (nfc_confirmed or device.model_confirmed):
        raise BandError("CONFIRM_MODEL")
    if not device.paired and not allow_session:
        raise BandError("PAIRING_REQUIRED")
    # Only the initial RFCOMM dial may be repeated. Once connected, even
    # a lost first reply must not cause a second login or upload.
    # A join may follow a successful update while Windows still claims the
    # channel. Retry only the connect call, after closing the timed-out socket.
    # Never repeat a login, app open, upload or post-login failure.
    joined=bool(link is not None and not (install or update or launch) and
                allow_session and callable(before_redial))
    attempts=3 if joined else 2 if (install or update) else 1
    until=time.monotonic()+75 if joined else None
    def check_stop():
        if link is not None and callable(cancel) and cancel() is True:raise BandError("CANCELLED")
    for attempt in range(attempts):
        check_stop()
        if attempt and joined:
            if not before_redial(device,until) or time.monotonic()>=until:
                check_stop()
                raise BandError("BAND_DIAL_TIMEOUT")
        elif attempt:time.sleep(1.2)
        try:
            with socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM) as sock:
                # A physical approval can outlast the old eight-second timer.
                # Give the initial channel time to open, without retrying any login.
                sock.settimeout(25 if attempt==0 else 14 if resuming else 12 if attempts==2 else 8)
                try:sock.connect(device.endpoint())
                except OSError as exc:
                    check_stop()
                    transient=(isinstance(exc,TimeoutError) or
                               getattr(exc,"winerror",None) in (10060,10064,10065))
                    if resuming and getattr(exc,"winerror",None) in (10048,10037,10056):
                        raise BandError("DEVICE_BUSY") from None
                    if transient and attempt+1<attempts:continue
                    if resuming and not transient:raise BandError("BAND_DIAL_FAILED") from None
                    raise BandError("BAND_DIAL_TIMEOUT" if transient else "TRANSPORT_ERROR") from None
                check_stop()
                session = _Session(sock)
                session.authenticate(secret, client_id=client_id)
                del secret
                if link is not None:
                    check_stop()
                    return link(session)
                if launch:
                    session.open_pet()
                    return dict(authenticated=True, installed=True, package=PACKAGE,
                                open_requested=True, screen_verified=False)
                if install or update:
                    v = session.install_verified(update=update,preview=preview,progress=progress)
                    return dict(authenticated=True, installed=True, package=PACKAGE, bundle_version=PREVIEW_VERSION if preview else VERSION,
                                installed_version=v, verification="version_confirmed" if v else "listed_after_transfer")
                item = session.pet()
                return dict(authenticated=True, installed=item is not None, installed_version=item[1] if item else None)
        except TimeoutError:raise BandError("LINK_TIMEOUT") from None
        except OSError:raise BandError("TRANSPORT_ERROR") from None
