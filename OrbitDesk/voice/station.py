"""Local wake and one-shot calling with the bound, isolated Dot window.

No desktop UI automation or text-to-speech fallback. Watch expressions
are produced from the desktop service's local state by OrbitDesk.live.
"""
from contextlib import contextmanager, closing, ExitStack
import json
import os
import queue
import subprocess
import threading
import time

from . import audio as call, locks as local, web
from OrbitDesk import update_idle
from . import TOOLS as HERE, STATE as ROOT


LOCK = ROOT / "station.lock"
OFF = ROOT / "disabled"
HANDOFF = ROOT / "manual"
STATUS = ROOT / "status.json"
END_CALL = ROOT / "end-web-call"
NOW = time.monotonic
CALL_POINTS=("dial","capture","ui","duplex","signal","finish")
WEB_FAILURES=frozenset(("WEB_PAIR","WEB_INPUT","WEB_OUTPUT","WEB_LABELS","WEB_MULTIPLE","WEB_ROUTE",
                       "DIFFERENT_PAGE","NO_DOT_CALL","AMBIGUOUS","IN_USE","HOST_TIMEOUT","STALE","PAGE_CERTIFICATE"))
CALL_RESULTS=WEB_FAILURES|frozenset(("NOT_READY","WEB_NOT_READY","DIAL_REFUSED","NO_CALL","NO_DUPLEX","MEDIA_LOST",
    "ROUTE_CONFLICT","CALL_LIMIT","METER_UNAVAILABLE","OTHER_DEVICE","ENDED","STOPPED","CANCELLED",
    "CLOSED","HOST_TIMEOUT"))


KEY_STATUS=("ARMING","READY","PLAY_ONLY","WAIT_MEDIA","PRESSED","UNAVAILABLE")
KEY_ACTION=("call","face","hangup")


def key_summary(state,action):
    if state in KEY_STATUS and action in KEY_ACTION:
        return {"key_status":state,"key_action":action}
    return {"key_status":"OFF","key_action":"none"}


HANDOFF_RESULTS=frozenset(("IDLE","ZERO","FRESH","DRAIN","BUTTON","TRACK","PLAYBACK","LIMIT","RESET","UI","SIGNAL","RETRY"))


RETURN_STEPS=("header","retire","quiet","media","mic","capture")


def setup_timing(data):
    """Elapsed time from a clean local audio check, never a wall-clock time."""
    if type(data) is dict:
        page,ready=data.get("page"),data.get("ready")
        if type(page) is int and type(ready) is int and 0<=page<=ready<=90000:
            out=dict(page=page,ready=ready)
            total,retries=data.get("total"),data.get("retries")
            if type(total) is int and type(retries) is int and ready<=total<=3600000 and 1<=retries<=999:
                out.update(total=total,retries=retries)
            resume=data.get("resume")
            if type(resume) is int and out.get("total",ready)<=resume<=90000:
                out["resume"]=resume
                dual=data.get("dual")
                if type(dual) is int and resume<=dual<=90000:out["dual"]=dual
                code=data.get("handoff")
                if type(code) is str and code in HANDOFF_RESULTS:out["handoff"]=code
                steps=data.get("steps")
                if type(steps) is dict:
                    clean={k:steps[k] for k in RETURN_STEPS if k in steps}
                    if (clean and all(type(ms) is int and 0<=ms<=resume for ms in clean.values())
                            and list(clean.values())==sorted(clean.values())):out["steps"]=clean
            return out
    return {}


def completed_button_stop(data):
    if (type(data)is not dict or data.get("result")!="STOPPED" or data.get("end_source")!="KEY"
        or "issue" in data or "first_issue" in data
        or not all(type(data.get(k))is int and 0<=data[k]<=960000 for k in CALL_POINTS)):
        return False
    return (data["dial"]<=data["capture"]<=data["duplex"]<=data["signal"]<=data["finish"]
            and data["dial"]<=data["ui"]<=data["finish"])


def call_timing(data):
    """One attempt only. Do not export timestamps, page contents or identifiers."""
    if type(data) is not dict:return {}
    fields={k:data[k] for k in CALL_POINTS if type(data.get(k)) is int and 0<=data[k]<=960000}
    if type(data.get("result")) is str and data["result"] in CALL_RESULTS:fields["result"]=data["result"]
    limit=data.get("limit")
    if fields.get("result")=="CALL_LIMIT" and type(limit) is str and limit in ("NO_REPLY_60","NO_REPLY_180","DURATION_900"):
        fields["limit"]=limit
    reason=data.get("capture_status")
    if fields.get("result")=="NO_CALL" and "capture" not in fields and type(reason) is str and reason in web.CAPTURE_STATES:
        fields["capture_status"]=reason
    if completed_button_stop(data):fields["end_source"]="KEY"
    issue=data.get("issue")
    if fields.get("result")=="ROUTE_CONFLICT" and type(issue) is str and issue in web.ISSUES:
        fields["issue"]=issue
        first=data.get("first_issue")
        if issue=="PORTS_LOST" and "duplex" in fields and first in ("MIC_LOST","SPEAKER_LOST"):
            fields["first_issue"]=first
    return fields


def reconnectable(d):
    """The selected pair must be fully gone and no audio or ownership doubt can remain."""
    # A default still identifying the missing pair is a contradictory report.
    return (web.route_problem(d)=="PORTS_LOST" and not d["dock_roles"]
            and not (d["dock_capture"] or d["dock_render"] or d["dock_audible"]))


def key_test_file():
    return ROOT / "test-media.lock"


LOCAL_CHECK_STATES=frozenset(("LOCAL_KEYWORD","BUTTON_READY","STARTING","CONNECTING_DOT",
    "PAGE_CERTIFICATE","PAGE_NETWORK","HOST_TIMEOUT","NOT_READY","LOGIN_REQUIRED","NOT_BOUND",
    "DIFFERENT_PAGE","NO_DOT_CALL","AMBIGUOUS","WEB_RETRY","RETRY","DOCK_OFFLINE","MIC_BUSY",
    "AUDIO_BUSY","OTHER_INPUT","OTHER_OUTPUT","NO_METER","MIC_ERROR","MIC_TIMEOUT","INPUT_RESUME","ENDED","ROTATE","CHECK_REQUIRED",
    "RECONNECTED","ROUTE_CONFLICT","STALE","CLOSED","NO_CALL","NO_DUPLEX","DIAL_REFUSED","WEB_NOT_READY"))


