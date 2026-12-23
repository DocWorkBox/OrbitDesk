"""An isolated, opt-in Dot connection. No local port or externally writable dial queue."""
import contextlib
import json
import queue
import re
import subprocess
import threading
import time

from . import audio as call, TOOLS as BASE, HOME
from .kws import supported as supported_word, supported_near

HOST=BASE/"webdot"
class Binding:
    @staticmethod
    def legacy():
        return (HOME.parent/"OrbitMimi"/"mimi.v1").is_file()
    @staticmethod
    def is_file():
        return not (HOME/"Dot"/"unbound").exists() and (
            (HOME/"Dot"/"choice.v3").is_file() or (HOME/"Dot"/"choice.v2").is_file() or Binding.legacy())
    exists=is_file
    @staticmethod
    def revision():
        # Compare only local file metadata, never the encrypted binding contents.
        # The original binding also needs a fresh check on every return.
        from stat import S_ISREG
        base=HOME/"Dot"
        try:
            if HOME.is_symlink() or HOME.is_junction() or base.is_symlink() or base.is_junction() or (base/"unbound").exists():
                return None
            stamps=[]
            for path in (base/"choice.v3",base/"choice.v2",HOME/"dock.json"):
                if path.is_symlink():return None
                try:info=path.stat()
                except FileNotFoundError:
                    stamps.append(None)
                    continue
                if not S_ISREG(info.st_mode):return None
                stamps.append((info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns))
            if not any(stamps[:2]):
                folder=HOME.parent/"OrbitMimi"
                legacy=folder/"mimi.v1"
                if folder.is_symlink() or folder.is_junction() or legacy.is_symlink():return None
                info=legacy.stat()
                if not S_ISREG(info.st_mode):return None
                stamps.append((info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns))
            return tuple(stamps)
        except OSError:return None
BIND=Binding()
KEYS={"none","call","face","hangup","toggle"}
KWS={"你好青禾","你好星眸","你好助手","小星你好"}


def _unique(rows):
    result=dict(rows)
    if len(result)!=len(rows):raise ValueError("duplicate")
    return result


def settings():
    path=HOME/"settings.json"
    try:
        if HOME.is_symlink() or HOME.is_junction() or path.is_symlink():
            raise ValueError("settings path")
        if path.stat().st_size>4096:raise ValueError("settings size")
        raw=path.read_bytes()
    except FileNotFoundError:
        legacy=(Binding.legacy() and not any((HOME/"Dot"/v).exists() for v in ("choice.v2","choice.v3","unbound")))
        return {"key":"none","keyword":"你好咪咪" if legacy else "你好星眸","autostart":False}
    except (OSError,ValueError):
        raw=b""
    try:
        d=json.loads(raw.decode("utf-8"),object_pairs_hook=_unique)
        bools={"autostart","reconnect","quietStandby","workEvents","strictWake","sensitiveWake","muteKeyTone","longReplyWait"}
        if (type(d) is dict and not set(d)-bools-{"key","keyword","nearWord"}
            and all(type(d.get(k,False)) is bool for k in bools)
            and not (d.get("strictWake") and d.get("sensitiveWake"))
            and d["key"] in KEYS and supported_word(d["keyword"])
            and ("nearWord" not in d or supported_near(d["keyword"],d["nearWord"]))):
            if d.get("strictWake") is not True:d.pop("strictWake",None)
            if d.get("sensitiveWake") is not True:d.pop("sensitiveWake",None)
            if d.get("muteKeyTone") is not True:d.pop("muteKeyTone",None)
            if d.get("longReplyWait") is not True:d.pop("longReplyWait",None)
            return d
    except (ValueError,TypeError,KeyError,OSError,RecursionError):pass
    # If a previous selection is unreadable, never substitute an active mic.
    return {"key":"none","keyword":"你好星眸","autostart":False,"quietStandby":True,"_invalid":True}


