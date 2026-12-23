"""Owner-started check of the dock's shared media key, isolated from calls."""
from contextlib import ExitStack, contextmanager
import queue
import subprocess
import threading
import time
from OrbitDesk.voice import station


def error(code):
    return {"ok":False,"error":code}


def can_yield(current,*,during=False):
    stamp=current.get("at")
    if (current.get("panel_only") or current.get("disabled") or
            current.get("key_test_supported") is not True or
            type(stamp) is not int or not 0<=time.time()-stamp<17):return False
    state=current.get("state")
    if current.get("local_checks") is not True:
        return current.get("web") is True and state in ("BUTTON_READY","LOCAL_KEYWORD")
    return ((during and state in ("KEY_CHECK","WORD_CHECK")) or state in station.LOCAL_CHECK_STATES)


def receive(notify,stopped):
    """This helper has no call capability. Neither START nor a stale READY is a result."""
    proc=station.call.child("DockKeys.exe","--test-key")
    replies=queue.Queue(maxsize=8)
    def read():
        try:
            while True:
                line=proc.stdout.readline(26)
                replies.put_nowait(line)
                if not line or not line.endswith(b"\n"):break
        except (ValueError,OSError,queue.Full):pass
    pump=threading.Thread(target=read,daemon=True)
    try:
        pump.start()
        deadline=time.monotonic()+24
        ready=False
        while time.monotonic()<deadline:
            if stopped():return error("CANCELLED")
            try:line=replies.get(timeout=.08)
            except queue.Empty:continue
            if stopped():return error("CANCELLED")
            if not line.endswith(b"\n"):break
            event=line.removesuffix(b"\n").removesuffix(b"\r")
            if event==b"ARMING" and not ready:continue
            if event==b"READY" and not ready:
                ready=True
                notify()
                continue
            if event in (b"TEST_BUSY",b"TEST_LOST") or (ready and event in (
                        b"TEST_PAUSE",b"TEST_PLAY",b"TEST_TIMEOUT")):
                return {"ok":True,"button":event[5:].decode("ascii")}
            break
        return error("KEY_UNAVAILABLE")
    finally:
        try:
            if proc.stdin:proc.stdin.close()
            proc.wait(timeout=1.5)
        except (subprocess.TimeoutExpired,ValueError,OSError):
            if proc.poll() is None:proc.kill()
        finally:
            if pump.ident is not None:pump.join(.5)
            station.call.stop(proc)


@contextmanager
def check_inputs(*,word=False,stopped):
    """A local test never takes a call lease by force or waits for the network."""
    current=station.status()
    live=current.get("running") is True
    if live and (not can_yield(current) or (word and not current.get("local_checks"))):
        raise station.local.Failure("BUSY")
    if station.ROOT.is_symlink():raise station.local.Failure("STATE")
    station.ROOT.mkdir(parents=True,exist_ok=True)
    with ExitStack() as scope:
        if word:scope.enter_context(station.local.exclusive(station.ROOT/"test-word.lock"))
        scope.enter_context(station.local.exclusive(station.key_test_file()))
        deadline=time.monotonic()+5
        while True:
            if stopped():raise station.local.Failure("CANCELLED")
            try:
                scope.enter_context(station.local.exclusive(station.call.LOCK))
                break
            except station.local.Failure as exc:
                if str(exc)!="BUSY" or not live or time.monotonic()>=deadline:raise
                if not can_yield(station.status(),during=True):raise
                time.sleep(.06)
        if live and not word and current.get("state") in ("BUTTON_READY","LOCAL_KEYWORD","INPUT_RESUME"):
            # The Bluetooth hands-free channel needs a short local drain.
            for _ in range(6):
                if stopped():raise station.local.Failure("CANCELLED")
                time.sleep(.08)
        yield


def run(args,notify,stopped):
    if type(args) is not dict or set(args)!={"confirmed"} or args["confirmed"] is not True:
        return error("CANCELLED")
    if stopped():return error("CANCELLED")
    try:
        with check_inputs(stopped=stopped):
            if stopped():return error("CANCELLED")
            why=station.reason(station.call.snapshot())
            if why=="AUDIO_BUSY":return {"ok":True,"button":"BUSY"}
            if why:return error(why)
            if stopped():return error("CANCELLED")
            return receive(notify,stopped)
    except station.local.Failure as exc:
        return error("STOP_FIRST" if str(exc)=="BUSY" else "CANCELLED" if str(exc)=="CANCELLED" else "STATE")
    except (OSError,ValueError,subprocess.SubprocessError):
        return error("KEY_UNAVAILABLE")