def key_testing():
    return _locked(key_test_file())


def check_state():
    return "WORD_CHECK" if _locked(ROOT/"test-word.lock") else "KEY_CHECK"


def _locked(path):
    # Existence alone is deliberately meaningless. A crashed UI leaves no lease.
    if not path.exists():return False
    try:
        with local.exclusive(path):return False
    except local.Failure as exc:
        return str(exc)=="BUSY"
    except OSError:
        return False


def running():
    if not LOCK.exists():
        return False
    try:
        with local.exclusive(LOCK):
            return False
    except local.Failure as exc:
        return str(exc) == "BUSY"


def status():
    data = {}
    try:
        data = json.loads(STATUS.read_text("utf-8"))
    except (OSError, ValueError):
        pass
    if type(data) is not dict:data={}
    data.update(running=running(), disabled=OFF.exists())
    if not data["running"]:
        data["state"] = "OFF"
    return data


class ReconnectGate:
    """One request per outage after a proven listening period, never on cold boot."""
    def __init__(self):
        self.since=None
        self.offline=None
        self.last_try=float("-inf")
        self.armed=False
    def check(self,now,state):
        if state in ("LOCAL_KEYWORD","BUTTON_READY"):
            if self.since is None:self.since=now
            self.offline=None
            if now-self.since>=45:self.armed=True
        elif state=="PARTIAL_PORTS":
            self.since=self.offline=None
        elif state in ("DOCK_OFFLINE","MIC_ERROR","MIC_TIMEOUT","MEDIA_LOST"):
            self.since=None
            if state=="DOCK_OFFLINE":
                if self.offline is None:self.offline=now
                if self.armed and now-self.offline>=15:
                    self.armed=False
                    if now-self.last_try>=600:
                        self.last_try=now
                        return True
        elif state not in ("KEYWORD","KEY","TRAY","PANEL","DIALING","SPEAKING","LISTENING",
                "CONNECTING_DOT","ROTATE","MIC_ONLY","ENDED","STOPPED","RELEASING","WAIT_FOR_USER_CALL"):
            self.armed=False
            self.since=self.offline=None
        return False


def reconnect():
    try:
        proc=subprocess.run([str(HERE/"DockReconnect.exe"),"--connect"],stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=call.FLAGS,timeout=31)
    except subprocess.TimeoutExpired:return "TIMEOUT"
    return {0:None,3:"NO_DOCK_PAIR",4:"DOCK_OFFLINE",5:"DEFAULT_CHANGED"}.get(proc.returncode,"DOCK_UNAVAILABLE")


HINTS=("SOUND","SIMILAR","ENDING")


class WakeHint:
    """One current label, written by the decoder thread. No observations survive a lease."""
    def __init__(self):
        self.value=(None,0)

    def activity(self,label):
        if type(label) is not str or label not in HINTS:return
        now=NOW()
        last,until=self.value
        # Ignore the tail of this sound briefly. A new call sign should
        # replace the old result rather than look like a second rejection.
        if label=="SOUND" and last in ("SIMILAR","ENDING") and until-now>1.:return
        self.value=(label,now+1.75)

    def current(self):
        last,until=self.value
        return last if NOW()<until else None