class Pipe:
    def __init__(self,program,*opts):
        self.clean_exit=False
        self.lines=queue.Queue(32)
        self.tray=threading.Event()
        self.tray_at=None
        self.control_source=None
        self.proc=subprocess.Popen([str(program),*opts],cwd=program.parent,stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=call.FLAGS,bufsize=0)
        def read():
            try:
                for line in self.proc.stdout:
                    if len(line)>1536:break
                    value=line.decode("ascii").strip()
                    if value in ("TRAY_CALL","PANEL_CALL") and program==HOST/"DotVoice.exe" and opts in (("--station",),("--panel",)):
                        if not self.tray.is_set():
                            self.control_source="TRAY" if value=="TRAY_CALL" else "PANEL"
                            self.tray_at=time.monotonic()
                            self.tray.set()
                        continue
                    self.lines.put(value,timeout=.45)
            except (OSError,ValueError,queue.Full):pass
            try:self.lines.put_nowait(None)
            except queue.Full:pass
        self.reader=threading.Thread(target=read,daemon=True)
        self.reader.start()

    def receive(self,timeout=3):
        try:line=self.lines.get(timeout=timeout)
        except queue.Empty:raise RuntimeError("HOST_TIMEOUT") from None
        if not line:raise RuntimeError("CLOSED")
        return line

    def command(self,msg,timeout=3):
        self.proc.stdin.write((msg+"\n").encode("ascii"))
        self.proc.stdin.flush()
        return self.receive(timeout)

    def end_input(self):
        # EOF is the private stop signal. Do not wait for the child here.
        try:self.proc.stdin.close()
        except OSError:pass

    def close(self):
        self.clean_exit=False
        self.end_input()
        natural=False
        try:natural=self.proc.wait(timeout=2.8)==0
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            self.proc.wait(timeout=3)
        self.reader.join(.6)
        self.proc.stdout.close()
        self.clean_exit=natural and not self.reader.is_alive()


class Session:
    """Prepare with the microphone closed. Only a fresh local event may call dial."""
    def __init__(self,panel=False):
        self.pipe=None
        self.browser=None
        self.used=False
        self.panel=panel
        self.released=False
        self.refreshing=False
        self.revision=None
        self.repeats=0
        self.verified=False
        self.ready_at=None
        self.key_stop_at=None
        self.handoff=None
        self.waiting=None

    def unchanged(self):
        return self.revision is None or self.revision==BIND.revision()

    def due_idle(self):
        elapsed=time.monotonic()-self.ready_at if self.ready_at is not None else -1
        return (1750<=elapsed<=1830 and self.verified and not self.panel and not self.used
                and not self.released and self.repeats<7 and bool(self.revision) and self.unchanged()
                and self.pipe is not None and self.pipe.proc.poll() is None and not self.pipe.tray.is_set())

    def renew_idle(self):
        """Keep the verified document only after a regular 30-minute input rotation."""
        if not self.due_idle():return False
        self.used=True
        try:
            ok=self.pipe.command("RENEW",timeout=2)=="RENEWED"
        except (RuntimeError,OSError,ValueError):return False
        self.released=(ok and self.unchanged() and not self.pipe.tray.is_set() and self.pipe.proc.poll() is None)
        return self.released

    def release(self):
        """Exchange a spent lease for an idle document, without granting another."""
        if (not self.used or self.panel or self.released or self.repeats>=7 or not self.revision
                or not self.unchanged() or self.pipe is None):return False
        try:
            reply=self.pipe.command("RELEASE",timeout=2)
            self.refreshing=reply=="RELOADING"
            self.released=self.refreshing or reply=="RELEASED"
        except (RuntimeError,OSError,ValueError):return False
        return self.released

    def take_next(self):
        if (not self.released or not self.used or self.pipe is None or not self.revision or
                not self.unchanged() or self.pipe.proc.poll() is not None):
            return None
        nxt=Session()
        nxt.revision=self.revision
        nxt.repeats=self.repeats+1
        nxt.refreshing=self.refreshing
        nxt.pipe,nxt.browser=self.pipe,self.browser
        # The host rejects all UI actions until the next STANDBY verdict.
        # RELEASED was read after all commands belonging to the previous call.
        nxt.pipe.control_source=None
        nxt.pipe.tray_at=None
        nxt.pipe.tray.clear()
        self.pipe=None
        self.browser=None
        self.released=False
        return nxt

    def open(self,*,standby_check=False):
        if not BIND.is_file():return "NOT_BOUND"
        if self.used or self.verified:return "STALE"
        if self.pipe is not None:
            if not self.repeats or standby_check or self.panel or not self.unchanged():return "STALE"
            result=self.ready(26 if self.refreshing else 3)
            self.verified=result=="READY"
            if self.verified:self.ready_at=time.monotonic()
            return result
        if not self.panel and not standby_check:self.revision=BIND.revision()
        self.pipe=Pipe(HOST/"DotVoice.exe","--verify-standby" if standby_check else "--panel" if self.panel else "--station")
        line=self.pipe.receive(18)
        if not re.fullmatch(r"VIEW [1-9]\d{0,8}",line):return "LOGIN_REQUIRED" if line=="LOGIN_REQUIRED" else "HOST_ERROR"
        self.browser=line.split()[1]
        result=self.ready(26)
        self.verified=result=="READY" and not standby_check
        if self.verified:self.ready_at=time.monotonic()
        return result

    def ready(self,seconds):
        until=time.monotonic()+seconds
        # Standby may follow an initial Dots redirect. It has no access to
        # endpoint selection. After a trigger, accept only the original page.
        active=self.used
        reply=self.pipe.command("PREPARE" if active else "STANDBY")
        def expired():
            if not active and reply in ("DIFFERENT_PAGE","NO_DOT_CALL","AMBIGUOUS","LOGIN_REQUIRED","IN_USE"):
                return reply
            return "HOST_TIMEOUT"
        redirects=0
        while time.monotonic()<until:
            if active:
                if reply not in ("PREPARING","BUSY"):break
            elif reply=="DIFFERENT_PAGE" and redirects<2:
                redirects+=1
            elif reply not in ("CHECKING","NOT_LOADED","NO_DOT_CALL"):break
            if not active and self.waiting is not None and self.waiting() is False:return "PAUSED"
            # A retired, reverified page still needs a second header check at
            # least 200 ms later. Navigation, redirects and cold starts keep
            # their normal cadence. The host enforces that lower bound too.
            same_page=self.repeats and reply=="CHECKING"
            time.sleep(.08 if active else .225 if same_page else .35)
            if time.monotonic()>=until:return expired()
            reply=self.pipe.command("PROBE" if active else "STANDBY")
        if time.monotonic()>=until:return expired()
        return reply if re.fullmatch("[A-Z_]{2,30}",reply) else "HOST_ERROR"

    def close(self):
        if self.pipe:self.pipe.close()


