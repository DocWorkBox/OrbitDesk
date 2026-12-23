"""Narrow Orbit Pet interconnect over the existing authenticated session."""
from __future__ import annotations

import json
import re
import queue
import threading
import time

from . import DISPLAY_BUILDS, EIGHT_PACK_BUILDS, MOTION_BUILDS, BandError, CERT_ID, PACKAGE, wire, theme, power
from .recovery import Recovery
from .incidents import numeric_code
from OrbitDesk import receipts

FACES = ("idle", "thinking", "working", "waiting", "done", "interrupted")
EVENTS = ("show", "light", "hide", "state", "beat", "gap", "exit", "resume")
LIGHT = ("held", "pending", "failed", "unsupported", "released")
COUNTS = ("seq", "frames", "ms", "gap", "ok", "fail", "pending", "phase", "reason", "prev")


def diagnostics(payload: bytes) -> dict | None:
    """Never forward arbitrary fields, text, file paths or device identifiers."""
    if len(payload) > 1024:
        return None
    try:
        doc = json.loads(payload.decode("utf-8"))
        if type(doc) is not dict or doc.get("orbit") != "ack" or type(doc.get("v")) is not int or doc["v"] not in (8,9,10):
            return None
        if doc.get("event") not in EVENTS or doc.get("state") not in FACES or doc.get("light") not in LIGHT:
            return None
        if any(type(doc.get(k)) is not int or not 0 <= doc[k] <= 2**53-1 for k in COUNTS):
            return None
        out={k: doc[k] for k in ("v", "event", "state", "light", *COUNTS)}
        if doc["light"]=="failed" and numeric_code(doc.get("code")):
            out["code"]=doc["code"]
        # Installed builds 11 to 19 extend wire versions 9 and 10. Legacy
        # readers still understand every face, keep-on and exit message.
        release=doc.get("build")
        if type(release) is int and (doc["v"],release) in DISPLAY_BUILDS:
            out["build"]=release
            if release in MOTION_BUILDS:
                if doc.get("sense") in receipts.SENSE:out["sense"]=doc["sense"]
                if doc["event"]=="state" and receipts.valid(doc.get("cid")) and "gesture" not in doc:
                    out["cid"]=doc["cid"]
                if (doc["event"]=="beat" and out.get("sense")=="listening"
                        and (doc.get("gesture"),doc["state"]) in receipts.MOTION_FACES.get(release,())
                        and type(doc.get("gestureAt")) is int and 0<=doc["gestureAt"]<=4102444800000):
                    out.update(gesture=doc["gesture"],gestureAt=doc["gestureAt"])
            level,age=doc.get("level"),doc.get("levelAge")
            if type(level) is int and 0<=level<=255 and type(age) is int and 0<=age<=min(45000,doc["ms"]):
                out.update(level=level,levelAge=age)
        elif "build" in doc:
            # An unknown extended build must never degrade to the legacy wire label.
            out["unknown_build"]=True
        if doc["v"]==10:
            if type(doc.get("assets"))!=int or doc["assets"] not in (0,1):return None
            out["assets"]=doc["assets"]
            if doc.get("skin")==3:
                if not (doc["assets"] and type(doc.get("pack")) is str and re.fullmatch("[0-9a-f]{8}",doc["pack"])):return None
                out["pack"]=doc["pack"]
        if doc["v"] in (9,10):
            limit=8 if out.get("build") in EIGHT_PACK_BUILDS else 3 if doc["v"]==10 else 2
            if type(doc.get("skin"))!=int or not 0<=doc["skin"]<=limit:return None
            out["skin"]=doc["skin"]
        return out
    except (ValueError, UnicodeError, RecursionError):
        return None


def _same_target(info):
    return info.get(1) == [PACKAGE.encode()] and info.get(2) == [CERT_ID]


def _inbound(session, deadline):
    kind, body = session._next(deadline)
    if kind != wire.DATA or not body.startswith(wire.CIPHER):
        return None, None
    from .transport import _cipher
    envelope = wire.unpack(_cipher(session.rx, body[2:]))
    if envelope.get(1)==[2]:
        sample=power.parse(envelope)
        return ("power",sample) if sample else (None,None)
    if envelope.get(1) != [20] or envelope.get(2) not in ([6], [9]) or 22 not in envelope:
        return None, None
    content = wire.nested(envelope, 22)
    if envelope[2] == [6] and 5 in content and _same_target(wire.nested(content, 5)):
        return "connect", None
    if envelope[2] == [9] and 9 in content:
        entry = wire.nested(content, 9)
        if 1 in entry and _same_target(wire.nested(entry, 1)):
            payload=wire.one(entry,2)
            ack = diagnostics(payload)
            if ack:
                return "ack", ack
            if len(payload)<=140:
                try:
                    answer=json.loads(payload.decode('ascii'))
                    if theme.valid_ack(answer):return "pack",answer
                except (ValueError,UnicodeError,RecursionError):pass
    return None, None


