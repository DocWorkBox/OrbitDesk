"""V10 optional data-only skin transfer. The caller must explicitly select an
already-verified library pack and authorize the operation on an existing link.
No path, title, ZIP metadata, prompt, or script is sent to the band.
"""
from __future__ import annotations
import base64
import json
import re
import secrets
import struct
import zlib
from . import BandError
from ..faces import facepacks

FRAME_MAX=facepacks.WATCH_FRAME
TOTAL_MAX=facepacks.WATCH_TOTAL
BLOCK=540
WAIT=4.
OK={"ready","send","more","saved","committed"}
FAIL={"unsupported","order","busy","io","verify","invalid","cancelled","stale"}


def encode(doc):
    data=json.dumps(doc,ensure_ascii=True,separators=(",",":"),allow_nan=False).encode("ascii")
    if len(data)>900:raise BandError("THEME_PACKET")
    return data


def valid_ack(doc):
    return (type(doc) is dict and set(doc)=={"orbit","v","id","q","result"} and
        doc["orbit"]=="pack_ack" and type(doc["v"]) is int and doc["v"]==10 and
        type(doc["id"]) is str and re.fullmatch("[0-9a-f]{8}",doc["id"]) is not None and
        type(doc["q"]) is int and 0<=doc["q"]<=4096 and
        type(doc["result"]) is str and doc["result"] in (OK|FAIL))


def inspect(pack):
    if set(pack.images)!=set(facepacks.FILES):raise BandError("THEME_INVALID")
    frames=tuple(pack.images[name] for name in facepacks.FILES)
    if any(type(b) is not bytes or len(b)>FRAME_MAX for b in frames) or sum(map(len,frames))>TOTAL_MAX:
        raise BandError("THEME_SIZE")
    try:
        for b in frames:facepacks.check_png(b)
    except facepacks.Invalid:
        raise BandError("THEME_INVALID") from None
    return frames


class Upload:
    def __init__(self,pack):
        self.images=inspect(pack)
        self.total=sum(map(len,self.images))
        self.checks=[zlib.crc32(b) for b in self.images]
        self.crc=zlib.crc32(b"".join(struct.pack(">II",len(img),ck)
                for img,ck in zip(self.images,self.checks,strict=True)))
        self.token=secrets.token_hex(4)
        self.q=self.n=self.at=self.retries=self.cached=self.confirmed=0
        self.op="begin"
        self.result=None
        self.last_packet=self.sent=None

    @property
    def finished(self):return self.result is not None

    def _message(self,op):
        return {"orbit":"pack","id":self.token,"q":self.q,"op":op}

    def _compose(self):
        p=self._message(self.op)
        if self.op=="begin":p.update(total=self.total,crc=self.crc)
        elif self.op=="file":p.update(n=self.n,bytes=len(self.images[self.n]),crc=self.checks[self.n])
        elif self.op=="chunk":
            data=self.images[self.n][self.at:self.at+BLOCK]
            p.update(n=self.n,at=self.at,body=base64.b64encode(data).decode("ascii"))
        elif self.op!="finish":raise BandError("THEME_PROTOCOL")
        encode(p)
        return p

    def next(self,now):
        if self.finished:return None
        if self.sent is not None:
            if now-self.sent<WAIT:return None
            if self.retries>=2:
                self.result="unknown" if self.op=="finish" else "timeout"
                return None
            self.retries+=1
        else:
            self.last_packet=self._compose()
        self.sent=now
        return dict(self.last_packet)

    def accept(self,ack):
        if self.finished or self.sent is None or not valid_ack(ack) or ack["id"]!=self.token or ack["q"]!=self.q:
            return False
        result=ack["result"]
        if result in FAIL:
            self.result=result
            return True
        if self.op=="begin" and result=="ready":self.op="file"
        elif self.op=="file" and result=="send":self.op="chunk"
        elif self.op in ("file","chunk") and result=="saved" and (
                self.op=="file" or self.at+BLOCK>=len(self.images[self.n])):
            self.confirmed+=len(self.images[self.n])
            if self.op=="file":self.cached+=1
            self.n+=1
            self.at=0
            self.op="file" if self.n<len(self.images) else "finish"
        elif self.op=="chunk" and result=="more" and self.at+BLOCK<len(self.images[self.n]):
            self.at+=BLOCK
        elif self.op=="finish" and result=="committed" and self.n==48 and self.confirmed==self.total:
            self.result="committed"
        else:self.result="protocol"
        self.sent=self.last_packet=None
        self.retries=0
        self.q+=1
        return True

    def abort(self):
        if self.finished:return None
        if self.op=="finish" and self.sent is not None:
            # The device may have completed just before losing its final receipt.
            self.result="unknown"
            return None
        self.result="cancelled"
        return self._message("abort")