class Report:
    def __init__(self):
        self.last = 0
        self.state = None
        self.hits = self.prepared = self.duplex = self.heard = self.restored = 0
        self.key_hits=self.tray_hits=self.panel_hits=0
        self.panel_only=False
        self.last_trigger=None
        self.key_tone=None
        self.key_event=None
        self.wake_updates=0
        self.inputs=None
        self.web=False
        self.ui_ok=False
        self.last_result=None
        self.attempt={}
        self.started_at=None
        self.face_ended_at=None
        self.changed=False
        self.gate=ReconnectGate()
        self.port_check_at=None
        self.recovery=False
        self.reconnects=0
        self.key_source=None
        self.primed_at=None
        self.last_key=None
        self.hint=self.last_hint=None
        self.setup={}
        self.setup_start=self.setup_page=self.dual_timer=None
        self.releasing_at=self.returning_at=None
        self.handoff=None
        self.return_steps={}
        self.series_start=None
        self.retry_count=self.loaded_retries=0
        self.retry_slow=False
        self.page_delay=15

    def begin_setup(self):
        self.setup={}
        self.setup_start=NOW()
        self.dual_timer=None
        self.setup_page=None
        if not self.retry_count:self.series_start=self.setup_start

    def page_failed(self,fault):
        # Only a passive page load can take this path. Never save or replay a
        # trigger. Identity / sign-in problems retain the normal cooldown.
        self.retry_count=min(999,self.retry_count+1)
        if fault not in ("HOST_TIMEOUT","PAGE_NETWORK"):self.retry_slow=True
        if self.last_result=="ENDED" and self.returning_at is not None:self.handoff="RETRY"
        self.page_delay=15
        if not self.retry_slow:
            steps=(.75,2.5,6,15,30 if fault=="PAGE_NETWORK" else 15)
            self.page_delay=steps[min(len(steps),self.retry_count)-1]
        return self.page_delay

    def page_ready(self):
        self.loaded_retries=self.retry_count
        self.retry_count=0
        self.retry_slow=False
        if self.setup_start is not None:
            self.setup_page=round((NOW()-self.setup_start)*1000)

    def trigger(self,source):
        if source=="KEYWORD":self.hits+=1
        elif source=="TRAY":self.tray_hits+=1
        elif source=="PANEL":self.panel_hits+=1
        elif source=="KEY":self.key_hits+=1
        else:raise ValueError("INVALID_TRIGGER")
        self.return_steps.clear()
        self.last_trigger=source
        self.dual_timer=None
        self.port_check_at=None
        self.releasing_at=self.returning_at=None
        self.handoff=None
        self.last_result=None
        self.attempt={}
        self.started_at=NOW()
        self.face_ended_at=None
        self.ui_ok=False
        self.mark(source,True)

    def observe(self,point):
        if self.started_at is None or point not in CALL_POINTS or point in self.attempt:return
        self.attempt[point]=round((NOW()-self.started_at)*1000)
        self.changed=True

    def return_mark(self,stage):
        # Durations from loss of call capture. No speech, URL or process data.
        start=self.releasing_at if self.releasing_at is not None else self.returning_at
        if stage in RETURN_STEPS and start is not None and stage not in self.return_steps:
            self.return_steps[stage]=round((NOW()-start)*1000)

    def interrupted(self,issue):
        if self.started_at is not None and issue in web.ISSUES:
            self.attempt["issue"]=issue
            if issue in ("MIC_LOST","SPEAKER_LOST") and "duplex" in self.attempt:
                self.port_check_at=NOW()
        return "ROUTE_CONFLICT"

    def finish(self,result):
        if self.started_at is None:return
        self.observe("finish")
        self.face_ended_at=time.time()
        self.returning_at=self.releasing_at if result=="ENDED" else None
        self.releasing_at=None
        self.attempt["result"]=result if result in CALL_RESULTS else "NOT_READY"
        self.started_at=None

    def offline(self,reading):
        """Count only verified periods of total loss, never a partly returned port."""
        if reconnectable(reading):guard="DOCK_OFFLINE"
        elif (web.route_problem(reading) in ("SPEAKER_LOST","MIC_LOST")
              and not any(reading[k] for k in ("dock_capture","dock_render","dock_audible"))):
            guard="PARTIAL_PORTS"
        else:guard="CANCEL"
        self.mark("DOCK_OFFLINE",port_guard=guard)

    def media_receipt(self):
        event=getattr(self.key_source,"media",None)
        if (isinstance(event,tuple) and len(event)==2 and event[0] in ("PLAY_ONLY","PLAY","PAUSE_SEEN","PAUSE")
                and type(event[1]) is int and event!=self.key_event):
            self.key_event=event
            self.key_tone=None
            self.changed=True

    def mark(self, state, force=False, *,port_guard=None):
        # Only a previously established call with both ports lost can
        # preserve an opt-in recovery opportunity. A conflict, lock, stale
        # request or failed preflight cancels it.
        dropped=(state=="ROUTE_CONFLICT" and self.attempt.get("issue")=="PORTS_LOST"
                 and "duplex" in self.attempt and self.attempt.get("result")==state)
        guard="DOCK_OFFLINE" if dropped else (port_guard or state)
        if guard!="DOCK_OFFLINE":self.recovery=False
        if self.gate.check(NOW(),guard):self.recovery=True
        self.media_receipt()
        key=key_summary(getattr(self.key_source,"state",None),getattr(self.key_source,"action",None))
        # DockKeys rejects Play during its initial 800 ms. The local keyword
        # detector is independent and may already be ready. Advertise both
        # only after the helper has actually paused this exact player.
        if (state=="LOCAL_KEYWORD" and key["key_status"]=="READY" and isinstance(self.key_source,web.KeyLease)
                and self.primed_at is not None and self.primed_at==self.key_source.ready_at
                and (NOW()-self.primed_at<.81 or self.key_source.idle_at!=self.primed_at)):
            key["key_status"]="ARMING"
        hint=self.hint.current() if self.hint and self.web and state=="LOCAL_KEYWORD" else None
        if (not force and key==self.last_key and hint==self.last_hint and not self.changed
                and self.state==state and NOW()-self.last<12):
            return
        self.state = state
        self.last = NOW()
        if self.started_at is not None:
            if state=="RELEASING":
                if self.releasing_at is None:self.releasing_at=self.last
            else:
                self.releasing_at=None
                self.return_steps.clear()
        if (state in ("LOCAL_KEYWORD","BUTTON_READY") and self.web and not self.panel_only
                and self.setup_start is not None):
            since=self.returning_at
            resume=round((self.last-since)*1000) if since is not None and self.last_result=="ENDED" else None
            total=round((self.last-self.series_start)*1000) if self.series_start is not None else None
            self.setup=setup_timing(dict(page=self.setup_page,ready=round((self.last-self.setup_start)*1000),
                                         resume=resume,handoff=self.handoff,total=total,retries=self.loaded_retries,steps=self.return_steps))
            if ("resume" in self.setup and state=="LOCAL_KEYWORD" and
                    self.primed_at is not None and key["key_status"] in ("ARMING","READY")):
                self.dual_timer=(since,self.primed_at)
            self.handoff=None
            self.setup_start=self.returning_at=None
        data = dict(state=state, at=int(time.time()), hits=self.hits, prepared=self.prepared,
                    key_hits=self.key_hits,tray_hits=self.tray_hits,last_trigger=self.last_trigger,key_test_supported=True,local_checks=True,
                    panel_hits=self.panel_hits,panel_only=self.panel_only,
                    duplex=self.duplex, output_signal=self.heard, restored=self.restored,
                    native_autodial=False, web=self.web, call_ui_and_audio=self.ui_ok,
                    last_result=self.last_result,reconnects=self.reconnects,attempt=call_timing(self.attempt),
                    setup=self.setup if state in ("LOCAL_KEYWORD","BUTTON_READY") else {})
        if self.face_ended_at is not None:data["face_ended_at"]=self.face_ended_at
        if self.wake_updates:data["wake_updates"]=self.wake_updates
        if self.key_event is not None:
            data["key_event"],data["key_event_at"]=self.key_event
            if self.key_tone in ("sent","unavailable") and self.key_event[0] in ("PAUSE","PLAY"):
                data["key_tone"]=self.key_tone
        data.update(key)
        if (state=="LOCAL_KEYWORD" and self.primed_at is not None and key["key_status"]=="READY"
                and self.primed_at==getattr(self.key_source,"ready_at",None)):
            data["dual_ready"]=True
            if getattr(self.key_source,"idle_at",None)==self.primed_at:
                data["idle_media"]=True
                if self.dual_timer is not None:
                    start,stamp=self.dual_timer
                    self.dual_timer=None
                    dual=round((self.last-start)*1000)
                    if stamp==self.primed_at and self.setup.get("resume",90001)<=dual<=90000:
                        self.setup["dual"]=dual
        if hint in HINTS:data["hint"]=hint
        tmp = STATUS.with_suffix(".tmp")
        try:
            if tmp.is_symlink():
                raise RuntimeError("STATUS_PATH")
            tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
            try:
                os.replace(tmp, STATUS)
            except PermissionError:
                # One very short retry covers a Windows reader crossing a final
                # report. Do not delay a call on longer contention.
                time.sleep(.01)
                os.replace(tmp, STATUS)
            self.last_key=key
            self.last_hint=hint
            self.changed=False
        except PermissionError:
            # Allow the next tick to publish even if the state is unchanged.
            self.changed=True


