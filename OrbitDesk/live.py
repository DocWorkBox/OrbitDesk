"""Private state for the independent 9 NFC link and its read-only status bridge."""
import hashlib
import json
import os
from pathlib import Path
import re
import queue
import subprocess
import sys
import time
import threading
from OrbitDesk import checkfaces, receipts, update_idle
from OrbitDesk.pace import WorkFeed
from OrbitDesk.band import PACKAGE, KNOWN_BUILDS, CACHE_BUILDS, EIGHT_PACK_BUILDS, MOTION_BUILDS, SENSITIVITY_BUILDS, VERSION, BandError
from OrbitDesk.band import theme, health
from OrbitDesk.band.recovery import adjacent, held, RECEIPT_MAX_AGE
try:
    from OrbitDesk.phone import relay
except ModuleNotFoundError as missing:
    if missing.name!="OrbitDesk.phone" or not getattr(sys,"frozen",False):raise
    relay=None
from OrbitDesk.faces import facepacks
from OrbitDesk.band.__main__ import execute
from OrbitDesk.band.link import FACES, receive_interval
from OrbitDesk.voice import locks, station, web

HOME=web.HOME/"direct"
LOCK=HOME/"connection.lock"
STOP=HOME/"stop"
FACE=HOME/"preview.json"
MOTION=HOME/"motion.json"
WORK=HOME/"work.json"
ORDER=HOME/"theme-request.json"
CANCEL=HOME/"theme-cancel"
STOCK=facepacks.STOCK_SLOTS
SLOT_NAMES={slot:key for key,slot in STOCK.items()}
STATUS=HOME/"health.json"
DIALING=frozenset(("KEY","TRAY","PANEL","KEYWORD","DIALING","WAIT_FOR_USER_CALL","MIC_ONLY"))
SPEECH={**dict.fromkeys(DIALING,"waiting"),"LISTENING":"thinking","SPEAKING":"working","FACE":"done"}
CALL_FAILURES=station.WEB_FAILURES|frozenset(("WEB_NOT_READY","DIAL_REFUSED","NO_CALL","NO_DUPLEX","MEDIA_LOST",
    "ROUTE_CONFLICT","METER_UNAVAILABLE","OTHER_DEVICE","CALL_LIMIT","CLOSED","DETECTOR_STALLED"))
CONNECTION_ERRORS=frozenset(("DOCK_OFFLINE","DOCK_CHANGED","RECONNECTING","RECONNECT_FAILED",
    "AUDIO_ROUTE","CHECK_REQUIRED","NO_METER","NO_MIC","NO_SPEAKER","NOT_READY","SETTINGS_UNAVAILABLE",
    "NOT_BOUND","MIC_ERROR","MIC_TIMEOUT","MIC_DENIED","SPEAKER_LOST","MIC_LOST","PORTS_LOST"))
END_SMILE=2.8


def load(path):
    try:
        obj=json.loads(path.read_text(encoding="utf-8"))
        return obj if type(obj) is dict else {}
    except (OSError,ValueError):return {}


def save(path,data):
    tmp=path.with_suffix(".%s.tmp"%os.getpid())
    tmp.write_text(json.dumps(data,separators=(",",":")),encoding="utf-8")
    for _ in range(5):
        try:
            os.replace(tmp,path)
            return True
        except PermissionError:time.sleep(.02)
    tmp.unlink(missing_ok=True)
    return False


def running():
    if not LOCK.exists():return False
    try:
        with locks.exclusive(LOCK):return False
    except locks.Failure as e:return str(e)=="BUSY"


_END_ERRORS=frozenset(("RECEIPT_LOST","RECOVERY_FAILED","TRANSPORT_ERROR","LINK_FAILED",
    "LINK_OFFLINE","LINK_TIMEOUT","DEVICE_REJECTED","DISCONNECTED","LINK_PROTOCOL","TIMEOUT"))
_END_NOTES=(_END_ERRORS | frozenset(health.ENDS)) - {"input_closed","error"}

def _safe_end(raw):
    if not isinstance(raw,dict):return None
    reason=raw.get("reason")
    if type(reason) is not str or reason not in _END_NOTES:return None
    if not health.valid(raw.get("ack")) or not raw["ack"]:return None
    stamp=raw.get("at")
    if type(stamp) is not int or not 0<stamp<=time.time()+2:return None
    result={"at":stamp,"reason":reason,"ack":raw["ack"]}
    for k in ("frames","hides","gaps"):
        if health.valid(raw.get(k)):result[k]=raw[k]
    return result

def previous_end():
    return _safe_end(load(HOME/"previous-end.json"))

def remember_end(data):
    # Do not overwrite a useful end-of-session record with a failed new dial.
    if data.get("route")!="direct":return
    reason=data.get("end")
    if reason=="error":
        code=data.get("error")
        reason=code if type(code) is str and code in _END_ERRORS else "LINK_FAILED"
    row=_safe_end(dict(data,reason=reason,at=int(time.time())))
    if row:
        try:save(HOME/"previous-end.json",row)
        except OSError:pass