ISSUES=frozenset(("METER","LOCK","DEFAULT","INPUT_CHANGED","OUTPUT_CHANGED","INPUT_BUSY",
                  "OUTPUT_BUSY","MULTIPLE","PORTS_LOST","MIC_LOST","SPEAKER_LOST","IN_USE"))


def route_problem(d,*,idle=False):
    """Return the first failed guard. Never forward endpoint names, PIDs or exception text."""
    if (type(d) is not dict or d.get("ok") is not True
        or any(type(d.get(k)) is not int or d[k]<0 for k in ("dock_mics","dock_speakers","dock_roles"))
        or any(type(d.get(k)) is not bool for k in ("unlocked","dock_capture","dock_render",
            "dock_audible","other_capture","other_render","foreign_render","foreign_capture"))):
        return "METER"
    if not d["unlocked"]:return "LOCK"
    if d["dock_roles"]:return "DEFAULT"
    if d["other_capture"]:return "INPUT_CHANGED"
    if d["other_render"]:return "OUTPUT_CHANGED"
    if d["foreign_capture"]:return "INPUT_BUSY"
    if d["foreign_render"]:return "OUTPUT_BUSY"
    count=(d["dock_mics"],d["dock_speakers"])
    if max(count)>1:return "MULTIPLE"
    if count==(0,0):return "PORTS_LOST"
    if not count[0]:return "MIC_LOST"
    if not count[1]:return "SPEAKER_LOST"
    if idle and (d["dock_capture"] or d["dock_render"] or d["dock_audible"]):return "IN_USE"
    return None


def safe(d):
    return route_problem(d) is None