def reason(d):
    if call.ports_only(d):
        if not d["unlocked"]:return "LOCKED"
        if d["dock_mics"]!=1 or d["dock_speakers"]!=1:return "DOCK_OFFLINE"
        return "NO_METER"
    if not isinstance(d,dict) or d.get("ok") is not True:return "NO_METER"
    if d.get("unlocked") is not True:return "LOCKED"
    if d.get("dock_mics")!=1 or d.get("dock_speakers")!=1:return "DOCK_OFFLINE"
    if not call.valid(d):return "NO_METER"
    if not call.valid_roles(d):return "NO_METER"
    if type(d.get("foreign_capture")) is not bool or type(d.get("foreign_render")) is not bool:
        return "NO_METER"
    if d["other_capture"]:return "OTHER_INPUT"
    if d["other_render"]:return "OTHER_OUTPUT"
    if d["foreign_capture"] or d["dock_capture"]:return "MIC_BUSY"
    if d["foreign_render"] or d["dock_render"]:return "AUDIO_BUSY"
    return None


def paused():
    return OFF.exists() or HANDOFF.exists() or call.STOP.exists()


def delay(seconds):
    deadline=NOW()+seconds
    while not OFF.exists() and NOW()<deadline and not update_idle.pause("voice"):
        time.sleep(max(.001,min(.2,deadline-NOW())))


def terminate_helper(proc):
    if proc.stdin:
        try:proc.stdin.close()
        except OSError:pass
    try:proc.wait(timeout=.8)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=3)
    for stream in (proc.stdout,proc.stderr):
        if stream:
            try:stream.close()
            except OSError:pass


def wait_dock(report,choice):
    """A matching pair can interrupt the offline delay, never authorize a call.

    The helper only subscribes to device changes. Each exit goes back through
    the same full snapshot, user/election checks and normal web setup.
    """
    start=NOW()
    next_check=start+2
    try:
        proc=subprocess.Popen([str(HERE/"DotCallActivity.exe"),"--await-dock"],
            stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
            creationflags=call.FLAGS)
        try:
            while not OFF.exists() and not HANDOFF.exists() and not update_idle.pause("voice"):
                try:
                    status=proc.wait(timeout=.2)
                except subprocess.TimeoutExpired:
                    now=NOW()
                    if now-start>=50:return
                    if now>=next_check:
                        if not web.BIND.is_file() or web.settings()!=choice or local.native_busy():return
                        if choice.get("reconnect") is True and report.gate.armed:
                            try:d=call.snapshot()
                            except (OSError,ValueError,subprocess.SubprocessError):
                                report.mark("NO_METER")
                                return
                            failure=reason(d)
                            if failure!="DOCK_OFFLINE":
                                if failure:report.mark(failure)
                                return
                            report.offline(d)
                        else:report.mark("DOCK_OFFLINE")
                        if report.recovery:return
                        next_check=now+2
                    continue
                if status in (0,4,6):return  # Both present, timeout or lock. Recheck everything.
                break
            else:return
        finally:
            terminate_helper(proc)
    except (OSError,subprocess.SubprocessError):
        pass
    # Missing or older helpers and failed subscriptions keep the original cadence.
    delay(max(0,start+5-NOW()))


@contextmanager
def meter(pid):
    args=[str(HERE/"DotCallActivity.exe"),"--watch"]
    if pid is not None:args+=["--wake-pid",str(pid)]
    proc=subprocess.Popen(args,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        creationflags=call.FLAGS)
    samples=queue.Queue(8)
    def collect():
        try:
            for line in proc.stdout:
                samples.put_nowait((NOW(),json.loads(line)))
        except (OSError,ValueError,queue.Full):
            pass
    t=threading.Thread(target=collect,daemon=True)
    t.start()
    try:yield samples
    finally:
        if proc.poll() is None:proc.terminate()
        terminate_helper(proc)
        t.join(.5)


def quiet_wait(report,cancel,panel=False):
    """Observe endpoint ownership without opening an audio stream or a detector."""
    if cancel():return "PAUSED"
    last=NOW()
    deadline=last+(120 if panel else 1800)
    with meter(None) as readings:
        while not cancel():
            if NOW()>=deadline:return "PANEL_TIMEOUT" if panel else "ROTATE"
            if NOW()-last>1.6:return "NO_METER"
            try:at,d=readings.get(timeout=.10)
            except queue.Empty:continue
            if NOW()-at>1:return "NO_METER"
            last=at
            conflict=reason(d)
            if conflict:return conflict
            report.mark("PANEL_READY" if panel else "BUTTON_READY")
    return "PAUSED"


class WakeSlot:
    """Replace only the recognizer. A microphone read belongs to one generation."""
    def __init__(self,options):
        self._current=None
        self._spec=None
        self.update(options)

    def generation(self):
        return self._current

    def update(self,options):
        from .kws import Detector,detector_args
        spec=options["keyword"],detector_args(options)
        if self._spec==spec:return False
        # Construct off the audio thread. Never reuse a decoder or transfer
        # frames, partial tokens, energy history or a pending trigger to it.
        fresh=Detector(spec[0],**spec[1])
        prior=self._current
        if prior is not None:
            fresh.on_activity=prior.on_activity
            prior.on_activity=None
        self._current=fresh
        self._spec=spec
        return True

    @property
    def on_activity(self):return self._current.on_activity

    @on_activity.setter
    def on_activity(self,cb):self._current.on_activity=cb

    def reset(self):self._current.reset()

    def accept(self,block,source):
        return source is self._current and source.feed(block) and source is self._current