def info():
    active=running()
    d=load(STATUS)
    fields=dict(state="OFF",route=None,ack=0,light=None,frames=0,fail=0,ok_count=0,version=None,active_pack=None,
                assets=False,sync="idle",completed=0,cached=0,sync_error=None)
    if d.get("route") in ("phone","direct"):fields["route"]=d["route"]
    if d.get("version") in KNOWN_BUILDS and type(d["version"]) is int:
        fields["version"]=d["version"]
        stamp=d.get("version_at")
        # Older builds recorded a confirmed session but no receipt wall time.
        # Keep that session's modification time explicitly labelled as history.
        if stamp is None and not active and health.valid(d.get("ack")) and d["ack"]>0:
            try:stamp=int(STATUS.stat().st_mtime)
            except OSError:pass
        if type(stamp) is int and 0<stamp<=time.time()+1:
            fields["version_at"]=stamp
    for key in ("ack","frames","fail","ok_count","completed","cached"):
        if health.valid(d.get(key)):fields[key]=d[key]
    if d.get("light") in ("held","released","pending","failed","unsupported"):fields["light"]=d["light"]
    fields["assets"]=active and fields["route"]=="direct" and d.get("assets") is True
    if active and d.get("sync") in ("syncing","confirming","applied","failed","cancelled"):
        fields["sync"]=d["sync"]
        if d.get("sync_error") in ("unknown","display","unsupported","verify","changed","hidden","size","io",
                                    "selection","timeout","disconnected"):fields["sync_error"]=d["sync_error"]
    if d.get("state")=="ERROR":
        fields["state"]="ERROR"
        x=d.get("error")
        fields["error"]=x if type(x) is str and re.fullmatch("[A-Z0-9_]{2,48}",x) else "LINK_FAILED"
    elif active:
        fields["state"]=d["state"] if d.get("state") in ("LINKED","SENT","ACK","RECOVERING") else "STARTING"
    elif d.get("state") in ("STARTING","LINKED","SENT","ACK","RECOVERING"):
        fields.update(state="ERROR",error="LINK_OFFLINE")
        d["end"]="lost_process"
    stats=health.view(d,active,time.monotonic())
    # This is an app receipt. It does not prove that the panel emits light.
    face=d.get("reported_face")
    fields["reported_face"]=face if (active and fields["state"]=="ACK" and fields["ack"]>0
        and stats.get("fresh") is True and stats.get("last_event") not in ("hide","exit","gap")
        and type(face) is str and face in FACES) else None
    # v8 receipts carry a face name only. Never turn a missing slot or a
    # cached session into evidence that a watch accepted the desktop choice.
    pack=d.get("active_pack")
    if fields["reported_face"] and fields["version"] and fields["version"]>=9:
        if (isinstance(pack,str) and pack in STOCK and (STOCK[pack]<3 or fields["version"] in EIGHT_PACK_BUILDS)) or (pack=="custom" and fields["version"] in CACHE_BUILDS):
            fields["active_pack"]=pack
    proof=d.get("custom_sha256")
    if (fields["active_pack"]=="custom" and fields["sync"]=="applied" and fields["completed"]==48
            and fields["assets"] and fields["light"]=="held"
            and type(proof) is str and re.fullmatch("[a-f0-9]{64}",proof)):
        fields["custom_sha256"]=proof
    fields["observe_only"]=d.get("observe_only") is True
    returns=d.get("returns")
    fields["returns"]=(returns if fields["observe_only"] and health.valid(returns)
                       and returns<=stats["hides"] else 0)
    fields["responses"]=checkfaces.response_view(d.get("responses"))
    fields["sweep"]=checkfaces.view(load(HOME/"cycle.json"),active)
    if active and fields["route"]=="direct" and fields["version"] in MOTION_BUILDS:
        selection=motion_selection(d.get("handoff"),legacy_view=True)
        fields["sense_requested"]=selection.get("enabled") is True
        if fields["version"] in SENSITIVITY_BUILDS:fields["motion_level"]=motion_level(selection)
        if stats.get("fresh") is True and d.get("sense") in receipts.SENSE:
            fields["sense"]=d["sense"]
        book=receipts.snapshot()
        if book.motion:
            fields["gesture"]=book.motion["action"]
            fields["gesture_at"]=book.motion["received_at"]
            fields["gesture_face"]=book.motion["local_face"]
        row=book.command()
        if row:fields.update(command_stage=row["stage"],command_face=row["face"])
    previous=previous_end()
    if previous:fields["previous_end"]=previous
    return dict(fields,**stats,running=active,screen_verified=False)


def update_marker(device_id):
    # Match only this live session. Never store a device address, reusable
    # identifier or authorization in the shared health/status interface.
    nonce=os.urandom(12).hex()
    return nonce+hashlib.sha256((nonce+device_id).encode("ascii")).hexdigest()


def same_session(device_id,marker):
    return (type(device_id) is str and bool(re.fullmatch("[a-f0-9]{16}",device_id))
            and type(marker) is str and bool(re.fullmatch("[0-9a-f]{88}",marker))
            and marker[24:]==hashlib.sha256((marker[:24]+device_id).encode("ascii")).hexdigest())


def session_matches(device_id,view,marker=None):
    if not (view.get("running") is True and view.get("route")=="direct"
            and view.get("state")=="ACK" and view.get("fresh") is True and view.get("reported_face")
            and view.get("version") in KNOWN_BUILDS):return False
    return same_session(device_id,marker if marker is not None else load(STATUS).get("handoff"))


def update_matches(device_id,view,marker=None):
    return (session_matches(device_id,view,marker) and view["version"]<VERSION
            and view.get("sync") not in ("syncing","confirming")
            and view.get("sweep",{}).get("stage")!="active")


def pause_for_update(device_id):
    marker=load(STATUS).get("handoff")
    if not same_session(device_id,marker):raise BandError("UPDATE_TARGET_CHANGED")
    # A normal animation change briefly turns ACK into SENT. Only wait for
    # that gap on the very same authenticated session. A new nonce, even for
    # the same physical device, requires a new validation.
    view=info()
    prior=view.get("version")
    for step in range(51):
        if (view.get("version")!=prior or load(STATUS).get("handoff")!=marker
                or view.get("last_event") in ("hide","exit","gap")):
            raise BandError("UPDATE_TARGET_CHANGED")
        if voice_busy(load(station.STATUS)) or ORDER.exists():raise BandError("BUSY")
        if update_matches(device_id,view,marker):break
        if not (view.get("running") is True and view.get("route")=="direct" and view.get("state")=="SENT"
                and view.get("fresh") is True and type(view.get("ack")) is int and view["ack"]>0
                and prior in KNOWN_BUILDS and prior<VERSION and view.get("sync") not in ("syncing","confirming")
                and view.get("sweep",{}).get("stage")!="active"):
            raise BandError("UPDATE_TARGET_CHANGED")
        if step==50:raise BandError("UPDATE_RECEIPT_TIMEOUT")
        time.sleep(.05)
        view=info()
    # The stop signal is private to this generation. A racing new link,
    # even to the same band, does not inherit or consume an old request.
    path=HOME/(marker[:24]+".pause")
    if load(STATUS).get("handoff")!=marker:raise BandError("UPDATE_TARGET_CHANGED")
    try:path.touch(exist_ok=False)
    except FileExistsError:raise BandError("BUSY") from None
    for _ in range(48):
        if not running():return
        if load(STATUS).get("handoff") not in (None,marker):break
        time.sleep(.15)
    path.unlink(missing_ok=True)
    raise BandError("UPDATE_RELEASE_TIMEOUT")


