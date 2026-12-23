"""Windows client for an owner-selected, bonded Android phone.

Only the fixed service UUID can be contacted. The app offers no server on Windows,
no general-purpose socket, no installation command and no arbitrary relay.
"""
from __future__ import annotations

import ctypes as c
from dataclasses import dataclass,field
import hashlib
import os
import re
import secrets
import select
import socket
import struct
import time
import unicodedata
import uuid

from OrbitDesk.band import BandError
from OrbitDesk.band.link import FACES,diagnostics,receive_interval
from OrbitDesk.band.recovery import Recovery
from OrbitDesk.band.windows import known_peers

SERVICE=uuid.UUID("ba689ab0-8838-421c-a6d0-e0d300fa1824")


@dataclass(frozen=True)
class Peer:
    address:int=field(repr=False)
    name:str=field(repr=False)

    @property
    def identifier(self):
        return hashlib.sha256(b"OrbitDesk-Android-v1"+self.address.to_bytes(6,"big")).hexdigest()[:16]


def candidate(info):
    if not (info.authenticated and info.remembered and 0<info.address<2**48 and
            (info.device_class & 0x1F00)==0x0200):return None
    label=" ".join("".join(ch for ch in unicodedata.normalize("NFKC",info.name)
                              if not unicodedata.category(ch).startswith("C")).split())[:44]
    if not label:return None
    return Peer(info.address,label)


def paired():
    return known_peers(candidate)


def unique():
    devices=paired()
    names=[d.name.casefold() for d in devices]
    return [d for d in devices if names.count(d.name.casefold())==1]


def listing():
    return [dict(phone_id=d.identifier,name=d.name) for d in unique()]


def selected(ident):
    if type(ident) is not str or not re.fullmatch("[0-9a-f]{16}",ident):raise BandError("PHONE_UNKNOWN")
    matches=[d for d in unique() if d.identifier==ident]
    if len(matches)!=1:raise BandError("PHONE_UNKNOWN")
    return matches[0]


def address(number):
    # Windows SDK ws2bth.h: one-byte packing, service class GUID, port 0 for SDP.
    if type(number) is not int or not 0<number<2**48:raise BandError("PHONE_UNKNOWN")
    return struct.pack("<HQ16sI",32,number,SERVICE.bytes_le,0)


def secure(sock):
    # SOL_RFCOMM, SO_BTH_AUTHENTICATE and SO_BTH_ENCRYPT.
    sock.setsockopt(3,c.c_int32(0x80000001).value,1)
    sock.setsockopt(3,2,1)


def connect(sock,peer,stopping):
    if os.name!="nt" or int(socket.AF_BLUETOOTH)!=32:raise BandError("WINDOWS_REQUIRED")
    system=c.WinDLL("Ws2_32.dll",winmode=0x800)
    system.connect.argtypes=[c.c_size_t,c.c_void_p,c.c_int]
    system.connect.restype=c.c_int
    system.WSAGetLastError.argtypes=[]
    system.WSAGetLastError.restype=c.c_int
    target=c.create_string_buffer(address(peer.address))
    sock.setblocking(False)
    secure(sock)
    if stopping():raise BandError("CANCELLED")
    if system.connect(sock.fileno(),c.byref(target),30)==0:return
    if system.WSAGetLastError() not in (10035,10036):raise BandError("PHONE_CONNECT")
    until=time.monotonic()+19
    while not stopping() and time.monotonic()<until:
        _,writes,failures=select.select([], [sock],[sock],.15)
        if failures:raise BandError("PHONE_CONNECT")
        if writes:
            if sock.getsockopt(socket.SOL_SOCKET,socket.SO_ERROR):raise BandError("PHONE_CONNECT")
            return
    raise BandError("CANCELLED" if stopping() else "PHONE_CONNECT")


class Lines:
    def __init__(self):
        self.buffer=bytearray()

    def add(self,chunk):
        if not chunk:raise BandError("PHONE_CLOSED")
        if len(self.buffer)+len(chunk)>4096:raise BandError("PHONE_FRAME")
        self.buffer.extend(chunk)

    def take(self):
        end=self.buffer.find(b"\n")
        if end<0:
            if len(self.buffer)>1030:raise BandError("PHONE_FRAME")
            return None
        if not 0<end<=1030:raise BandError("PHONE_FRAME")
        line=bytes(self.buffer[:end])
        del self.buffer[:end+1]
        if not re.fullmatch(rb"[\x20-\x7e]+",line):raise BandError("PHONE_FRAME")
        return line


