"""Short local-only check, isolated from standby, with a parent-controlled lease."""
import json
import os
import subprocess
import threading
import time
from OrbitDesk.voice import station
from OrbitDesk.voice.kws import Detector,detector_args
from OrbitDesk.voice.web import supported_word, supported_near


def error(reason):
    return {"ok":False,"error":reason}


class Comparison:
    """Two local decoders share a short user-started test. Only the chosen one can stop it."""
    def __init__(self,selected,other,active):
        self.selected=selected
        self.other=other
        self.active=active
        self.other_detected=False

    def reset(self):
        # A test owns this wrapper for exactly one listen() invocation. The
        # final reset drops both streams, keeping just the comparison bit.
        self.selected.reset()
        self.other.reset()

    def feed(self,data):
        if not self.active():return False
        detected=self.selected.feed(data)
        if not self.other_detected and self.active() and self.other.feed(data):
            self.other_detected=self.active()
        return detected and self.active()


def run(args,notify,stopped,clock=time.monotonic,*,compare=False):
    if (not isinstance(args,dict) or set(args)-{"nearWord","strictWake","sensitiveWake"}!={"keyword","confirmed"} or args["confirmed"] is not True
            or type(args.get("strictWake",False)) is not bool or type(args.get("sensitiveWake",False)) is not bool
            or (args.get("strictWake") and args.get("sensitiveWake"))
            or not isinstance(args["keyword"],str) or not supported_word(args["keyword"])):
        return error("INVALID_SETTINGS")
    if "nearWord" in args and not supported_near(args["keyword"],args["nearWord"]):
        return error("INVALID_NEAR_WORD")
    if stopped():return error("CANCELLED")
    try:
        station.ROOT.mkdir(parents=True,exist_ok=True)
        from OrbitDesk.buttoncheck import check_inputs
        with check_inputs(word=True,stopped=stopped):
            conflict=station.reason(station.call.snapshot())
            if conflict:return error(conflict)
            if stopped():return error("CANCELLED")
            detector=Detector(args["keyword"],**detector_args(args))
            if stopped():return error("CANCELLED")
            if compare:
                other=dict(args,strictWake=not (args.get("strictWake") or args.get("sensitiveWake")),sensitiveWake=False)
                secondary=Detector(args["keyword"],**detector_args(other))
                if stopped():return error("CANCELLED")
            startup=clock()+7
            deadline=None

            class Mark:
                def mark(self,name):
                    nonlocal deadline
                    if name=="LOCAL_KEYWORD" and deadline is None and clock()<startup and not stopped():
                        deadline=clock()+10
                        notify()

            def cancel():
                return stopped() or clock()>=(deadline if deadline is not None else startup)
            check=detector
            if compare:
                check=Comparison(detector,secondary,
                    lambda:deadline is not None and not cancel())
            # Discard pre-ready, late and unknown events. The callback lives
            # only for this one-shot test, never in the running station.
            hint=None
            def reject(code):
                nonlocal hint
                if deadline is None or clock()>=deadline:return
                if code=="SIMILAR" and "nearWord" in args:hint=code
                if code=="ENDING" and args["keyword"][-1]==args["keyword"][-2]:hint=code
            if cancel():return error("CANCELLED")
            detector.on_reject=reject
            try:result=station.listen(check,Mark(),cancel)
            finally:detector.on_reject=None
            if stopped():return error("CANCELLED")
            extra={"alternate":check.other_detected} if compare else {}
            if result=="KEYWORD" and deadline is not None and clock()<deadline:
                return {"ok":True,"detected":True,**extra}
            if result in ("PAUSED","KEYWORD") and deadline is not None and clock()>=deadline:
                reply={"ok":True,"detected":False,**extra}
                if hint and result=="PAUSED":reply["hint"]=hint
                return reply
            if result in ("LOCKED","DOCK_OFFLINE","NO_METER","MIC_BUSY","AUDIO_BUSY","OTHER_INPUT","OTHER_OUTPUT",
                          "CHECK_DEFAULT_OUTPUT","MIC_TIMEOUT","MIC_ERROR"):
                return error(result)
            return error("MIC_TIMEOUT")
    except station.local.Failure as exc:return error("CANCELLED" if str(exc)=="CANCELLED" else "STOP_FIRST")
    except (OSError,RuntimeError,ValueError,subprocess.SubprocessError):return error("MIC_ERROR")


def check_stdio(source,sink,*,button=False):
    # A single request and an open anonymous pipe. Any later byte or EOF stops listening.
    try:
        fd=source.fileno()
        line=b""
        while not line.endswith(b"\n") and len(line)<512:
            ch=os.read(fd,1)
            if not ch:return 2
            line+=ch
        if not line.endswith(b"\n"):return 2
        args=json.loads(line.decode("utf8"))
        revoked=threading.Event()
        def watch():
            try:os.read(fd,1)
            except OSError:pass
            finally:revoked.set()
        threading.Thread(target=watch,daemon=True).start()
        def ready():
            sink.write(b'{"ready":true}\n')
            sink.flush()
        if button:
            from OrbitDesk import buttoncheck
            result=buttoncheck.run(args,ready,revoked.is_set)
        else:
            result=run(args,ready,revoked.is_set,compare=True)
        sink.write(json.dumps(result,ensure_ascii=True).encode("ascii")+b"\n")
        sink.flush()
        return 0
    except (ValueError,OSError):return 2