def voice_busy(voice):
    mode=voice.get("state")
    return (type(mode) is str and mode in (set(SPEECH)-{"STARTING","CONNECTING_DOT","FACE"}) | {"RELEASING"}
            and fresh(voice,time.time(),17))


def test_faces(stop=False):
    state=info()
    if not state.get("running"):raise BandError("NO_LINK")
    if not stop:
        if (state.get("route") not in ("direct","phone") or state.get("state")!="ACK"
                or not state.get("ack") or state.get("fresh") is not True or state.get("light")!="held"
                or state.get("last_event") in ("hide","exit","gap")):
            raise BandError("CHECK_FACE_LINK")
        if (state.get("sync") in ("syncing","confirming") or ORDER.exists()
                or state.get("sweep",{}).get("stage")=="active"
                or voice_busy(load(station.STATUS))):
            raise BandError("BUSY")
    elif load(FACE).get("check")!="start":
        raise BandError("CHECK_FACE_LINK")
    command=dict(check="stop" if stop else "start",at=time.monotonic())
    save(FACE,command)
    if load(FACE)!=command:raise BandError("CHECK_FACE_LINK")
    return {"queued":True}


def stop_sweep_for_selection():
    # Only a genuine manual choice takes precedence. Opening the library,
    # frame previews, invalid imports and normal polling must not start tests.
    if running() and load(FACE).get("check")=="start":
        save(FACE,dict(check="stop",at=time.monotonic()))


def preview(state):
    if state not in FACES:raise BandError("INVALID_FACE")
    if not running():raise BandError("NO_LINK")
    key=receipts.new_id()
    if not save(FACE,dict(state=state,at=time.time(),cid=key)):raise BandError("PREVIEW_BUSY")
    return {"queued":True,"screen_verified":False,"id":key}


def motion_level(selection):
    level=selection.get("level")
    return level if type(level) is int and level in (0,1,2) else 1


def motion_file(device_id):
    if type(device_id) is not str or not re.fullmatch("[a-f0-9]{16}",device_id):
        raise BandError("SELECT_DEVICE")
    return MOTION.with_name("gesture-"+device_id+".json")


def _motion_prefs(device_id):
    path=motion_file(device_id)
    try:
        if path.is_symlink() or path.stat().st_size>96:return {}
    except OSError:return {}
    raw=load(path)
    if (set(raw)!={"enabled","level"} or type(raw.get("enabled")) is not bool
            or type(raw.get("level")) is not int or raw["level"] not in (0,1,2)):return {}
    return raw


def bind_motion(device_id,marker,build,sense):
    # Store the association only in the private, temporary control file.
    # Never export it through telemetry. Start only on a real app receipt.
    if (build not in MOTION_BUILDS or sense not in receipts.SENSE
            or not same_session(device_id,marker)):return False
    try:return save(MOTION,dict(owner=device_id,session=marker[:24]))
    except OSError:return False


def motion_selection(marker=None,*,legacy_view=False):
    slot=load(MOTION)
    if "owner" not in slot and "session" not in slot:
        # An older worker can still report its flat per-session flag.
        # A bound feed never accepts this as a preference for its device.
        return slot if marker is None or legacy_view else {}
    if marker is None:marker=load(STATUS).get("handoff")
    owner=slot.get("owner")
    if not same_session(owner,marker) or slot.get("session")!=marker[:24]:return {}
    return _motion_prefs(owner)


def _legacy_owner(marker):
    if type(marker) is not str or not re.fullmatch("[0-9a-f]{88}",marker):return None
    from OrbitDesk.band.windows import paired_devices
    try:
        matches=[row.identifier for row in paired_devices() if same_session(row.identifier,marker)]
    except (OSError,ValueError,BandError):return None
    return matches[0] if len(matches)==1 else None


def migrate_motion():
    """Carry forward a live opt-in on an older direct worker without restarting it."""
    old=load(MOTION)
    if old.get("enabled") is not True or set(old)-{"enabled","level"}:return False
    row=load(STATUS)
    marker=row.get("handoff")
    if (row.get("route")!="direct" or row.get("state") not in ("SENT","ACK")
            or row.get("version") not in MOTION_BUILDS or not row.get("ack") or not running()):return False
    owner=_legacy_owner(marker)
    if (not owner or motion_file(owner).exists() or load(STATUS).get("handoff")!=marker
            or load(MOTION)!=old or not running()):return False
    return save(motion_file(owner),dict(enabled=True,level=motion_level(old)))


