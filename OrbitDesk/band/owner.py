"""Single-use import for an owner's existing Xiaomi Smart Band 9 NFC.

Only the native confirmation window can initiate this flow. The delegated
account session lives in the child process. Neither the desktop's HTML nor the
line protocol ever receive account data, full addresses or band credentials.
"""
from __future__ import annotations

from dataclasses import dataclass
from base64 import b64encode
import json
import re
import secrets
import time
from urllib.parse import urlsplit

from . import BandError
from .windows import Device

PRODUCT = "miwear.watch.n66nfc"
ID = re.compile("[a-f0-9]{16}")
MAX_ITEMS = 50
LOGIN_LIFETIME = 200
PICK_LIFETIME = 120
LOGIN_HOSTS = {
    "account.xiaomi.com":"lp.account.xiaomi.com",
    "c3.account.xiaomi.com":"c3.lp.account.xiaomi.com",
    "ak.account.xiaomi.com":"ak.lp.account.xiaomi.com",
}


class Stop(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def login_origin(value):
    if (type(value) is not str or not value.isascii() or len(value) > 4096
            or "\\" in value or any(ord(c) <= 32 or ord(c) == 127 for c in value)):
        return False
    try:
        parsed = urlsplit(value)
        return (parsed.scheme == "https" and parsed.netloc in LOGIN_HOSTS
                and value.startswith("https://"+parsed.netloc+"/")
                and parsed.path.startswith("/") and not parsed.path.startswith("//")
                and (parsed.netloc == "account.xiaomi.com" or parsed.path == "/longPolling/login"))
    except (UnicodeError, ValueError):
        return False


def _obj(d, key):
    return d.get(key) if isinstance(d.get(key), dict) else {}


def _identifier(address):
    return Device(address, False, False, False).identifier


def _is_product(root, device):
    models = set()
    for node in (root, device, _obj(device, "product"), _obj(root, "product")):
        for field in ("model", "productModel", "product_model", "product"):
            model = node.get(field)
            if type(model) is str and model:
                models.add(model.strip().lower())
    # The ceramic variant shares the marketing model number M2346B1.
    return PRODUCT in models and models <= {PRODUCT, "m2346b1"}


@dataclass(repr=False)
class _Band:
    address: int
    grant: bytearray

    @property
    def suffix(self):
        return "%04X" % (self.address & 65535)

    @property
    def id(self):
        return _identifier(self.address)

    def clear(self):
        self.grant[:] = bytes(len(self.grant))


def _candidate(row):
    if type(row) is not dict:
        return None
    root = _obj(row, "deviceInfo") or row
    device = _obj(root, "device") or root
    if not _is_product(root, device):
        return None
    # A device must have one unambiguous hardware route and authority. Never
    # accept device names, serials, account tokens or partially hidden values.
    detail = _obj(device, "detail") or _obj(root, "detail")
    addresses = set()
    for node in (detail, device, root):
        for field in ("mac", "macAddress", "mac_address"):
            raw = node.get(field)
            if not raw:
                continue
            if type(raw) is not str or not re.fullmatch(
                    r"(?i:[0-9a-f]{12}|(?:[0-9a-f]{2}:){5}[0-9a-f]{2}|(?:[0-9a-f]{2}-){5}[0-9a-f]{2})", raw):
                return False
            addresses.add(int(raw.replace(":", "").replace("-", ""), 16))
    if len(addresses) != 1:
        return False
    addr = addresses.pop()
    if not 0 < addr < (1 << 48) - 1:
        return False
    # Only use the device-specific grant in the owner's authorized device row.
    # Do not consume application account keys or guess from any other fields.
    offered = set()
    for field in ("encrypt_key", "encryptKey"):
        value = detail.get(field)
        if value is not None:
            if type(value) is not str or not re.fullmatch(r"[a-fA-F0-9]{32}", value):
                return False
            offered.add(value.lower())
    if len(offered) != 1 or "0" * 32 in offered or "f" * 32 in offered:
        return False
    return _Band(addr, bytearray.fromhex(offered.pop()))


def picture(data):
    if (type(data) is not bytes or not 24<=len(data)<=11264
            or not data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")):
        return False
    w,h=int.from_bytes(data[16:20],"big"),int.from_bytes(data[20:24],"big")
    return w==h and 96<=w<=768


class Flow:
    """No persistent profile read, no global current account and no retries."""
    def __init__(self, fetch, check, save, available, idle, clock=time.monotonic, *, fetch_qr=None, connect=None, occupied=None):
        self.fetch, self.check, self.save = fetch, check, save
        self.fetch_qr=fetch_qr
        self.connect,self.occupied=connect,occupied
        self.available, self.idle = available, idle
        self.clock = clock
        self._items = {}
        self._started = self._ready = False
        self._until = 0

    def close(self):
        self._started = True
        self._ready = False
        for item in self._items.values():
            item.clear()
        self._items.clear()

    def start(self, request, show):
        scan=type(request) is dict and request.get("presentation")=="qr"
        if scan:
            if self.fetch_qr is None:raise Stop("CANCELLED")
            request={k:v for k,v in request.items() if k!="presentation"}
        if (self._started or type(request) is not dict or set(request) != {"command", "consent", "target"}
                or request["consent"] is not True or request["command"] != "begin"
                or type(request["target"]) is not str or not (request["target"] == "" or ID.fullmatch(request["target"]))):
            raise Stop("CANCELLED")
        self._started = True
        target = request["target"]
        if not self.idle():
            raise Stop("BUSY")
        if target and not self.available(target):
            raise Stop("PROTECTED")
        before = self.clock()
        shown = False

        def page(url):
            nonlocal shown
            if scan and (shown or not picture(url)):
                raise Stop("QR_REJECTED")
            if shown or (not scan and not login_origin(url)):
                raise Stop("PAGE_REFUSED")
            shown = True
            show(url)

        try:
            rows = self.fetch_qr(page) if scan else self.fetch(page)
            if self.clock() - before > LOGIN_LIFETIME:
                raise Stop("EXPIRED")
            if not shown or not isinstance(rows, list) or len(rows) > MAX_ITEMS:
                raise Stop("BAD_RESULT")
            seen = set()
            missing = matched = False
            for raw in rows:
                item = _candidate(raw)
                if item is None:
                    continue
                if item is False:
                    missing = True
                    continue
                matched = True
                if target and target != item.id:
                    item.clear()
                    continue
                if item.suffix in seen:
                    item.clear()
                    raise Stop("AMBIGUOUS")
                seen.add(item.suffix)
                self._items[secrets.token_hex(16)] = item
            if not self._items:
                raise Stop("NOT_GRANTED" if missing else "NO_MATCH" if matched else "NO_NFC")
            self._ready = True
            self._until = self.clock() + PICK_LIFETIME
            return [dict(choice=k, suffix=b.suffix) for k,b in self._items.items()]
        except Exception:
            self.close()
            raise

    def finish(self, request):
        keep=False
        try:
            join=type(request) is dict and request.get("command")=="connect"
            keys={"command","choice","owner","remember","suffix"}
            if join and request.get("observe_only") is True:keys.add("observe_only")
            if (not self._ready or type(request) is not dict or set(request)!=keys
                    or (join and self.connect is None) or (not join and request["command"]!="verify")
                    or request["owner"] is not True or type(request["remember"]) is not bool
                    or type(request["choice"]) is not str):
                raise Stop("CANCELLED")
            if self.clock() > self._until:
                raise Stop("EXPIRED")
            item = self._items.get(request["choice"])
            if item is None or request["suffix"] != item.suffix:
                raise Stop("CANCELLED")
            if not self.idle():
                raise Stop("BUSY")
            if not self.available(item.id):
                raise Stop("PROTECTED")
            # Only a passive, pre-connection busy result permits reconfirming
            # within the original two minutes. Never retry an attempted login.
            if join and self.occupied and self.occupied(item.address):
                keep=True
                return {"occupied":True}
            self._ready = False
            for other in self._items.values():
                if item is not other:
                    other.clear()
            try:
                if join:
                    status=self.connect(item.id,item.address,item.grant,request.get("observe_only",False))
                else:
                    status = self.check(item.id, item.address, item.grant)
            except BandError as exc:
                raise Stop({"DEVICE_BUSY":"BUSY", "BUSY":"BUSY", "DEVICE_CHANGED":"NO_MATCH",
                            "DEVICE_NOT_FOUND":"UNREACHABLE"}.get(str(exc), "VERIFY_FAILED")) from None
            except (TimeoutError, OSError):
                raise Stop("UNREACHABLE") from None
            if (type(status) is not dict or status.get("authenticated") is not True
                    or type(status.get("installed")) is not bool):
                raise Stop("VERIFY_FAILED")
            extra={}
            if join:
                link=status.get("link")
                started=(type(link) is dict and link.get("running") is True and link.get("route")=="direct"
                         and link.get("state") in ("LINKED","SENT","ACK"))
                if started!=status["installed"] or (not started and link is not None):
                    raise Stop("VERIFY_FAILED")
                extra["started"]=started
            saved=False
            if request["remember"]:
                try:
                    if not self.available(item.id):
                        raise Stop("PROTECTED")
                    self.save(item.id, item.address, item.grant)
                    saved=True
                except (ValueError, BandError, OSError, Stop) as e:
                    if not extra.get("started"):
                        if isinstance(e,Stop):raise
                        raise Stop("SAVE_FAILED") from None
                    # A local storage fault must not imply that no app is running.
                    extra["save_error"]=True
            version = status.get("installed_version")
            return dict(verified=True, installed=status["installed"],
                        version=version if type(version) is int and 0 < version < 1000 else None,
                        saved=saved, target=item.id,**extra)
        finally:
            if not keep:self.close()


def _unique(pairs):
    d = dict(pairs)
    if len(pairs) != len(d):
        raise Stop("CANCELLED")
    return d


def serve(flow, reader, writer):
    def read():
        raw = reader.readline(513)
        if not raw.endswith(b"\n") or len(raw) > 512:
            raise Stop("CANCELLED")
        try:
            return json.loads(raw.decode("ascii"), object_pairs_hook=_unique)
        except (ValueError, UnicodeError, RecursionError):
            raise Stop("CANCELLED") from None

    def emit(**obj):
        writer.write((json.dumps(obj, ensure_ascii=True, separators=(",", ":"))+"\n").encode("ascii"))
        writer.flush()

    try:
        request = read()
        review = type(request) is dict and request.get("command") == "review"
        if review:
            if not request.get("target"):
                raise Stop("CANCELLED")
            request["command"] = "begin"
        def display(value):
            if request.get("presentation")=="qr":
                emit(event="qr", png=b64encode(value).decode("ascii"))
            else:
                emit(event="page", url=value)
        items = flow.start(request, display)
        if review:
            flow.close()
            if len(items) != 1:
                raise Stop("NO_MATCH")
            emit(event="matched", suffix=items[0]["suffix"])
            return 0
        emit(event="choices", items=items)
        for _ in range(12):
            result = flow.finish(read())
            if result.get("occupied") is True:
                emit(event="occupied")
                continue
            emit(event="verified", **result)
            return 0
        raise Stop("BUSY")
    except Stop as exc:
        emit(event="failed", error=exc.code)
        return 2
    except Exception:
        # Account and Bluetooth exceptions can contain full response data.
        emit(event="failed", error="UNAVAILABLE")
        return 3
    finally:
        flow.close()


def _verify(device_id, address, grant):
    from .__main__ import execute
    if _identifier(address) != device_id:
        raise Stop("NO_MATCH")
    return execute("check", {"device_id":device_id, "auth_key":f"{grant.hex()}.{address:012x}",
                             "allow_session":"SPP","confirm_model":"N66"})


def _occupied(address):
    from .windows import paired_devices
    try:
        return any(d.address==address and d.connected for d in paired_devices())
    except (OSError,BandError):
        raise Stop("UNREACHABLE") from None


def _connect(device_id,address,grant,observe_only):
    # Directly start the private link worker. It authenticates, lists and, for
    # the known app only, requests launch without closing the original socket.
    from OrbitDesk import live
    if _identifier(address)!=device_id:
        raise Stop("NO_MATCH")
    args=dict(device_id=device_id,auth_key=f"{grant.hex()}.{address:012x}",confirmed=True)
    if observe_only:args["observe_only"]=True
    try:
        return live.start(args,join=True)
    finally:
        args.clear()


def main():
    import sys
    import os
    import stat
    if os.name != "nt" or any(not stat.S_ISFIFO(os.fstat(f.fileno()).st_mode)
                              for f in (sys.stdin, sys.stdout)):
        return 2
    from . import enroll
    from .owner_login import fetch_bound, fetch_qr
    from OrbitDesk import live
    flow = Flow(fetch_bound, _verify, enroll.store_verified_owner, enroll.available, lambda:not live.running(),
                fetch_qr=fetch_qr,connect=_connect,occupied=_occupied)
    return serve(flow, sys.stdin.buffer, sys.stdout.buffer)