def refresh_wake(slot,current,selected,report=None):
    if selected==current:return True
    if (not isinstance(slot,WakeSlot) or not isinstance(selected,dict) or selected.get("_invalid")
            or selected.get("quietStandby") or current.get("quietStandby")):return False
    local_fields={"keyword","strictWake","sensitiveWake","nearWord","muteKeyTone","longReplyWait","workEvents","autostart","reconnect"}
    if any(current.get(name)!=selected.get(name) for name in (current.keys()|selected.keys())-local_fields):
        return False
    word=selected.get("keyword")
    if not web.supported_word(word) or ("nearWord" in selected and not web.supported_near(word,selected["nearWord"])):
        return False
    try:changed=slot.update(selected)
    except (OSError,ValueError,RuntimeError):return False
    current.clear()
    current.update(selected)
    if changed and report is not None:
        report.wake_updates+=1
        report.changed=True
        if report.hint is not None:
            report.hint=WakeHint()
            slot.on_activity=report.hint.activity
    return True


def listen(detector,report,cancel=paused):
    """A single 30-minute maximum lease, revoked on any conflicting session."""
    detector.reset()
    if cancel():return "PAUSED"
    initial=reason(call.snapshot())
    if initial:return initial
    if isinstance(report,Report):report.return_mark("mic")
    proc=call.child("DockWakeInput.exe","--wake-frames")
    hit=threading.Event()
    ended=threading.Event()
    ready=threading.Event()
    listening=threading.Event()
    done=threading.Event()
    last_frame=started=NOW()
    swappable=isinstance(detector,WakeSlot)
    recognized=None
    def process():
        nonlocal last_frame,recognized
        try:
            if proc.stderr.readline(16).strip()!=b"READY":return
            ready.set()
            while not done.is_set():
                # Drain while the local meter verifies exclusive ownership.
                # A read that straddles the ready marker must also be discarded.
                eligible=listening.is_set()
                source=detector.generation() if swappable else detector
                buf=proc.stdout.read(3200)
                if not buf:return
                last_frame=NOW()
                if eligible and not done.is_set() and not hit.is_set():
                    if detector.accept(buf,source) if swappable else detector.feed(buf):
                        recognized=source
                        hit.set()
                del source
                del buf
        except (OSError,ValueError):pass
        finally:ended.set()
    feedback=(isinstance(report,Report) and report.web and not report.panel_only
              and getattr(detector,"on_activity",False) is None)
    if feedback:
        report.hint=WakeHint()
        detector.on_activity=report.hint.activity
    reader=threading.Thread(target=process,daemon=True)
    reader.start()
    try:
        with meter(proc.pid) as readings:
            good=0
            last_meter=started
            while not cancel():
                if ended.is_set() or proc.poll() is not None:
                    try:rc=proc.wait(timeout=.3)
                    except subprocess.TimeoutExpired:return "MIC_ERROR"
                    return {4:"LOCKED",6:"ROTATE",3:"DOCK_OFFLINE"}.get(rc,"MIC_ERROR")
                if NOW()-last_meter>1.6:return "NO_METER"
                if NOW()-last_frame>(2.5 if ready.is_set() else 7):return "MIC_TIMEOUT"
                try:at,d=readings.get(timeout=.10)
                except queue.Empty:continue
                if NOW()-at>1.0:return "NO_METER"
                last_meter=at
                fail=reason(d)
                if fail:return fail
                if not ready.is_set():continue
                good+=1
                if good==1 and isinstance(report,Report):report.return_mark("capture")
                if good==1 and isinstance(report,Report) and isinstance(report.key_source,web.KeyLease):
                    # A key-only test or quiet standby uses the regular Pause path.
                    # Only a validated local voice capture can hand off to idle.
                    if not cancel():report.key_source.idle_player(report.primed_at)
                if good<2:continue
                report.mark("LOCAL_KEYWORD")
                if not listening.is_set():
                    if getattr(report,"changed",False) is True:
                        # The first ready marker could not be published.
                        # Retry on the next meter tick, never start in the dark.
                        if NOW()-started>=7:return "RETRY"
                        continue
                    if cancel():return "PAUSED"
                    listening.set()
                if hit.is_set():
                    if not swappable or recognized is detector.generation():return "KEYWORD"
                    hit.clear()
            return "PAUSED"
    finally:
        done.set()
        if feedback:
            detector.on_activity=None
            report.hint=None
        terminate_helper(proc)
        reader.join(1)
        if reader.is_alive():raise RuntimeError("DETECTOR_STALLED")
        detector.reset()


def dual_wait(detector,report,key,cancel):
    """Start the dock's media player in stereo before the mic requests hands-free.

    The BT controller may ignore media keys if playback starts during SCO.
    Preserve voice even when no key is assigned or another player owns it.
    A new media lease after focus returns gets a fresh input, never a replay.
    """
    def generation():
        at=getattr(key,"ready_at",None)
        return at if type(at) in (float,int) and key.state in ("READY","PLAY_ONLY") else None

    while True:
        report.primed_at=None
        end=NOW()+2.5
        while True:
            if cancel():return "PAUSED"
            stamp=generation()
            now=NOW()
            if stamp is not None and 0<=now-stamp:
                if isinstance(report,Report):report.return_mark("media")
                # After a clean same-document handoff the same radio is
                # already up. Keep the startup echo window and cold-start
                # margin for late focus changes, reloads and stale returns.
                since=getattr(report,"returning_at",None)
                warm=(type(since) in (float,int) and 0<=now-since<8
                      and getattr(report,"last_result",None)=="ENDED"
                      and getattr(report,"handoff",None) in ("IDLE","ZERO","FRESH"))
                # Kick off local input while native Play protection is still
                # running. The protected player already has output + focus.
                # Generic/old listeners without an idle acknowledgement still
                # need the full guard, as do cold and late radio acquisitions.
                # Draining an old zero-valued renderer can consume most
                # of this budget. Measure focus acquisition from the actual
                # confirmed handback, not from the last call sample.
                quiet=getattr(report,"return_steps",{}).get("quiet")
                origin=since
                if warm and type(quiet) is int and 0<=quiet<=8000:
                    origin=since+quiet/1000
                quick=(warm and isinstance(key,web.KeyLease) and 0<=stamp-origin<3
                       and key.action in ("call","face"))
                if (.06 if quick else .84 if warm else 1.5)<=now-stamp:
                    report.primed_at=stamp
                    break
                # Opening a cold Windows player can take > 1 s. Its setup
                # budget is separate from the actual radio settling time.
                time.sleep(.04)
                continue
            if getattr(key,"state",None)!="ARMING" or now>=end:break
            time.sleep(min(.04,end-now))
        # The first microphone lease may have started while media was busy.
        # Only a later READY can justify reacquiring it. Never spin on a slow
        # or permanently unavailable player.
        current=report.primed_at
        renewed=False
        def end_microphone():
            nonlocal renewed
            if cancel():return True
            later=generation()
            if later is not None and later!=current:renewed=True
            return renewed
        result=listen(detector,report,end_microphone)
        if result!="PAUSED" or not renewed or cancel():return result