def set_motion(enable,level=None):
    if type(enable) is not bool or (level is not None and
            (not enable or type(level) is not int or level not in (0,1,2))):raise BandError("INVALID_INPUT")
    slot=load(MOTION)
    marker=load(STATUS).get("handoff") if STATUS.parent==MOTION.parent else None
    scoped="owner" in slot or "session" in slot
    owner=slot.get("owner") if scoped else _legacy_owner(marker)
    if scoped and (not same_session(owner,marker) or slot.get("session")!=marker[:24]):
        raise BandError("NO_LINK")
    view=info()
    if enable and not (view.get("running") is True and view.get("fresh") is True
            and view.get("route")=="direct" and view.get("version") in MOTION_BUILDS
            and (level is None or view.get("version") in SENSITIVITY_BUILDS)
            and view.get("state") in ("SENT","ACK") and view.get("sense") in receipts.SENSE):
        raise BandError("NO_LINK")
    if owner:
        previous=_motion_prefs(owner) or slot
        if load(STATUS).get("handoff")!=marker:raise BandError("NO_LINK")
        saved=dict(enabled=enable,level=motion_level(previous) if level is None else level)
        if not save(motion_file(owner),saved):raise BandError("PREVIEW_BUSY")
        if scoped:return {"queued":True,"remembered":True}
        level=saved["level"]
    # Compat with a previous direct worker that still polls the flat file.
    if not enable:MOTION.unlink(missing_ok=True)
    else:
        selection=dict(enabled=True)
        if view.get("version") in SENSITIVITY_BUILDS:selection["level"]=1 if level is None else level
        if not save(MOTION,selection):raise BandError("PREVIEW_BUSY")
    return {"queued":True,"remembered":bool(owner)}


def signal(state,now):
    if state not in FACES:raise BandError("INVALID_FACE")
    save(WORK,dict(state=state,at=now))


def validated_art(ident,digest):
    if (type(ident) is not str or type(digest) is not str or not re.fullmatch("[a-f0-9]{64}",digest)):
        raise BandError("THEME_INVALID")
    try:
        pack=facepacks.Library().get(ident)
        if pack.stock or pack.describe()["sha256"]!=digest:raise BandError("THEME_CHANGED")
        return pack
    except (OSError,facepacks.Invalid):
        raise BandError("THEME_CHANGED") from None


def publish(args):
    if set(args)!={"id","sha256","confirmed"} or args.get("confirmed") is not True:
        raise BandError("CANCELLED")
    view=info()
    if (not view.get("running") or view["state"]!="ACK" or not view["ack"] or
            view.get("route")!="direct" or view.get("fresh") is not True or
            view.get("version") not in CACHE_BUILDS or view.get("assets") is not True):
        raise BandError("THEME_NOT_READY")
    if (view.get("sync") in ("syncing","confirming") or ORDER.exists()
            or view.get("sweep",{}).get("stage")=="active"):raise BandError("BUSY")
    theme.inspect(validated_art(args["id"],args["sha256"]))
    CANCEL.unlink(missing_ok=True)
    # Publish a complete fixed-schema request as a single local rename.
    notice=dict(id=args["id"],sha256=args["sha256"],at=time.time())
    temp=ORDER.with_suffix(".%s.tmp"%os.getpid())
    try:
        temp.write_text(json.dumps(notice,separators=(",",":")),encoding="ascii")
        if ORDER.exists():raise BandError("BUSY")
        temp.rename(ORDER)
    except FileExistsError:raise BandError("BUSY") from None
    finally:temp.unlink(missing_ok=True)
    return {"queued":True,"screen_verified":False}


def cancel_publish():
    if not running():raise BandError("NO_LINK")
    CANCEL.touch()
    return {"requested":True}


class ThemeFlow:
    def __init__(self,notify):
        self.notify=notify
        self.upload=None
        self.capable=False
        self.name=self.check=self.applied=None
        self.hold_skin=False
        self.first=self.previous=self.deadline=None
        self.wake=0
        self.ready_at=0
        self.last_read=-1

    def _emit(self,state,error=None):
        self.notify(dict(sync=state,sync_error=error,
            completed=self.upload.n if self.upload else 0,
            cached=self.upload.cached if self.upload else 0))

    def _finish(self,error=None):
        self._emit("cancelled" if error=="cancelled" else "failed" if error else "applied",error)
        self.upload=None
        self.first=self.previous=self.deadline=None
        self.hold_skin=False

    def _request(self):
        order=load(ORDER)
        ORDER.unlink(missing_ok=True)
        if CANCEL.exists():
            self._finish("cancelled")
            return
        if set(order)!={"at","id","sha256"} or not fresh(order,time.time(),10):
            self._finish("stale")
            return
        self.name,self.check=order["id"],order["sha256"]
        try:
            self.upload=theme.Upload(validated_art(self.name,self.check))
        except BandError as exc:
            self._finish("size" if str(exc)=="THEME_SIZE" else "changed")
            return
        self._emit("syncing")

    def next(self,now):
        if self.ready_at and now>=self.ready_at:
            self.hold_skin=False
            self.ready_at=0
        if not self.capable:return None
        try:
            if not self.upload and now>=self.wake:
                self.wake=now+.16
                if ORDER.is_file():self._request()
            if not self.upload:return None
            if now-self.last_read>=.12:
                self.last_read=now
                if CANCEL.is_file():
                    pkt=self.upload.abort()
                    self._finish("cancelled" if pkt is not None else "unknown")
                    return pkt
            if self.deadline is not None:
                if now>=self.deadline:self._finish("unknown")
                return None
            packet=self.upload.next(now)
            if packet and packet["op"]=="finish":self.hold_skin=True
            if self.upload.finished:self._finish(self.upload.result)
            return packet
        except OSError:
            self._finish("io")
            return None

    def reply(self,ack,now):
        if not self.upload or not self.upload.accept(ack):return
        if self.upload.result=="committed":
            self.deadline=now+23
            self._emit("confirming")
        elif self.upload.finished:self._finish(self.upload.result)
        elif ack["result"]=="saved":self._emit("syncing")

    def observe(self,ack,now):
        foreground=ack.get("event") not in ("exit","hide")
        self.capable=foreground and ack.get("v")==10 and ack.get("assets")==1
        if self.applied and foreground and (ack.get("skin")!=3 or ack.get("pack")!=self.applied):
            self.applied=None
            if not self.upload:
                try:
                    stock=(web.HOME/"faces"/"selected.txt").read_text("ascii").strip() in STOCK
                except (OSError,UnicodeError):stock=False
                if stock:self._emit("idle")
                else:self._finish("display")
        if not self.upload:return
        if not self.capable:
            self._finish("hidden" if not foreground else "unsupported")
            return
        if self.deadline is None:return
        if now>=self.deadline:
            self._finish("unknown")
            return
        if ack.get("skin")!=3 or ack.get("pack")!=self.upload.token:
            if self.first is not None:self._finish("display")
            return
        # A file commit is not an animation receipt. Start over after a lapse,
        # a new page, a counter reset or a missed callback. Intermediate
        # state messages may arrive faster than the next keep-on attempt.
        if not held(ack):
            self.first=self.previous=None
            return
        last=self.previous
        self.previous=(ack,now)
        if (not last or not adjacent(last[0],ack,(now-last[1])*1000)
                or now-self.first[1]>=RECEIPT_MAX_AGE
                or ack["ms"]-self.first[0]["ms"]>=1000*RECEIPT_MAX_AGE):
            self.first=self.previous
            return
        base,when=self.first
        if (now-when<.4 or ack["ms"]<=base["ms"] or ack["frames"]<=base["frames"]
                or ack["ok"]<=base["ok"]):return
        try:
            validated_art(self.name,self.check)
            facepacks.Library().choose(self.name)
        except (OSError,ValueError,BandError):
            self._finish("selection")
            return
        self.applied=self.upload.token
        self._finish()
        self.ready_at=now+1
        self.hold_skin=True

    def closed(self):
        if self.upload:self._finish("unknown" if self.hold_skin else "disconnected")
        self.capable=False