def dial(session,report,stop,trigger):
    if session.used or trigger not in ("KEYWORD","KEY","TRAY","PANEL"):return "STALE"
    if not session.verified or not session.unchanged():return "STALE"
    if trigger in ("TRAY","PANEL") and (not session.pipe.tray.is_set() or session.pipe.control_source!=trigger or session.pipe.tray_at is None
            or not 0<=time.monotonic()-session.pipe.tray_at<=3):return "STALE"
    session.used=True
    if stop():return "CANCELLED"
    report.trigger(trigger)
    result="NOT_READY"
    try:
        result=_attempt(session,report,stop)
        return result
    except RuntimeError as exc:
        if str(exc) in ("CLOSED","HOST_TIMEOUT"):result=str(exc)
        raise
    finally:
        report.finish(result)


def audio_failure(value):
    # Never forward strings obtained from the document. Report one of a
    # small set of local diagnostics and no labels, IDs, or endpoint counts.
    if type(value) is not str:return "WEB_NOT_READY"
    if value in ("NO_DOT_CALL","AMBIGUOUS","DIFFERENT_PAGE","IN_USE","HOST_TIMEOUT","STALE"):
        return value
    if value in ("ERROR","MEDIA_UNAVAILABLE","HOST_ERROR"):return "WEB_ROUTE"
    token=r"(OK|MANY|NONE|HIDDEN|FORMAT|ABSENT)"
    match=re.fullmatch(r"DOCK_"+token+"_"+token,value)
    if not match:return "WEB_NOT_READY"
    ends=match.groups()
    if "MANY" in ends:return "WEB_MULTIPLE"
    if "HIDDEN" in ends or "FORMAT" in ends:return "WEB_LABELS"
    if ends==("OK","OK"):return "WEB_NOT_READY"
    if "OK" not in ends:return "WEB_PAIR"
    return "WEB_INPUT" if ends[0]!="OK" else "WEB_OUTPUT"


CAPTURE_STATES=frozenset(("NOT_ASKED","PENDING","OPENED","DENIED","MISSING","BUSY","FAILED"))


def _missing_capture(session,report,stop):
    # Inspect the already activated page once. No device open, page text,
    # browser-generated error messages, or implicit second dial.
    if not stop() and type(getattr(report,"attempt",None)) is dict:
        try:reason=session.pipe.command("CAPTURE_STATE",timeout=.45)
        except (OSError,RuntimeError,ValueError):reason=None
        if type(reason) is str and reason in CAPTURE_STATES:report.attempt["capture_status"]=reason
    return "NO_CALL"