def web_round(detector,report,options):
    session=web.Session()
    while True:
        with closing(session):
            result=_one_round(detector,report,options,session)
            if result=="KEYWORD" and type(getattr(session,"key_stop_at",None)) in (float,int):
                # Close the spent page and its input lease before inspecting idle audio.
                break
            rotating=result=="ROTATE"
            if rotating:
                if session.due_idle() is not True:return result
                report.mark("ROTATE")
            elif result!="KEYWORD" or session.released is not True:return result
            # Keep the lock throughout. No lease, microphone or hotkey is
            # reused. If the user stopped, switched devices, or a different
            # application is capturing, fall back to the outer safety checks.
            if (paused() or END_CALL.exists() or not web.BIND.is_file()
                    or not refresh_wake(detector,options,web.settings(),report)):
                return "PAUSED"
            conflict=reason(call.snapshot())
            if conflict:return conflict
            if paused() or update_idle.pause("voice") or options!=web.settings():return "PAUSED"
            report.begin_setup()
            if rotating and not session.renew_idle():return "ROTATE"
            following=session.take_next()
            if following is None:return result
        session=following
    return "KEY_REARM" if confirm_key_return(session,report,options) else result


def confirm_key_return(session,report,options):
    """Only shorten a quiet button-to-button cycle. Never share a page or a press."""
    at=session.key_stop_at
    if (options.get("key")!="toggle" or options.get("quietStandby") is not True or options.get("_invalid")
            or type(at) not in (int,float) or report.last_trigger!="KEY" or report.last_result!="STOPPED"
            or report.panel_only or not report.web or report.started_at is not None or not report.ui_ok
            or not completed_button_stop(report.attempt) or session.panel or session.released
            or not session.used or not session.verified or not session.revision
            or getattr(session.pipe,"clean_exit",False) is not True):
        return False
    from OrbitDesk import docks
    def current():
        return (0<=NOW()-at<=3 and not paused() and not END_CALL.exists()
                and web.BIND.is_file() and session.unchanged() and web.settings()==options
                and docks.same_selection(web.HOME) and not local.native_busy())
    try:
        if not current() or web.route_problem(call.snapshot(timeout=.75),idle=True) is not None:return False
        first=NOW()
        if not current():return False
        time.sleep(.22)
        if not current() or not .2<=NOW()-first<=1:return False
        if web.route_problem(call.snapshot(timeout=.75),idle=True) is not None:return False
        return current() and .2<=NOW()-first<=1
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):
        return False


def confirm_port_loss(report,session,options):
    """Fold staggered endpoint removals into one outage only after release.

    Never keep a failed call open for this check. Use the original time for
    expiry, but count the reconnect grace only from verified loss of both.
    """
    start=report.port_check_at
    report.port_check_at=None
    first=report.attempt.get("issue")
    if (start is None or report.panel_only or not report.web or report.started_at is not None
            or report.attempt.get("result")!="ROUTE_CONFLICT" or "duplex" not in report.attempt
            or first not in ("MIC_LOST","SPEAKER_LOST") or not session.revision):
        return
    def valid():
        return (0<=NOW()-start<=3 and not paused() and not END_CALL.exists()
                and web.BIND.is_file() and session.unchanged() and web.settings()==options
                and not local.native_busy())
    try:
        if not valid():return
        wait=.40-(NOW()-start)
        if wait>0:time.sleep(min(wait,.40))
        if not valid():return
        d=call.snapshot()
        if valid() and reconnectable(d):
            report.attempt.update(first_issue=first,issue="PORTS_LOST")
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):
        # Preserve the first observation on any inconclusive result.
        return


def returning_document(session):
    count=getattr(session,"repeats",0)
    return (getattr(session,"refreshing",False) is True or
            (type(count) is int and count>0 and getattr(session,"pipe",None) is not None))


def warm_controls(session,action,scope):
    """Overlap a verified return's passive header check with radio startup only.

    No mic, media grant or call while loading. Discard an early key even if
    the new document passes both identity checks a millisecond later.
    """
    key=None
    if action!="none" and returning_document(session):
        key=scope.enter_context(web.key_listener(action))
    ready=session.open()
    if ready!="READY":return ready,None
    if key is not None and getattr(key,"state",None)=="OFF":return ready,None
    if key is not None and key.is_set():
        scope.close()
        key=scope.enter_context(web.key_listener(action))
    return ready,key


class StandbyInputs:
    """The page has its own lifetime. Only the audio owner may arm controls."""
    def __init__(self):
        self._lease=None

    def acquire(self):
        if self._lease is None:
            lease=ExitStack()
            lease.enter_context(local.exclusive(call.LOCK))
            self._lease=lease

    def release(self):
        if self._lease is not None:
            self._lease.close()
            self._lease=None


@contextmanager
def standby_inputs(report):
    owner=StandbyInputs()
    owner.acquire()
    report.inputs=owner
    try:yield
    finally:
        report.inputs=None
        owner.release()


def _rearm_choice(detector,options,selected,report):
    if selected==options:return True
    if not isinstance(selected,dict) or selected.get("_invalid"):return False
    if bool(selected.get("quietStandby"))!=bool(options.get("quietStandby")):return False
    if selected.get("key") not in web.KEYS:return False
    if options.get("quietStandby"):
        options.clear()
        options.update(selected)
        return True
    replacement=dict(options,key=selected["key"])
    if not refresh_wake(detector,replacement,selected,report):return False
    options.clear()
    options.update(replacement)
    return True


