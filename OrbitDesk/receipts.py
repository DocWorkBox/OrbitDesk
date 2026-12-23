"""Bounded command ledger. Reading state or observing a beat is never an ACK."""
from __future__ import annotations

from collections import OrderedDict,deque
from datetime import datetime, timezone
from OrbitDesk.band import MOTION_BUILDS
import re
import secrets
import threading
import time

FACES=("idle","thinking","working","waiting","done","interrupted")
SOURCES=("work","voice","preview","sync","test","refresh")
PATHS={"command":"/commands/latest","commands":"/commands","event":"/events/latest"}


def utc(seconds):
    return datetime.fromtimestamp(seconds,timezone.utc).isoformat(timespec="milliseconds").replace("+00:00","Z")


MOTION_FACES = {17:(("shake","thinking"),("tap","done")),
                18:(("shake","thinking"),("tap","done")),19:(("shake","done"),)}


def valid(key):
    return type(key) is str and re.fullmatch("[0-9a-f]{16}",key) is not None


def new_id():
    return secrets.token_hex(8)


class Journal:
    def __init__(self,now=time.time):
        self.now=now
        self.lock=threading.RLock()
        self.rows=OrderedDict()
        self.motion=None
        self.seen=deque(maxlen=32)

    def received(self,face,source,key=None):
        if face not in FACES or source not in SOURCES:return None
        if key is None:key=new_id()
        with self.lock:
            if not valid(key) or key in self.rows:return None
            self.rows[key]=dict(id=key,face=face,source=source,stage="bridge_received",
               received_at=utc(self.now()),served_at=None,sent_at=None,acknowledged_at=None,
               device_reported_face=None,displayed_face=None,screen_verified=False,
               display_reason="没有物理屏幕读回，无法确认面板实际显示内容")
            if len(self.rows)>64:self.rows.popitem(last=False)
            return key

    def served(self,key):
        with self.lock:
            row=self.rows.get(key) if valid(key) else None
            if not row or row["served_at"]:return False
            row["served_at"]=utc(self.now())
            return True

    def sent(self,key,face):
        with self.lock:
            row=self.rows.get(key) if valid(key) else None
            if not row or row["face"]!=face or row["stage"]!="bridge_received":return False
            row.update(stage="sent_to_band",sent_at=utc(self.now()))
            return True

    def confirm(self,key,face):
        with self.lock:
            row=self.rows.get(key) if valid(key) else None
            if not row or row["face"]!=face or row["stage"]!="sent_to_band":return False
            row.update(stage="device_confirmed",device_reported_face=face,acknowledged_at=utc(self.now()))
            return True

    def command(self,key=None):
        with self.lock:
            if key is None and self.rows:key=next(reversed(self.rows))
            if valid(key) and key in self.rows:return self.rows[key].copy()

    def recent(self):
        with self.lock:return [v.copy() for v in reversed(self.rows.values())]

    def gesture(self,action,at_ms,face,seq):
        if (action not in ("shake","tap") or type(at_ms) is not int
                or not 0<=at_ms<=4102444800000 or face not in FACES
                or type(seq) is not int or not 0<seq<2**31):return None
        mark=(at_ms,seq)
        with self.lock:
            if mark in self.seen:return None
            self.seen.append(mark)
            now=self.now()
            verified=abs(at_ms/1000.-now)<=120
            self.motion=dict(id=new_id(),action=action,local_face=face,source="band_accelerometer",
                occurred_at=utc(at_ms/1000.) if verified else None,received_at=utc(now),
                time_source="band_clock" if verified else "unknown",screen_verified=False)
            if not verified:self.motion["time_reason"]="手环时钟与电脑相差超过两分钟，以电脑接收时间为参考"
            return self.motion["id"]

    def route(self,path):
        if path==PATHS["event"]:
            with self.lock:
                if self.motion:return 200,{"event":self.motion.copy()}
            return 200,{"event":None,"reason":"还没有收到带动作标识的手环回报"}
        if path==PATHS["commands"]:return 200,{"commands":self.recent()}
        if path==PATHS["command"]:
            row=self.command()
            return 200,{"command":row} if row else {"command":None,"reason":"还未收到表情指令"}
        if path.startswith("/commands/"):
            row=self.command(path[len("/commands/"):])
            if row:return 200,{"command":row}
            return 404,{"command":None,"reason":"没有此编号，或已超出最近 64 条记录"}
        return None


# Standby and the direct link can start in either order. Only the direct
# link owns this small page-file-backed, per-session Windows mapping. The
# process that got the HTTP port and the read-only tools take short snapshots.
# No socket or lock is held while reading the devices. No journal on disk.
_SIZE=65536
SENSE=("off","starting","listening","unavailable")
_STAMP=re.compile(r"[0-9]{4}-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]\.[0-9]{3}Z")