class _SilentDrain:
    """Corroborate an ended call using the native meter's short high-rate burst."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.start=None
        self.samples=self.headers=0

    def reading(self,now,previous,zero):
        # Native observations arrive about every 60 ms after capture ends.
        # Never accumulate certainty across missing data or a pipe backlog.
        if not zero or previous is None or not .020<=now-previous<=.100:
            self.reset()
        if zero:
            if self.start is None:self.start=now
            self.samples+=1

    def confirmed(self,now):
        if self.start is None:return False
        self.headers+=1
        return self.samples>=6 and self.headers>=3 and now-self.start>=.30


def _attempt(session,report,stop):
    started=time.monotonic_ns()
    meter=None
    retained=False
    returned=zero_since=previous_meter=return_kind=None
    burst=_SilentDrain()
    reply=None
    try:
        # The native wake lease is already closed. Reject conflicts before
        # granting the page access to endpoint labels, then check again using
        # the dedicated WebView meter immediately before activation.
        before=call.snapshot()
        problem=route_problem(before,idle=True)
        if problem:return report.interrupted(problem)
        if stop():return "CANCELLED"
        if not 0<=time.monotonic_ns()-started<=3_000_000_000:return "STALE"
        # Snapshot this preference once. Only a confirmed first reply can
        # start the optional longer timer. Do not read the input signal.
        long_wait=settings().get("longReplyWait") is True
        prepared=session.ready(3)
        if prepared!="READY":return audio_failure(prepared)
        if stop():return "CANCELLED"
        meter=Pipe(HOST/"WebMeter.exe","--watch",session.browser)
        d=json.loads(meter.receive())
        if stop():return "CANCELLED"
        if not 0<=time.monotonic_ns()-started<=5_000_000_000:return "STALE"
        problem=route_problem(d,idle=True)
        if problem:return report.interrupted(problem)
        report.prepared+=1
        if session.pipe.command("DIAL")!="DIALING":return "DIAL_REFUSED"
        report.observe("dial")
        report.mark("DIALING")
        state=call.Call(time.monotonic(),timeout=22)
        seen_ui=heard=duplex=False
        no_mic_return=None
        last_audio=last_test=state.start
        while not stop():
            d=json.loads(meter.receive(1.9))
            now=time.monotonic()
            problem=route_problem(d)
            if problem:return report.interrupted(problem)
            releasing=state.last_capture is not None and not d["dock_capture"]
            if releasing and getattr(report,'releasing_at',None) is None:
                report.mark('RELEASING')
            idle=releasing and call.idle(d)
            # Some WebView versions keep their last render session active at
            # digital zero after the call UI and capture have both disappeared.
            # A low volume, missing field or single quiet sample is insufficient.
            trailing=(releasing and not session.panel and d["dock_render"] and not d["dock_audible"]
                      and d.get("dock_zero") is True and not d.get("diagnostic"))
            # Observe the header while waiting for digital silence. Do not count
            # an earlier header across a change of stream, missing samples, a
            # timer jump or noise. Sending RELEASE still needs both proofs.
            continuous=previous_meter is not None and 0<now-previous_meter<=.46
            if not continuous or not call.idle(d) or state.last_capture is not None:
                no_mic_return=None
            kind="IDLE" if idle else "ZERO" if trailing else None
            if not continuous or kind is None or kind!=return_kind:
                returned=zero_since=None
            return_kind=kind
            if trailing and zero_since is None:zero_since=now
            burst.reading(now,previous_meter,trailing)
            previous_meter=now
            silent_return=trailing and now-zero_since>=.78
            if now-last_test>=(.10 if releasing else .65):
                reply=session.pipe.command("LIVE")
                if reply not in ("DIALING","MIC","CALL_UI","RETURNED"):return "MEDIA_LOST"
                if reply=="CALL_UI":
                    seen_ui=True
                    report.observe("ui")
                if (reply=="RETURNED" and seen_ui and state.last_capture is None and call.idle(d)
                        and continuous and time.monotonic()-now<.45):
                    # Do not burn the rest of the connection timeout after a
                    # cancelled or failed setup. Require sustained idle audio
                    # and repeated returns to the same verified call button.
                    if no_mic_return is None:no_mic_return=now
                    elif now-no_mic_return>=1.50 and now-state.start>=3.0:
                        return _missing_capture(session,report,stop)
                else:no_mic_return=None
                if reply=="RETURNED" and kind and seen_ui and heard and duplex:
                    # Slow meters retain the full .78 s guard. Shorten only
                    # with six consecutive digital-zero readings and three
                    # verified returns of the bound, microphone-free header.
                    if trailing and burst.confirmed(now):silent_return=True
                    if returned is None:
                        returned=now
                        if hasattr(report,'return_mark'):report.return_mark("header")
                    elif ((idle or silent_return) and now-returned>=(.16 if idle else .30) and now-state.last_capture>=.22
                          and time.monotonic()-now<.45 and not stop()):
                        session.handoff="LIMIT" if session.repeats>=7 else "RESET"
                        if hasattr(report,'return_mark'):report.return_mark("retire")
                        if not session.panel and session.release() is True:
                            retained=True
                            session.handoff=kind
                            if silent_return:
                                # Do not reuse a page with a renderer left over.
                                # Verify the host actually released all routes.
                                retained=False
                                try:
                                    released_at=time.monotonic()
                                    for _ in range(3):
                                        if stop() or time.monotonic()-released_at>.85:break
                                        sample=json.loads(meter.receive(.52))
                                        if route_problem(sample) or sample["dock_capture"] or sample["dock_audible"]:break
                                        if call.idle(sample) and time.monotonic()-released_at<=.85:
                                            retained=not stop() and session.unchanged()
                                            break
                                except (RuntimeError,ValueError,OSError,subprocess.SubprocessError):pass
                                if not retained:
                                    session.released=False
                                    session.handoff="DRAIN"
                            if retained and getattr(session,'refreshing',False) is True:
                                session.handoff="FRESH"
                            if retained and hasattr(report,'return_mark'):report.return_mark("quiet")
                        return "ENDED"
                else:
                    returned=None
                    burst.reset()
                last_test=now
            phase=state.tick(d,now)
            if d["dock_capture"]:report.observe("capture")
            if d["dock_capture"] and d["dock_audible"]:last_audio=now
            if state.duplex and not duplex:
                duplex=True
                report.duplex+=1
                report.observe("duplex")
            if state.heard and not heard:
                heard=True
                report.heard+=1
                report.observe("signal")
            if seen_ui and heard and not report.ui_ok:
                report.ui_ok=True
            if phase=="ENDED":
                # Local enums only. No button text, audio or identifiers.
                session.handoff=("UI" if not seen_ui else "SIGNAL" if not (heard and duplex)
                    else "TRACK" if reply=="MIC" else "UI" if reply=="CALL_UI"
                    else "BUTTON" if reply!="RETURNED" else "PLAYBACK" if not idle else "RESET")
                return phase
            if phase=="NO_CALL":return _missing_capture(session,report,stop)
            if phase in ("OTHER_DEVICE","METER_UNAVAILABLE","ROUTE_CONFLICT"):return phase
            wait=180 if long_wait and heard else 60
            if now-state.start>900 or now-last_audio>wait:
                reason="DURATION_900" if now-state.start>900 else "NO_REPLY_180" if wait==180 else "NO_REPLY_60"
                if type(getattr(report,"attempt",None)) is dict:report.attempt["limit"]=reason
                return "CALL_LIMIT"
            if now-state.start>26 and not duplex:return "NO_DUPLEX"
            report.mark(phase)
        return "STOPPED"
    finally:
        # The browser owns the audio tracks. Signal it before waiting for the
        # read-only meter, even if a sample is bad or the route disappears.
        try:
            if not retained:session.pipe.end_input()
        finally:
            if meter is not None:meter.close()


_KEY_RETRY=.55


def fresh_key(signal,now=None):
    at=getattr(signal,"at",None)
    if now is None:now=time.monotonic()
    return type(at) in (float,int) and 0<=now-at<=3 and signal.is_set()


class KeyLease:
    """A press belongs to one explicitly armed helper, never to its successor."""
    def __init__(self,action):
        if action not in ("call","face","hangup","none"):raise ValueError("KEY_ACTION")
        self.action=action
        self.state="OFF"
        self.at=None
        self.ready_at=None
        self._hit=threading.Event()
        self._done=threading.Event()
        self._press_exited=False
        self.idle_at=self._idle_requested=None
        self._acknowledged=False
        self.media=None
        self._thread=self._proc=None
        self._lock=threading.Lock()
        if action!="none":
            self.state="ARMING"
            self._thread=threading.Thread(target=self._pump,daemon=True)
            self._thread.start()

    def is_set(self):return self._hit.is_set()

    def idle_player(self,generation):
        """Put only the currently primed media player into Play-receive mode."""
        with self._lock:
            if (generation is None or generation!=self.ready_at or self._idle_requested is not None
                    or self.action not in ("call","face") or self.state not in ("READY","PLAY_ONLY")
                    or self._done.is_set() or self.is_set() or self._proc is None):return
            self._idle_requested=generation
            try:
                self._proc.stdin.write(b"I")
                self._proc.stdin.flush()
            except (OSError,ValueError):pass  # A retiring lease cannot confirm a press.

    def confirm_tone(self,muted):
        """Only an accepted media event, after the listener exits. No fallback."""
        if (muted is not False or self.action not in ("call","face","hangup") or
                self.state!="OFF" or not self._press_exited or not fresh_key(self)):
            return None
        with self._lock:
            if self._acknowledged:return None
            self._acknowledged=True
        proc=None
        try:
            proc=call.child("DockKeys.exe","--key-tone")
            return "sent" if proc.wait(timeout=1.35)==0 else "unavailable"
        except (OSError,ValueError,subprocess.SubprocessError):return "unavailable"
        finally:
            if proc is not None:
                try:call.stop(proc)
                except (OSError,ValueError,subprocess.SubprocessError):pass

    def retired_press(self):
        """The old one-shot listener exited. GSMTC has no physical key-up event."""
        return (self.action=="hangup" and self.state=="OFF" and self.is_set()
                and self._done.is_set() and self._press_exited and self._proc is None
                and self._thread is not None and not self._thread.is_alive())

    def _watch(self,p):
        # Only a positive READY followed by START from this pipe may trigger.
        ready=False
        while not self._done.is_set():
            line=p.stdout.readline(24)
            if self._done.is_set():return False
            if line in (b"WAIT_MEDIA\n",b"WAIT_MEDIA\r\n") and not ready:
                self.state="WAIT_MEDIA"
            elif line in (b"ARMING\n",b"ARMING\r\n") and not ready:
                self.state="ARMING"
            elif line in (b"READY\n",b"READY\r\n") and not ready:
                self.idle_at=self._idle_requested=None
                self.ready_at=time.monotonic()
                self.state="READY"
                ready=True
            elif line in (b"IDLE_READY\n",b"IDLE_READY\r\n") and ready and self._idle_requested==self.ready_at:
                self.idle_at=self.ready_at
                self.state="READY"
            elif line in (b"PLAY_ONLY\n",b"PLAY_ONLY\r\n") and ready:
                # Hosts may send PLAY while reconnecting. Never treat it as consent.
                self.media=("PLAY_ONLY",int(time.time()))
                self.state="PLAY_ONLY"
            elif line in (b"PAUSE_SEEN\n",b"PAUSE_SEEN\r\n") and ready:
                # Observation only. A subsequent START is mandatory.
                self.media=("PAUSE_SEEN",int(time.time()))
            elif line in (b"YIELD\n",b"YIELD\r\n"):
                self.state="WAIT_MEDIA"
                self.idle_at=None
                return True
            elif line in (b"START\n",b"START\r\n",b"START_PLAY\n",b"START_PLAY\r\n") and ready:
                with self._lock:
                    if not self._done.is_set():
                        self.at=time.monotonic()
                        self.media=("PLAY" if line.startswith(b"START_PLAY") else "PAUSE",int(time.time()))
                        self.state="PRESSED"
                        self._hit.set()
                return False
            else:break
        return False

    def _pump(self):
        option="--desk-key"
        try:
            while not self._done.is_set():
                p=call.child("DockKeys.exe",option)
                try:
                    with self._lock:
                        if self._done.is_set():return
                        self._proc=p
                    if not self._watch(p):return
                finally:
                    with self._lock:self._proc=None
                    call.stop(p)
                    if self.is_set():self._press_exited=p.poll()==0
                # Another player took ownership or the idle lease expired. Wait again.
                # A lock, loss of device, error or ordinary EOF never gets here.
                if self._done.wait(_KEY_RETRY):return
                option="--desk-return"
        except (OSError,ValueError,subprocess.SubprocessError):pass
        finally:
            if not self.is_set() and not self._done.is_set():self.state="UNAVAILABLE"

    def close(self):
        with self._lock:
            self._done.set()
            p=self._proc
            if p:
                try:p.stdin.close()
                except (OSError,ValueError):pass
        if self._thread:
            self._thread.join(.8)
            if self._thread.is_alive() and p and p.poll() is None:
                try:p.terminate()
                except OSError:pass
                self._thread.join(1)
        self.state="OFF"


@contextlib.contextmanager
def key_listener(action):
    receiver=KeyLease(action)
    try:yield receiver
    finally:receiver.close()


def probe():
    with contextlib.closing(Session()) as s:
        state=s.open(standby_check=True)
        safe_states={"NOT_BOUND","LOGIN_REQUIRED","READY","DIFFERENT_PAGE","NOT_LOADED",
                     "HOST_ERROR","IN_USE","NO_DOT_CALL","AMBIGUOUS","HOST_TIMEOUT","PAGE_CERTIFICATE","MEDIA_UNAVAILABLE"}
        return {"state":state if state in safe_states else "UNAVAILABLE"}