def _status(session, ident, connected):
    status = wire.message((1, ident), (2, 1 if connected else 2))
    session._send((1, 20), (2, 7), (22, wire.message((8, status))))


def _face(session, ident, name, skin=None, control=None):
    if name not in FACES:
        raise BandError("INVALID_FACE")
    data={"state":name}
    if control is not None:
        if not isinstance(control,tuple) or len(control) not in (2,4):raise BandError("INVALID_FACE")
        key,enabled=control[:2]
        if not receipts.valid(key) or type(enabled) is not bool:raise BandError("INVALID_FACE")
        data.update(cid=key,sense=int(enabled))
        if len(control)==4:
            level,free=control[2:]
            if not enabled or type(level) is not int or level not in (0,1,2) or type(free) is not bool:
                raise BandError("INVALID_FACE")
            data.update(level=level,free=int(free))
    if type(skin)==int and skin in (0,1,2,4,5,6,7,8):data["skin"]=skin
    content = json.dumps(data, separators=(",", ":")).encode("ascii")
    message = wire.message((1, ident), (2, content))
    session._send((1, 20), (2, 8), (22, wire.message((9, message))))


def _asset(session,ident,payload):
    message=wire.message((1,ident),(2,theme.encode(payload)))
    session._send((1,20),(2,8),(22,wire.message((9,message))))


def receive_interval(source, now, normal):
    """Only local sampling changes. Do not increase the radio send rate."""
    until = getattr(source, "voice_until", None)
    if type(until) in (int, float) and now < until <= now + 1.8:
        return min(normal, .028)
    return normal


def _consume(stream, inbox, finished):
    try:
        while not finished.is_set():
            row = stream.readline(257)
            if not row or len(row) > 256:
                break
            msg = json.loads(row.decode("utf-8"))
            if msg == {"stop": "yes"}:
                break
            if type(msg) is not dict or set(msg) not in ({"state"},{"state","skin"}) or msg["state"] not in FACES:
                break
            if "skin" in msg and (type(msg["skin"])!=int or msg["skin"] not in (0,1,2,4,5,6,7,8)):break
            inbox.put_nowait((msg["state"],msg.get("skin"),getattr(stream,"command_meta",None)))
    except (OSError, ValueError, queue.Full):
        pass
    finally:
        finished.set()