def fresh(data,now,seconds):
    at=data.get("at")
    return type(at) in (int,float) and now-seconds<at<=now


def active_work(work,now):
    """Expire events once, using the same boundary for inputs and display."""
    if not work or work.get("state") not in FACES:return False
    return fresh(work,now,{"done":10,"interrupted":15,"waiting":150}.get(work["state"],90))


def call_face(now,voice):
    """Only use this attempt. Media playback is not evidence of Dot speaking."""
    phase=voice.get("state")
    if type(phase) is not str or not fresh(voice,now,17):return None
    if phase in CONNECTION_ERRORS or (phase in CALL_FAILURES and fresh(voice,now,5)):return "interrupted"
    if phase in DIALING:return "waiting"
    attempt=station.call_timing(voice.get("attempt"))
    active=voice.get("web") is True and "ui" in attempt and "duplex" in attempt
    if phase in ("LISTENING","SPEAKING","RELEASING"):
        if not active or "finish" in attempt or "result" in attempt:return "waiting"
        return "working" if phase=="SPEAKING" and "signal" in attempt else "thinking"
    if phase=="FACE":return "done"
    # The service may already be back in LOCAL_KEYWORD after a hangup.
    # Tie the smile to the actual event so status refreshes cannot prolong it.
    ended=voice.get("face_ended_at")
    if type(ended) in (int,float) and 0<=now-ended<END_SMILE:
        if (active and "finish" in attempt and attempt.get("result") in ("ENDED","STOPPED")
                and "issue" not in attempt):return "done"
        if attempt.get("result") in CALL_FAILURES:return "interrupted"
    return None


def desired(now,custom,voice,work=None):
    call=call_face(now,voice)
    if call:return call
    if custom.get("state") in FACES and fresh(custom,now,6):return custom["state"]
    if active_work(work,now):return work["state"]
    return "idle"


class DockSignal:
    """Read only endpoint presence when the voice service is not watching.

    No audio stream, speaker selection, reconnection, or change to system roles.
    An absent choice or an unavailable meter does not prove an outage.
    """
    WATCHING=frozenset(("LOCAL_KEYWORD","BUTTON_READY","PANEL_READY","LISTENING","SPEAKING"))
    def __init__(self):
        self.last=None
        self.reader=None

    def record(self,now,sample):
        if (not isinstance(sample,dict) or sample.get("ok") is not True or
                any(type(sample.get(k)) is not int or sample[k]<0 for k in
                    ("dock_mics","dock_speakers"))):return
        self.last=now if sample["dock_mics"]!=1 or sample["dock_speakers"]!=1 else None

    def offline(self,now):
        stamp=self.last
        return stamp is not None and 0<=now-stamp<4

    def start(self,finished):
        from OrbitDesk import docks
        if self.reader is not None or not docks.chosen(web.HOME):return
        self.reader=threading.Thread(target=self._watch,args=(finished,),daemon=True)
        self.reader.start()

    def _watch(self,finished):
        from OrbitDesk import docks
        def already_watching():
            voice=load(station.STATUS)
            return (fresh(voice,time.time(),17) and type(voice.get("state")) is str
                    and voice["state"] in self.WATCHING)
        while not finished.is_set():
            if already_watching():
                self.last=None
                finished.wait(1)
                continue
            try:
                if not docks.configure(web.HOME):return
                with station.meter(None) as readings:
                    check=last=time.monotonic()
                    while not finished.is_set():
                        now=time.monotonic()
                        if now-last>2:break
                        if now>=check:
                            if already_watching() or not docks.same_selection(web.HOME):break
                            check=now+1
                        try:stamp,sample=readings.get(timeout=.2)
                        except queue.Empty:continue
                        if not 0<=time.monotonic()-stamp<1:continue
                        last=stamp
                        self.record(time.time(),sample)
            except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):pass
            if already_watching():self.last=None
            finished.wait(1)