def _map(name,writer):
    import mmap
    import os
    if os.name!="nt":return None
    if not name:
        import hashlib
        home=os.path.normcase(os.environ.get("LOCALAPPDATA",""))
        if not home:return None
        name="Local\\OrbitDesk.Direct."+hashlib.sha256(home.encode("utf8")).hexdigest()[:24]
    try:
        return mmap.mmap(-1,_SIZE,tagname=name,access=mmap.ACCESS_WRITE if writer else mmap.ACCESS_READ)
    except (OSError,ValueError):return None


class Direct(Journal):
    def __init__(self,name=None):
        super().__init__()
        self.page=_map(name,True)
        self.publish()

    def publish(self):
        import hashlib
        import json
        with self.lock:
            if self.page is None:return
            raw=json.dumps([list(self.rows.values()),self.motion],separators=(",",":"),
                           ensure_ascii=False).encode("utf8")
            if len(raw)>_SIZE-36:return
            # The header is committed last. A torn read is retried, not served.
            self.page[:4]=bytes(4)
            self.page[36:36+len(raw)]=raw
            self.page[4:36]=hashlib.sha256(raw).digest()
            self.page[:4]=len(raw).to_bytes(4,"little")

    def receive(self,face,source,key=None):
        key=self.received(face,source,key)
        if key:self.publish()
        return key

    def transmitted(self,key,face):
        if not self.sent(key,face):return False
        self.publish()
        return True

    def observe(self,ack):
        if ack.get("v")!=10 or type(ack.get("build")) is not int or ack.get("build") not in MOTION_BUILDS:return
        if ack.get("event")=="state":
            if self.confirm(ack.get("cid"),ack.get("state")):self.publish()
        elif (ack.get("event")=="beat" and ack.get("sense")=="listening" and
              (ack.get("gesture"),ack.get("state")) in MOTION_FACES.get(ack["build"],()) and
              self.gesture(ack.get("gesture"),ack.get("gestureAt"),ack.get("state"),ack.get("seq"))):
            self.publish()

    def close(self):
        with self.lock:
            if self.page is not None:
                self.page[:]=bytes(_SIZE)
                self.page.close()
                self.page=None
            self.rows.clear()
            self.motion=None


def _stamp(value):
    return type(value) is str and _STAMP.fullmatch(value) is not None


def parse_snapshot(raw):
    """Rebuild only the public fields. Never pass through local data verbatim."""
    import json
    book=Journal()
    if type(raw) is not bytes or len(raw)>_SIZE-36:return book
    try:
        decoded=json.loads(raw.decode("utf8"))
        if type(decoded) is not list or len(decoded)!=2:return book
        rows,motion=decoded
        if type(rows) is not list or len(rows)>64:return book
        for row in rows:
            if type(row) is not dict:continue
            cid,face,src=row.get("id"),row.get("face"),row.get("source")
            received,sent,ack=row.get("received_at"),row.get("sent_at"),row.get("acknowledged_at")
            if not valid(cid) or not _stamp(received) or not book.received(face,src,cid):continue
            dst=book.rows[cid]
            dst["received_at"]=received
            if row.get("stage") in ("sent_to_band","device_confirmed") and _stamp(sent):
                book.sent(cid,face)
                dst["sent_at"]=sent
                if row.get("stage")=="device_confirmed" and row.get("device_reported_face")==face and _stamp(ack):
                    book.confirm(cid,face)
                    dst["acknowledged_at"]=ack
        if type(motion) is dict:
            key,action,face=motion.get("id"),motion.get("action"),motion.get("local_face")
            stamp,got=motion.get("occurred_at"),motion.get("received_at")
            if (valid(key) and action in ("shake","tap") and _stamp(got) and
                    (action,face) in (("shake","thinking"),("shake","done"),("tap","done"))):
                known=_stamp(stamp)
                book.motion=dict(id=key,action=action,local_face=face,source="band_accelerometer",
                    occurred_at=stamp if known else None,received_at=got,
                    time_source="band_clock" if known else "unknown",screen_verified=False)
                if not known:book.motion["time_reason"]="手环时间未知，以电脑接收时间为参考"
    except (ValueError,TypeError,RecursionError,OverflowError):return Journal()
    return book


def snapshot(name=None):
    import hashlib
    page=_map(name,False)
    if page is not None:
        try:
            for attempt in range(3):
                header=page[:36]
                size=int.from_bytes(header[:4],"little")
                if 0<size<=_SIZE-36:
                    raw=page[36:36+size]
                    if header==page[:36] and hashlib.sha256(raw).digest()==header[4:]:
                        return parse_snapshot(raw)
                if attempt!=2:time.sleep(.001)
        finally:page.close()
    return Journal()
