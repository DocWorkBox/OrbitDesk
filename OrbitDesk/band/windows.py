"""Windows Bluetooth enumeration. New inquiry only on explicit discover."""
from __future__ import annotations
import ctypes as c
import hashlib
import os
import re
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import datetime

from . import BandError

# Some NFC bands omit the edition in the Windows cache. Treat the exact
# four-hex suffix variant as unconfirmed; never infer NFC from that label.
# Keep this grammar in sync with BandShare.IsBand. Whitespace between
# "NFC" and a four-digit suffix is significant. Removing all spaces used
# to merge these into one token and silently discard an otherwise valid band.
_BASE = r"(?:小米手环|(?:xiaomi|mi) *(?:smart *)?band) *9"
_SUFFIX = r"[ _-][a-f0-9]{4}"
NFC = re.compile(_BASE + r" *nfc(?: *版)?(?:" + _SUFFIX + r")?", re.ASCII)
POSSIBLE = re.compile(_BASE + _SUFFIX, re.ASCII)


def _label(name: str) -> str:
    if not isinstance(name, str) or len(name)>64:
        return ""
    normalized=unicodedata.normalize("NFKC", name)
    if not re.fullmatch(r"[a-zA-Z0-9 _小米手环版-]+", normalized):
        return ""
    return re.sub(" +", " ", normalized.strip(" ")).lower()


def candidate(name: str) -> bool:
    return POSSIBLE.fullmatch(_label(name)) is not None


def supported(name: str) -> bool:
    return NFC.fullmatch(_label(name)) is not None


@dataclass(frozen=True)
class Device:
    address: int = field(repr=False)
    paired: bool
    connected: bool
    remembered: bool
    model_confirmed: bool = False
    scan_change: str = field(default="", compare=False, repr=False)
    previous_use: bool = field(default=False, compare=False, repr=False)

    @property
    def identifier(self) -> str:
        key = b"OrbitDesk/9NFC/v1" + self.address.to_bytes(6, "big")
        return hashlib.sha256(key).hexdigest()[:16]

    def public(self) -> dict:
        label = "小米手环9 NFC版" if self.model_confirmed else "Xiaomi Smart Band 9（待核实 NFC）"
        data=dict(device_id=self.identifier, name=label, model_confirmed=self.model_confirmed,
                    paired=self.paired, remembered=self.remembered, connected=self.connected)
        if self.scan_change in ("new","updated"):data["scan_change"]=self.scan_change
        if self.previous_use:data["protected_device"]=True
        return data

    def endpoint(self) -> tuple[str, int]:
        addr = self.address.to_bytes(6, "big").hex(":").upper()
        return addr, 5


def saved_address(device_id, text):
    """Decode an owner-approved native record. Never accept a bare address."""
    if type(text) is not str or type(device_id) is not str:
        raise BandError("USER_KEY_REQUIRED")
    match = re.fullmatch(r"([a-fA-F0-9]{32})(?:\.([a-f0-9]{12})(?:\.([a-f0-9]{32}))?)?", text)
    if match is None:
        raise BandError("USER_KEY_REQUIRED")
    grant, route, client = match.groups()
    target = None
    if route is not None:
        address = int(route, 16)
        target = Device(address, False, False, False)
        if not 0 < address < 2**48-1 or target.identifier != device_id:
            raise BandError("SAVED_AUTH_UNAVAILABLE")
    return bytes.fromhex(grant), target, client


def recall(target):
    """A disappearing name is not permission to take over a connected device."""
    def verify(item):
        if item.address != target.address:
            return None
        if item.connected:
            raise BandError("DEVICE_BUSY")
        match = _band(item)
        if not match:
            raise BandError("DEVICE_CHANGED")
        return match
    rows = _query(verify, discover=False, paired_only=False)
    if not rows:
        return target
    if len(rows) != 1 or rows[0].identifier != target.identifier:
        raise BandError("DEVICE_CHANGED")
    return rows[0]