class FaceFeed:
    read_power=True

    def __init__(self,themes=None,check=None):
        self.themes=themes
        self.check=check
        self.pace=WorkFeed()
        self.dock=DockSignal()
        self.legacy=None
        self.last=None
        self.skin=0
        self.build=None
        self.finished=threading.Event()
        self.pause_path=None
        self.voice_until=0.
        self._voice_step=None
        self._sample=(None,False)
        self.command_book=None
        self.command_meta=None
        self.preview_id=self.seen_preview=None
        self.motion_enabled=self.motion_free=False
        self.motion_level=1
        self.motion_marker=None
        self.sent_motion=(False,)
        self.poll_motion=0.

    def __call__(self):
        return self.current()

    def _timing(self,now,state,cmd,voice):
        # Only speed up briefly on a fresh web call transition. A held state,
        # a preview and work events must not keep the faster sampling alive.
        preview=cmd.get("state") in FACES and fresh(cmd,now,6)
        step=None
        if (not preview and voice.get("web") is True and voice.get("state")!="FACE"
                and state in ("thinking","waiting","working") and voice.get("state")!="RELEASING"
                and desired(now,{},voice)==state):
            step=state
        if step!=self._voice_step:
            self._voice_step=step
            self.voice_until=0.
            if step and fresh(voice,now,3):
                self.voice_until=time.monotonic()+(.36 if step=="working" else 1.8)
        self._sample=state,step=="waiting"

    def dial_cancelled(self):
        return (self.finished.is_set() or STOP.exists() or
                (self.pause_path is not None and self.pause_path.exists()))

    def wait_for_port(self,device,deadline):
        """Wait after an RFCOMM dial timed out, before any authentication.

        Only the original target is eligible. Windows may momentarily show a
        free port while still tearing down the upload. Sample twice and allow
        a saved-only device, just as on the first attempt. Never scan.
        """
        from OrbitDesk.band.windows import paired_devices
        if getattr(self,"join",False) is not True:return False
        cancelled=self.dial_cancelled
        free=0
        while not cancelled():
            left=deadline-time.monotonic()
            if left<=0 or self.finished.wait(min(1.2,left)) or cancelled():return False
            if time.monotonic()>=deadline:return False
            try:rows=[r for r in paired_devices() if r.identifier==device.identifier]
            except (OSError,ValueError,BandError):return False
            if len(rows)>1 or (rows and rows[0].address!=device.address):return False
            # A timed-out socket has been closed. In a saved resume an ACL
            # connection can remain while our own service is available.
            resume=getattr(self,"resume",False) is True
            free=0 if rows and rows[0].connected and not resume else free+1
            if free>=2:return not cancelled() and time.monotonic()<deadline
        return False

    def allow_waiting(self):
        # Called on the direct sender thread. Do not advance previews or
        # mutate the reader's work feed from here.
        state,voice_question=self._sample
        if state!="waiting":return False
        if not voice_question:return True
        latest=load(station.STATUS)
        return desired(time.time(),{},latest)=="waiting"

    def current(self):
        work=load(WORK) if WORK.is_file() and web.settings().get("workEvents") is True else None
        cmd,voice=load(FACE),load(station.STATUS)
        # Sample after the reads. The publisher may cross a whole-second
        # boundary while the reader is fetching a newly published signal.
        now=time.time()
        if not active_work(work,now):work=None
        work=self.pace.apply(work,now,time.monotonic())
        dock_lost=self.dock.offline(now)
        state="interrupted" if dock_lost else desired(now,cmd,voice,work)
        if self.check:
            busy=self.themes and (self.themes.upload is not None or self.themes.hold_skin)
            block="voice" if (dock_lost or voice_busy(voice) or call_face(now,voice)=="interrupted") else "theme" if busy or ORDER.is_file() else None
            state=self.check.select(state,cmd,time.monotonic(),block)
        # An ordinary desktop job and a call can use the same face. Send the
        # priority explicitly, including when only the source changes.
        self.motion_free=(state!="interrupted" and not call_face(now,voice) and not voice_busy(voice)
                          and not getattr(self.check,"active",False)
                          and not (fresh(cmd,now,6) and cmd.get("state") in FACES and state!="idle"))
        self._timing(now,state,cmd,voice)
        self.preview_id=cmd.get("cid") if (cmd.get("state")==state and fresh(cmd,now,6)
            and not dock_lost and not call_face(now,voice) and receipts.valid(cmd.get("cid"))) else None
        try:
            root=web.HOME/"faces"
            slot=(root/"selected.txt").read_text("ascii").strip()
            if slot=="firefly-sprout" and self.build in EIGHT_PACK_BUILDS:
                # Preserve a personalised pack with the same ID. Rehash the
                # official former example only when its file changes.
                old=root/"packs"/(slot+facepacks.SUFFIX)
                try:
                    st=old.stat()
                    stamp=(st.st_mtime_ns,st.st_size,st.st_ino)
                    if self.legacy is None or self.legacy[0]!=stamp:
                        self.legacy=stamp,facepacks.Library(root).preference()
                    if self.legacy[1]=="sprout-glow":slot="sprout-glow"
                except (OSError,ValueError):self.legacy=None
            if slot in STOCK:
                if STOCK[slot]<=2 or self.build in EIGHT_PACK_BUILDS:self.skin=STOCK[slot]
            elif self.themes and self.themes.capable:self.skin=None
        except (OSError,ValueError):pass
        return state,self.skin

    def readline(self,size):
        while not STOP.exists() and not self.finished.is_set():
            if self.pause_path is not None and self.pause_path.exists():return b""
            if update_idle.pause("band"):
                self.paused_for_update=True
                return b""
            state,self.skin=self.current()
            if self.command_book is not None and self.build in MOTION_BUILDS and time.monotonic()>=self.poll_motion:
                self.poll_motion=time.monotonic()+.35
                selection=motion_selection(self.motion_marker) if MOTION.is_file() else {}
                self.motion_enabled=selection.get("enabled") is True
                self.motion_level=motion_level(selection)
            enabled=self.build in MOTION_BUILDS and self.motion_enabled
            motion=(enabled,self.motion_level,self.motion_free) if enabled and self.build in SENSITIVITY_BUILDS else (enabled,)
            preview=self.preview_id if self.preview_id!=self.seen_preview else None
            if self.last!=(state,self.skin) or self.sent_motion!=motion or (preview and self.command_book):
                self.last=(state,self.skin)
                self.sent_motion=motion
                if self.command_book is not None:
                    key=self.command_book.receive(state,"preview" if preview else "sync",preview)
                    self.command_meta=(key,*motion) if key else None
                    if preview:self.seen_preview=preview
                doc={"state":state}
                if self.skin is not None:doc["skin"]=self.skin
                return json.dumps(doc).encode("ascii")+b"\n"
            self.finished.wait(receive_interval(self,time.monotonic(),.2))
        return b""