def face(now):
    value,skin=now
    if value not in FACES or (skin is not None and (type(skin)!=int or skin not in (0,1,2))):
        raise BandError("INVALID_FACE")
    return ("FACE "+value+" "+("-" if skin is None else str(skin))+"\n").encode("ascii")


def communicate(sock,current,emit,stopping,*,observe_only=False):
    if type(observe_only) is not bool:raise BandError("INVALID_INPUT")
    def send(event,**fields):emit(dict(event=event,**fields))
    def write(payload):
        sock.settimeout(2)
        sock.sendall(payload)
    lines=Lines()
    def read(interval=.14):
        line=lines.take()
        if line is not None:return line
        sock.settimeout(interval)
        try:buf=sock.recv(2048)
        except TimeoutError:return None
        lines.add(buf)
        return lines.take()

    if stopping():return "input_closed"
    nonce=secrets.token_hex(8).encode("ascii")
    write((b"OBSERVE/1 " if observe_only else b"ORBIT/1 ")+nonce+b"\n")
    until=time.monotonic()+14
    failure="PHONE_OBSERVE" if observe_only else "PHONE_HANDSHAKE"
    while not stopping():
        if time.monotonic()>=until:raise BandError(failure)
        # Legacy receivers may close the channel on an unknown greeting.
        # Treat that as no confirmation. Never retry with normal permissions.
        try:hello=read()
        except BandError as error:
            if not observe_only or str(error)!="PHONE_CLOSED":raise
            raise BandError(failure) from None
        except OSError:
            raise BandError(failure if observe_only else "PHONE_CLOSED") from None
        if hello is None:continue
        expected=b"OBSERVER " if observe_only else b"READY "
        if hello!=expected+nonce or lines.buffer:
            raise BandError(failure)
        break
    if stopping():return "input_closed"
    write(b"OPEN\n")
    send("requested",authenticated=False,installed=True,open_requested=True,route="phone",screen_verified=False)
    recovery=Recovery(send,observe_only=observe_only)
    started=time.monotonic()
    last=None
    last_sent=None
    last_seen=None
    mark=None
    due=started+.75
    try:
        while not stopping():
            now=time.monotonic()
            ended=recovery.expired(now)
            if ended:return ended
            if last_seen is None and now-started>=20:raise BandError("NO_APP_RECEIPT")
            if last_seen is not None and now-last_seen>=35 and recovery.window is None:raise BandError("RECEIPT_LOST")
            desired=current()
            if (recovery.pending is None and (now>=due or (last is not None and last!=desired))
                    and (last_sent is None or now-last_sent>=.32) and not stopping()):
                write(face(desired))
                last=desired
                last_sent=time.monotonic()
                due=last_sent+27
                send("sent",state=desired[0])
            line=read(.14 if recovery.pending is not None else receive_interval(current,time.monotonic(),.14))
            if line is None:
                if not stopping() and not lines.buffer and recovery.reserve(time.monotonic()):
                    if stopping():return "input_closed"
                    write(b"OPEN\n")
                    send("recovery_requested",screen_verified=False)
                    last=last_sent=None
                    due=time.monotonic()+.75
                continue
            if not line.startswith(b"ACK "):raise BandError("PHONE_FRAME")
            ack=diagnostics(line[4:])
            if not ack:raise BandError("PHONE_FRAME")
            fresh=(ack["phase"],ack["seq"])
            if mark==fresh:continue
            mark=fresh;last_seen=time.monotonic()
            send("ack",receipt=ack)
            pending=recovery.pending is not None
            ended=recovery.observe(ack,last_seen)
            if ended:return ended
            if pending and recovery.pending is None:due=last_seen
        return "input_closed"
    except (BandError,OSError):
        recovery.failed("disconnected_or_protocol_error")
        raise
    finally:recovery.cancel("input_closed")


def run(ident,current,emit,stopping,*,observe_only=False):
    peer=selected(ident)
    state="PHONE_CONNECT"
    try:
        with socket.socket(socket.AF_BLUETOOTH,socket.SOCK_STREAM,socket.BTPROTO_RFCOMM) as sock:
            connect(sock,peer,stopping)
            if peer!=selected(ident):raise BandError("PHONE_UNKNOWN")
            state="PHONE_CLOSED"
            return communicate(sock,current,emit,stopping,observe_only=observe_only)
    except OSError:
        raise BandError(state) from None