def _local_wait(session,report):
    """Revoke every input before yielding the audio lock. Never queue a trigger."""
    owner=getattr(report,"inputs",None)
    if not isinstance(owner,StandbyInputs):return False
    owner.release()
    report.key_source=report.primed_at=None
    report.mark(check_state(),True)
    try:
        if session.pipe.command("LOCAL_HOLD",timeout=1.5)!="HELD":return False
        while key_testing():
            if (paused() or session.pipe.proc.poll() is not None or not web.BIND.is_file() or
                    not session.unchanged()):return False
            report.mark(check_state())
            time.sleep(.08)
        if paused() or not session.unchanged() or not web.BIND.is_file():return False
        owner.acquire()
        # HOLD was acknowledged after any overlapping tray event on this pipe.
        session.pipe.control_source=None
        session.pipe.tray_at=None
        session.pipe.tray.clear()
        if session.pipe.command("LOCAL_RESUME",timeout=1.5)!="RESUMED":return False
    except (OSError,RuntimeError,local.Failure):return False
    report.mark("INPUT_RESUME")
    return True


def _one_round(detector,report,options,session):
    if key_testing():return check_state()
    report.web=True
    passive=returning_document(session) and not getattr(session,"refreshing",False)
    preparing="INPUT_RESUME" if passive else "CONNECTING_DOT"
    report.mark(preparing)
    owner=getattr(report,"inputs",None)
    opening=True
    def still_waiting():
        if paused() or not web.BIND.is_file() or not session.unchanged():return False
        if key_testing():
            # If a warm media helper was started, retire it too. Navigation
            # remains free to complete or fail independently of this test.
            leases.close()
            if isinstance(owner,StandbyInputs):owner.release()
            report.mark(check_state())
        else:report.mark(preparing)
        return True
    session.waiting=still_waiting
    while True:
        listen_action={"call":"call","toggle":"call","face":"face"}.get(options["key"],"none")
        with ExitStack() as leases:
            key=None
            if opening:
                if isinstance(owner,StandbyInputs) and not returning_document(session):
                    # A cold WebView can take seconds to produce even its first
                    # event. Navigation itself needs neither input nor speaker.
                    owner.release()
                ready,key=warm_controls(session,listen_action,leases)
                if key is not None and getattr(key,"state",None)=="OFF":key=None
                if ready=="PAUSED":return "PAUSED"
                if ready!="READY":
                    report.page_failed(ready)
                    report.mark(ready)
                    return "WEB_RETRY"
                if getattr(report,"handoff",None) in ("IDLE","ZERO","FRESH") and not getattr(session,"repeats",0):
                    report.handoff="RESET"
                report.page_ready()
                opening=False
            if key_testing():
                leases.close()
                if not _local_wait(session,report):return "PAUSED"
                continue
            if isinstance(owner,StandbyInputs):
                try:owner.acquire()
                except local.Failure as exc:
                    if str(exc)=="BUSY" and key_testing():continue
                    raise
            if paused() or session.pipe.proc.poll() is not None:return "PAUSED"
            selected=web.settings()
            if options.get("key")!=selected.get("key"):
                if not _rearm_choice(detector,options,selected,report):return "PAUSED"
                continue
            if not _rearm_choice(detector,options,selected,report):return "PAUSED"
            last_check=NOW()
            changed=checking=False
            def interrupted():
                nonlocal last_check,changed,checking
                if paused() or update_idle.pause("voice") or session.pipe.proc.poll() is not None:return True
                if key_testing():checking=True
                if NOW()-last_check>.4:
                    last_check=NOW()
                    changed=not refresh_wake(detector,options,web.settings(),report)
                return checking or changed
            if key is None:key=leases.enter_context(web.key_listener(listen_action))
            report.key_source=key
            def triggered():return interrupted() or key.is_set() or session.pipe.tray.is_set()
            if options.get("quietStandby") is True:
                signal=quiet_wait(report,triggered)
            else:
                signal=dual_wait(detector,report,key,triggered)
        if signal not in ("PAUSED","KEYWORD"):return signal
        if interrupted() or options!=web.settings():
            if paused() or update_idle.pause("voice") or session.pipe.proc.poll() is not None:return "PAUSED"
            if checking or key_testing():
                if not _local_wait(session,report):return "PAUSED"
                continue
            if (not changed or not isinstance(owner,StandbyInputs) or
                    not _rearm_choice(detector,options,web.settings(),report)):return "PAUSED"
            report.key_source=report.primed_at=None
            report.mark("INPUT_RESUME")
            continue
        if session.pipe.tray.is_set():
            signal=session.pipe.control_source
        elif key.is_set():
            if not web.fresh_key(key):return "PAUSED"
            if isinstance(key,web.KeyLease):
                report.media_receipt()
                report.key_tone=key.confirm_tone(options.get("muteKeyTone",False))
                if not web.fresh_key(key) or interrupted() or options!=web.settings():return "PAUSED"
            if options["key"]=="face":
                from OrbitDesk import live
                if live.running():live.preview("done")
                if not isinstance(owner,StandbyInputs):return "FACE"
                report.key_source=report.primed_at=None
                report.mark("INPUT_RESUME")
                continue
            signal="KEY"
        break
    if signal not in ("KEYWORD","KEY","TRAY","PANEL") or update_idle.pause("voice"):return "PAUSED"
    END_CALL.unlink(missing_ok=True)
    report.ui_ok=False
    by_key=False
    with web.key_listener("hangup" if options["key"] in ("hangup","toggle") else "none") as hangup:
        report.key_source=hangup
        def stopped():
            nonlocal by_key
            if paused() or END_CALL.exists():
                by_key=False
                return True
            if not hangup.is_set():return False
            by_key=(getattr(hangup,"action",None)=="hangup" and getattr(hangup,"state",None)=="PRESSED"
                    and web.fresh_key(hangup))
            return True
        result=web.dial(session,report,stopped,signal)
    report.last_result=result
    if result=="ENDED":report.handoff=getattr(session,"handoff",None)
    if (result=="STOPPED" and by_key and report.ui_ok and hangup.retired_press()
            and web.fresh_key(hangup) and not paused() and not END_CALL.exists()
            and completed_button_stop(dict(report.attempt,end_source="KEY"))):
        report.attempt["end_source"]="KEY"
        if isinstance(hangup,web.KeyLease):
            report.media_receipt()
            report.key_tone=hangup.confirm_tone(options.get("muteKeyTone",False))
        if signal=="KEY" and options["key"]=="toggle" and options.get("quietStandby") is True:
            session.key_stop_at=hangup.at
    if result=="ROUTE_CONFLICT":confirm_port_loss(report,session,options)
    report.mark(result,True)
    return "KEYWORD"