def receipt_version(ack,installed):
    """Only old builds use their wire protocol number as an app version."""
    if ack.get("unknown_build") is True:return None
    reported=ack.get("build",ack.get("v"))
    if type(reported) is not int or reported not in KNOWN_BUILDS:return None
    if installed is not None and installed!=reported:return None
    return reported


def serve(source,proof=None):
    # The lock must protect every file this session may clear. A second
    # profile or a partially redirected test fixture must never clear the
    # controls of a running session that uses another root.
    if any(p.parent!=HOME for p in (LOCK,STOP,FACE,MOTION,WORK,ORDER,CANCEL,STATUS)):
        raise BandError("LOCAL_STORAGE")
    HOME.mkdir(exist_ok=True,parents=True)
    with locks.exclusive(LOCK):
        STOP.unlink(missing_ok=True)
        FACE.unlink(missing_ok=True)
        MOTION.unlink(missing_ok=True)
        WORK.unlink(missing_ok=True)
        ORDER.unlink(missing_ok=True)
        CANCEL.unlink(missing_ok=True)
        previous=load(STATUS)
        if previous.get("state") in ("ACK","LINKED","SENT","RECOVERING"):
            remember_end(dict(previous,end="lost_process"))
        data=dict(state="STARTING",route=None,ack=0,light=None,frames=0)
        tracker=health.Tracker()
        responses=checkfaces.ResponseTimes()
        marker=HOME/"cycle.json"
        marker.unlink(missing_ok=True)
        cycle=checkfaces.Cycle(lambda row:save(marker,row))
        save(STATUS,data)
        installed_build=None
        def emit(event):
            nonlocal proof,installed_build
            tag=event.get("event")
            if (tag=="no_pet" and stream.join and data["route"]=="direct"
                    and event.get("authenticated") is True and event.get("installed") is False
                    and proof is not None):
                absent,proof=proof,None
                try:
                    absent.write(b"N")
                    absent.flush()
                except (OSError,ValueError):pass
            if tag=="requested":
                data.update(state="LINKED")
                if stream.join and type(event.get("installed_version")) is int and event["installed_version"] in KNOWN_BUILDS:
                    installed_build=event["installed_version"]
                    data["version"]=installed_build
                    data["version_at"]=int(time.time())
                # A single byte on the private child pipe, never the shared
                # health file, authorizes this attempt's optional native save.
                if (proof is not None and data["route"]=="direct" and
                        event.get("authenticated") is True and event.get("open_requested") is True):
                    target,proof=proof,None
                    try:
                        target.write(b"Y")
                        target.flush()
                    except (OSError,ValueError):
                        pass  # The caller may already have timed out.
            if tag=="sent":
                stamp=time.monotonic()
                responses.sent(event.get("state"),stamp)
                cycle.sent(event.get("state"),stamp)
                data.update(state="SENT")
            if tag=="power":
                tracker.power(data,event,time.monotonic())
            if tag=="ack":
                ack=event["receipt"]
                if stream.build is None:stream.dock.start(stream.finished)
                data["sense"]=ack.get("sense") if ack.get("build") in MOTION_BUILDS else None
                stream.build=receipt_version(ack,installed_build)
                # The control file links a live receipt to an existing per-band
                # preference. Recreate a missing mapping only after another
                # verified receipt. Never reconstruct an opt-in from sensor data.
                if (data["route"]=="direct" and
                        (stream.motion_marker is None or not MOTION.exists()) and
                        bind_motion(query.get("device_id"),data.get("handoff"),stream.build,data["sense"])):
                    stream.motion_marker=data["handoff"]
                    stream.poll_motion=0.
                if ack.get("gesture")=="shake":data["gesture_seq"]=ack["seq"]
                data['work_changes']=stream.pace.counts
                stamp=time.monotonic()
                responses.note(data,ack,stamp)
                cycle.observe(ack,stamp)
                tracker.note(data,ack,stamp)
                waiting=data.get("observe_only") is True and data.get("state")=="RECOVERING"
                data.update(state="RECOVERING" if waiting else "ACK",ack=data["ack"]+1,frames=ack["frames"],
                    fail=ack["fail"],ok_count=ack["ok"],light=ack["light"],reported_face=ack.get("state"))
                data.update(version_at=int(time.time()),version=stream.build,assets=data["route"]=="direct" and ack.get("assets")==1,
                    active_pack=("custom" if ack.get("skin")==3 else
                                 SLOT_NAMES.get(ack.get("skin"))))
                # A receipt for the custom slot alone says nothing about which
                # of the local packs the watch actually loaded.
                data.pop("custom_sha256",None)
                flow=stream.themes
                if (ack.get("skin")==3 and flow and flow.applied and ack.get("pack")==flow.applied
                        and data.get("sync")=="applied"):
                    data["custom_sha256"]=flow.check
            if tag in ("recovery_wait","recovery_requested"):
                responses.reset()
                data.update(state="RECOVERING")
            if tag=="recovery_requested":
                data.update(reopen_attempts=data.get("reopen_attempts",0)+1)
                tracker.requested(data,time.monotonic())
            if tag=="recovery_failed":data.update(state="ERROR",error="RECOVERY_FAILED")
            if tag=="recovered":data.update(state="ACK",recoveries=data.get("recoveries",0)+1)
            if tag=="returned" and data.get("observe_only") is True and data["state"]=="RECOVERING":
                data.update(state="ACK",returns=data.get("returns",0)+1)
            save(STATUS,data)
        def sync(fields):
            data.update(fields)
            save(STATUS,data)
        stream=FaceFeed(ThemeFlow(sync),cycle)
        try:
            query=json.loads(source.readline(1025).decode("utf8"))
            if type(query) is not dict:raise BandError("INVALID_INPUT")
            if query.get("observe_only",True) is not True:raise BandError("INVALID_INPUT")
            stream.observe_only=query.pop("observe_only",False)
            stream.resume=query.pop("resume",False)
            if type(stream.resume) is not bool or (stream.resume and query.get("join") is not True):
                raise BandError("INVALID_INPUT")
            if "join" in query and (query["join"] is not True or set(query)!={"device_id","auth_key","join"}):
                raise BandError("INVALID_INPUT")
            stream.join=query.pop("join",False)
            data["observe_only"]=stream.observe_only
            if relay is not None and set(query)=={"phone_id"}:
                data["route"]="phone"
                save(STATUS,data)
                options={"observe_only":True} if stream.observe_only else {}
                end=relay.run(query["phone_id"],stream,emit,STOP.exists,**options)
            elif set(query)=={"device_id","auth_key"}:
                data["route"]="direct"
                stream.command_book=receipts.Direct()
                if isinstance(query["device_id"],str) and re.fullmatch("[a-f0-9]{16}",query["device_id"]):
                    data["handoff"]=update_marker(query["device_id"])
                    stream.pause_path=HOME/(data["handoff"][:24]+".pause")
                save(STATUS,data)
                query.update(allow_session="SPP",confirm_model="N66",confirm=PACKAGE)
                end=execute("link",query,stream=stream,emit=emit).get("reason")
            else:raise BandError("INVALID_INPUT")
            # The watcher may resume an approved direct session after update.
            # An explicit stop, hide or exit always wins.
            if (end=="input_closed" and getattr(stream,"paused_for_update",False) and
                    not STOP.exists() and data.get("ack") and data.get("route")=="direct"):
                end=None
            data["end"]=end if end in health.ENDS else None
            if end in ("hidden_again","no_new_frames"):
                data.update(state="ERROR",error="RECOVERY_FAILED")
            elif data["state"]!="ERROR":data.update(state="OFF")
        except Exception as e:
            code=str(e) if isinstance(e,BandError) and re.fullmatch("[A-Z0-9_]{2,48}",str(e)) else "LINK_FAILED"
            if code=="CANCELLED" and stream.dial_cancelled():
                data.update(state="OFF",end="input_closed")
            else:data.update(state="ERROR",error=code,end="error")
        finally:
            stream.finished.set()
            if stream.command_book:stream.command_book.close()
            try:MOTION.unlink(missing_ok=True)
            except OSError:pass
            if stream.dock.reader is not None:stream.dock.reader.join(.6)
            cycle.close()
            data.pop("handoff",None)
            if stream.pause_path is not None:
                try:stream.pause_path.unlink(missing_ok=True)
                except OSError:pass
            remember_end(data)
            save(STATUS,data)