class Search(c.Structure):
    _fields_ = [("size", c.c_uint32), ("authenticated", c.c_int32), ("remembered", c.c_int32),
                ("unknown", c.c_int32), ("connected", c.c_int32), ("inquiry", c.c_int32),
                ("duration", c.c_uint8), ("radio", c.c_void_p)]


class Info(c.Structure):
    _fields_ = [("size", c.c_uint32), ("address", c.c_uint64), ("device_class", c.c_uint32),
                ("connected", c.c_int32), ("remembered", c.c_int32), ("authenticated", c.c_int32),
                ("last_seen", c.c_uint16 * 8), ("last_used", c.c_uint16 * 8), ("name", c.c_wchar * 248)]


def _band(info):
    confirmed=supported(info.name)
    if 0 < info.address < 2**48 and (confirmed or candidate(info.name)):
        return Device(info.address,bool(info.authenticated),bool(info.connected),
                      bool(info.remembered),confirmed,previous_use=any(info.last_used))


def _stamp(info):
    # Compare two Windows values in memory. SYSTEMTIME does not carry a zone.
    # Never turn this into a live connection, a location or a wall-clock age.
    year,month,_,day,hour,minute,second,ms=info.last_seen
    try:return datetime(year,month,day,hour,minute,second,ms*1000)
    except ValueError:return None


def paired_devices(*, discover: bool = False) -> list[Device]:
    if not discover:
        return _query(_band,discover=False,paired_only=False)
    before={}
    def baseline(info):
        d=_band(info)
        if d is not None:
            # Duplicate radio entries do not establish one prior time.
            key=d.identifier
            before[key]=_stamp(info) if key not in before else None
        return d
    _query(baseline,discover=False,paired_only=False)
    def scanned(info):
        d=_band(info)
        if d is None:return None
        if d.identifier not in before:return replace(d,scan_change="new")
        prev=before[d.identifier]
        seen=_stamp(info)
        if seen and prev and seen>prev:return replace(d,scan_change="updated")
        return d
    return _query(scanned,discover=True,paired_only=False)


def known_peers(select):
    """Only previously authenticated cache entries. No Bluetooth inquiry."""
    return _query(select,discover=False,paired_only=True)


def _query(select,*,discover,paired_only):
    if os.name != "nt":
        raise BandError("WINDOWS_REQUIRED")
    if c.sizeof(Info) != 560 or c.sizeof(Search) != (40 if c.sizeof(c.c_void_p) == 8 else 32):
        raise BandError("WINDOWS_ABI")
    lib = c.WinDLL("bthprops.cpl", use_last_error=True, winmode=0x800)
    first = lib.BluetoothFindFirstDevice
    first.argtypes = [c.POINTER(Search), c.POINTER(Info)]
    first.restype = c.c_void_p
    more = lib.BluetoothFindNextDevice
    more.argtypes = [c.c_void_p, c.POINTER(Info)]
    more.restype = c.c_int
    close = lib.BluetoothFindDeviceClose
    close.argtypes = [c.c_void_p]
    close.restype = c.c_int
    # Return matching, cached unpaired candidates too. Only an explicit
    # discover call may perform a new classic inquiry (4 x 1.28 seconds).
    extra=int(not paired_only)
    query = Search(c.sizeof(Search), 1, extra, extra, extra, int(discover), 4 if discover else 0, None)
    info = Info(c.sizeof(Info))
    handle = first(c.byref(query), c.byref(info))
    if not handle:
        if c.get_last_error() in (0, 259):
            return []
        raise BandError("RADIO_UNAVAILABLE")
    unique = {}
    try:
        for _ in range(512):
            device=select(info)
            if device is not None:unique[device.identifier]=device
            info = Info(c.sizeof(Info))
            if not more(handle, c.byref(info)):
                if c.get_last_error() not in (0, 259):
                    raise BandError("ENUMERATION_FAILED")
                return list(unique.values())
        raise BandError("TOO_MANY_DEVICES")
    finally:
        close(handle)