def panel():
    """One optional, visible local call control. Opening it never dials or enables standby."""
    if ROOT.is_symlink():return
    ROOT.mkdir(exist_ok=True,parents=True)
    try:
        with local.exclusive(LOCK),local.exclusive(call.LOCK):
            report=Report()
            report.panel_only=True
            report.web=True
            result="NOT_READY"
            END_CALL.unlink(missing_ok=True)
            def stopped():
                return END_CALL.exists() or HANDOFF.exists()
            try:
                if not web.BIND.is_file():result="NOT_BOUND";return
                reason_now=reason(call.snapshot())
                if reason_now or stopped():result=reason_now or "CANCELLED";return
                report.mark("CONNECTING_DOT",True)
                with closing(web.Session(panel=True)) as session:
                    ready=session.open()
                    if ready!="READY":result=ready;return
                    def closed():return stopped() or session.pipe.proc.poll() is not None
                    signal=quiet_wait(report,lambda:closed() or session.pipe.tray.is_set(),panel=True)
                    if signal!="PAUSED":result=signal;return
                    if closed() or not session.pipe.tray.is_set() or session.pipe.control_source!="PANEL":
                        result="CANCELLED";return
                    result=web.dial(session,report,stopped,"PANEL")
            except (OSError,RuntimeError,ValueError,subprocess.SubprocessError):
                result="NOT_READY"
            finally:
                report.last_result=result
                report.mark("OFF",True)
    except local.Failure:return


def retry_delay(why,result):
    # A complete end already required release. Preserve cooldown on faults.
    if why=="KEY_REARM":return .6 if result=="STOPPED" else 4
    if why=="ROTATE" or (why=="KEYWORD" and result=="ENDED"):return .35
    return 4 if why=="KEYWORD" else 1


def standby(report):
    report.mark("STARTING")
    detector=None
    tries=0
    elected=False
    quiet_mode=None
    while not OFF.exists() and not update_idle.pause("voice"):
        try:
            if not web.BIND.is_file():
                report.mark("NOT_BOUND")
                return
            # A changed microphone mode requires a stop and a new user start.
            # In particular, losing a file must not turn quiet standby into KWS.
            choice=web.settings()
            quiet=choice.get("quietStandby") is True
            if choice.get("_invalid") or (quiet_mode is not None and quiet!=quiet_mode):
                report.last_result="SETTINGS_UNAVAILABLE"
                report.mark(report.last_result)
                delay(5)
                continue
            quiet_mode=quiet
            if not elected:
                from OrbitDesk import docks
                elected=bool(docks.configure(web.HOME,strict=True))
                if not elected:
                    report.mark("DOCK_CHANGED")
                    delay(10)
                    continue
            if key_testing():
                report.mark(check_state())
                delay(.25)
                continue
            if HANDOFF.exists() or local.native_busy():
                report.mark("MANUAL")
                delay(1)
                continue
            reading=call.snapshot()
            why=reason(reading)
            if why:
                if why=="DOCK_OFFLINE":report.offline(reading)
                else:report.mark(why)
                if report.recovery:
                    report.recovery=False
                    if (why=="DOCK_OFFLINE" and choice.get("reconnect") is True and not paused()
                            and web.BIND.is_file() and docks.same_target(web.HOME)
                            and reconnectable(call.snapshot()) and not local.native_busy()
                            and not paused() and web.settings()==choice and web.BIND.is_file()):
                        report.reconnects+=1
                        report.mark("RECONNECTING",True)
                        report.last_result=reconnect() or "RECONNECTED"
                        report.mark(report.last_result,True)
                        continue
                if why=="DOCK_OFFLINE":wait_dock(report,choice)
                else:delay(5 if why=="LOCKED" else 2)
                continue
            report.begin_setup()
            with standby_inputs(report):
                if OFF.exists() or HANDOFF.exists() or key_testing():continue
                call.STOP.unlink(missing_ok=True)
                delay(.35)
                options=web.settings()
                if options!=choice:continue
                if options.get("quietStandby") is True:
                    detector=None
                elif detector is None:
                    detector=WakeSlot(options)
                else:detector.update(options)
                if web.BIND.is_file():
                    why=web_round(detector,report,options)
                    if why=="DOCK_OFFLINE":report.mark(why,port_guard="PARTIAL_PORTS")
                    elif why not in ("KEYWORD","KEY_REARM","WEB_RETRY"):report.mark(why)
                else:
                    report.mark("NOT_BOUND")
                    return
            if key_testing():continue
            if why=="WEB_RETRY":
                # Release the lock and destroy the failed host before waiting.
                delay(report.page_delay)
            elif why in ("MIC_ERROR","MIC_TIMEOUT","NO_METER"):
                tries=min(tries+1,5)
                delay(2**tries)
            else:
                tries=0
                delay(retry_delay(why,report.last_result))
        except RuntimeError as e:
            if str(e) in ("VERIFY_CLIENT_ROUTING","DETECTOR_STALLED"):
                report.mark("CHECK_REQUIRED")
                return
            report.last_result=str(e) if str(e) in ("CLOSED","HOST_TIMEOUT","DETECTOR_STALLED") else "NOT_READY"
            report.mark("NOT_READY")
            delay(5)
        except (local.Failure,OSError,subprocess.SubprocessError,ValueError):
            report.mark("RETRY")
            delay(5)
    report.mark("OFF")


def main(mode):
    if ROOT.is_symlink():raise RuntimeError("STATE_PATH")
    ROOT.mkdir(parents=True,exist_ok=True)
    if mode=="status":
        print(json.dumps(status(),ensure_ascii=True))
        return
    if mode=="stop":
        if not OFF.exists():
            with OFF.open("xb"):pass
        return
    if mode=="hangup":
        END_CALL.touch()
        return
    if mode not in ("start","login"):raise RuntimeError("USAGE")
    with local.exclusive(LOCK):
        if mode=="start":OFF.unlink(missing_ok=True)
        if OFF.exists():return
        HANDOFF.unlink(missing_ok=True)
        report=Report()
        try:standby(report)
        except Exception:
            report.mark("CHECK_REQUIRED")
            raise