def make_link(state, stream, emit):
    if state not in FACES:
        raise BandError("INVALID_FACE")
    one_shot = stream is None
    observe_only=getattr(stream,"observe_only",False)
    if type(observe_only) is not bool:raise BandError("INVALID_INPUT")

    def send(event, **fields):
        if emit and not one_shot:
            emit({"event": event, **fields})

    def link(session):
        join = not one_shot and getattr(stream,"join",False) is True
        try:
            target = session.open_pet()
        except BandError as e:
            # The already authenticated app listing is authoritative only for
            # absence. Signature failures and invalid replies never get here.
            if not join or str(e)!="NOT_INSTALLED":raise
            send("no_pet",authenticated=True,installed=False)
            return dict(event="stopped",reason="not_installed",screen_verified=False)
        flow=getattr(stream,"themes",None) if not one_shot else None
        extra={"installed_version":getattr(session,"pet_version",None)} if join else {}
        send("requested", open_requested=True, authenticated=True, screen_verified=False,**extra)
        stop = threading.Event()
        inbox = queue.Queue(16)
        if not one_shot:
            threading.Thread(target=_consume, args=(stream, inbox, stop), daemon=True).start()
        desired = (state,None,None)
        journal=getattr(stream,"command_book",None)
        protocol=getattr(session,"pet_version",None) in MOTION_BUILDS
        pending=None
        started = time.monotonic()
        last_seen = None
        last_sent = None
        heartbeat = 10 if getattr(session,"pet_version",None) in EIGHT_PACK_BUILDS else 30
        due = started + 1
        connected = False
        last_ack = None
        holding = False
        recovery = Recovery(send,observe_only=observe_only)
        battery = power.Poll() if not one_shot and getattr(stream,"read_power",False) is True else None
        try:
            while not stop.is_set():
                now = time.monotonic()
                ended = recovery.expired(now)
                if ended:
                    return dict(event="stopped", reason=ended, screen_verified=False)
                if last_seen is None and now - started > 14:
                    raise BandError("NO_APP_RECEIPT")
                if last_seen is not None and now - last_seen > 35 and recovery.window is None:
                    recovery.failed("receipt_lost")
                    raise BandError("RECEIPT_LOST")
                if one_shot and now - started > 15:
                    raise BandError("FACE_NOT_CONFIRMED")
                while not inbox.empty():
                    new = inbox.get_nowait()
                    if new != desired:
                        desired = new
                        pending=new[2][0] if journal and new[2] else None
                        due = min(due, now)
                if flow and recovery.pending is None:
                    packet=flow.next(now)
                    if packet is not None:_asset(session,target,packet)
                    if holding and not flow.hold_skin:due=now
                    holding=flow.hold_skin
                # A foreground app might not report a fresh connection. Send
                # one solicited state after 1s, refresh at 10s for build 16 or newer, or at 30s for older builds.
                if recovery.pending is None and now >= due and (last_sent is None or now - last_sent >= .25):
                    # A quick reply can arrive while the question is queued.
                    # Let the reader supply the new face before transmitting.
                    check = getattr(stream, "allow_waiting", None) if desired[0] == "waiting" else None
                    if check is not None and check() is not True:
                        due = now + .05
                    else:
                        skin=None if flow and flow.hold_skin else desired[1]
                        if protocol and journal and desired[2]:
                            # Keep-alives have a fresh, untracked nonce and
                            # can never acknowledge an earlier lost command.
                            _face(session,target,desired[0],skin,(pending or receipts.new_id(),*desired[2][1:]))
                        else:_face(session,target,desired[0],skin)
                        if pending:
                            journal.transmitted(pending,desired[0])
                            pending=None
                        _status(session, target, True)
                        connected = True
                        # Reads and writes can block. Time the next gap from
                        # the completed send, not the start of this poll.
                        last_sent = time.monotonic()
                        due = last_sent + heartbeat
                        send("sent", state=desired[0])
                try:
                    sampled = time.monotonic()
                    interval = .20 if recovery.pending is not None or holding else receive_interval(stream, sampled, .20)
                    mode, ack = _inbound(session, sampled + interval)
                except TimeoutError:
                    # A quiet live socket, no partial frame, no user stop,
                    # and one fresh hide. Never reopen a disconnected socket.
                    now = time.monotonic()
                    if (not one_shot and not stop.is_set() and not session.decoder.buffer
                            and recovery.reserve(now)):
                        if stop.is_set():
                            break
                        session.launch_installed(target)
                        send("recovery_requested", screen_verified=False)
                        last_sent = None
                        due = now + 1
                    continue
                if mode == "connect":
                    if recovery.window is not None:continue
                    recovery.cancel("app_connecting")
                    if last_sent is None:
                        due = time.monotonic()
                    else:
                        _status(session, target, True)
                    continue
                if mode=="pack" and flow:
                    flow.reply(ack,time.monotonic())
                    continue
                if mode=="power" and battery:
                    battery.observed(time.monotonic())
                    send("power",**ack)
                    continue
                if mode != "ack":
                    continue
                if ack.get("build") in EIGHT_PACK_BUILDS and heartbeat!=10:
                    heartbeat=10
                    if last_sent is not None:due=min(due,last_sent+heartbeat)
                mark = (ack["phase"], ack["seq"])
                if mark == last_ack:
                    continue
                last_ack = mark
                protocol=ack.get("build") in MOTION_BUILDS
                if journal:journal.observe(ack)
                last_seen = time.monotonic()
                if flow:flow.observe(ack,last_seen)
                send("ack", receipt=ack)
                if one_shot and ack["event"] in ("hide", "exit"):
                    raise BandError("APP_HIDDEN")
                if not one_shot:
                    was_pending = recovery.pending is not None
                    reason = recovery.observe(ack, last_seen)
                    if reason:
                        return dict(event="stopped", reason=reason, screen_verified=False)
                    if was_pending and recovery.pending is None:
                        due = last_seen
                    # This read has no bearing on liveness or recovery. Do not
                    # add traffic while uploading, recovering or shutting down.
                    if (battery and not stop.is_set() and recovery.pending is None
                            and recovery.proving is None
                            and not (flow and (flow.upload is not None or flow.hold_skin))
                            and battery.due(ack,last_seen,guard=recovery)):
                        session._send((1,2),(2,1))
                if one_shot and last_sent is not None and ack["event"] == "state" and ack["state"] == desired[0]:
                    return dict(acknowledged=True, state=desired[0], receipt=ack, screen_verified=False)
            return dict(event="stopped", reason="input_closed", screen_verified=False)
        except (OSError, BandError):
            recovery.failed("disconnected_or_protocol_error")
            raise
        finally:
            stop.set()
            recovery.cancel("input_closed")
            if flow:flow.closed()
            if connected:
                try:
                    _status(session, target, False)
                except (OSError, BandError):
                    pass

    return link