def start(args,*,phone=False,join=False,resume=False):
    if type(resume) is not bool or (resume and (not join or phone)):raise BandError("INVALID_INPUT")
    if type(join) is not bool or (join and phone):raise BandError("INVALID_INPUT")
    if phone and relay is None:raise BandError("UNKNOWN_ACTION")
    if running():raise BandError("BUSY")
    schema={"phone_id","confirmed"} if phone else {"device_id","auth_key","confirmed"}
    if args.get("observe_only",True) is not True:raise BandError("INVALID_INPUT")
    if "observe_only" in args:schema.add("observe_only")
    if set(args)!=schema or args.pop("confirmed") is not True:raise BandError("CANCELLED")
    if phone:
        relay.selected(args["phone_id"])
    elif not re.fullmatch(r"[0-9a-f]{16}",args["device_id"]):
        raise BandError("INVALID_INPUT")
    else:
        from OrbitDesk.band.windows import saved_address
        _,address,_=saved_address(args["device_id"], args["auth_key"])
        if resume:
            if address is None:raise BandError("SAVED_AUTH_UNAVAILABLE")
            args["resume"]=True
        if join:args["join"]=True
    command=[sys.executable]
    if not getattr(sys,"frozen",False):command+=["-B",str(Path(__file__).with_name("worker.py"))]
    child=subprocess.Popen(command+["--link"],stdin=subprocess.PIPE,bufsize=0,
            stdout=subprocess.DEVNULL if phone else subprocess.PIPE,
            stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    verified=threading.Event()
    absent=threading.Event()
    reply_done=threading.Event()
    if not phone:
        def receive():
            try:
                value=child.stdout.read(1)
                if value==b"Y":verified.set()
                elif value==b"N" and join:absent.set()
            except (OSError,ValueError):
                pass
            finally:
                reply_done.set()
                child.stdout.close()
        threading.Thread(target=receive,daemon=True).start()
    try:
        child.stdin.write(json.dumps(args).encode("utf8")+b"\n")
    finally:
        args.clear()
        child.stdin.close()
    until=time.monotonic()+(40 if phone else 100 if join else 15)
    while time.monotonic()<until:
        if phone or verified.is_set():time.sleep(.15)
        else:verified.wait(.15)
        view=info()
        if join and child.poll() is not None:reply_done.wait(.5)
        if join and absent.is_set():
            return dict(authenticated=True,installed=False,installed_version=None)
        if view["running"] and view.get("route")==("phone" if phone else "direct") and view["state"] in ("LINKED","SENT","ACK"):
            if phone:return {"phone_link":True,"link":view}
            if verified.is_set():
                result={"authenticated":True,"installed":True,"link":view}
                if join:result["installed_version"]=view.get("version")
                return result
        if child.poll() is not None:
            if view.get("end")=="input_closed":raise BandError("CANCELLED")
            raise BandError(view.get("error","LINK_FAILED"))
    return {"link":info()}


def stop():
    if running():STOP.touch()
    return {"requested":True}
