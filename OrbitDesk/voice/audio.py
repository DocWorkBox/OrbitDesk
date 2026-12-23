"""Windows signals for the selected desk. No default device changes."""
import json
import subprocess
from . import TOOLS as HERE, locks


LOCK=locks.native_lock()
STOP=LOCK.with_suffix(".stop")
FLAGS=getattr(subprocess,"CREATE_NO_WINDOW",0)
WAIT=150


def valid(d):
    return (d.get("ok") is True and d.get("dock_mics")==d.get("dock_speakers")==1
            and all(type(d.get(k)) is bool for k in
                    ("dock_capture","dock_render","dock_audible","other_capture","other_render")))


def valid_roles(d):
    """The two masks describe Windows defaults, never the selected audio path."""
    mask,missing=d.get("dock_roles"),d.get("unresolved_roles",0)
    return (type(mask) is int and type(missing) is int and
            0<=mask<=7 and 0<=missing<=7 and not (mask & missing))


def output_hint(d):
    if not valid_roles(d):return "unknown"
    mask=d["dock_roles"]
    if mask & 3:return "dock"
    if d.get("unresolved_roles",0) & 3:return "unknown"
    return "communications" if mask & 4 else "elsewhere"


def idle(d):
    return (valid(d) and d.get("unlocked",True) is True and not d.get("foreign_capture")
        and valid_roles(d) and not d.get("foreign_render") and not any(d[k] for k in
        ("dock_capture","dock_render","dock_audible","other_capture","other_render")))


def call_output(d):
    # Capture state is the activation signal. A web video or a notification
    # alone cannot transfer ChatGPT's normal output to the Bluetooth dock.
    return valid(d) and d["dock_capture"] and not d["other_capture"]


class Call:
    """Only classify a duplex session. Render-only events can be notifications."""
    def __init__(self,now,timeout=WAIT):
        self.timeout=timeout
        self.start=now
        self.last_capture=None
        self.duplex=False
        self.heard=False
        self.speaking_until=0
        self.other=False
        self.foreign=False


    def tick(self,d,now):
        if not valid(d):return "METER_UNAVAILABLE"
        if d.get("foreign_render"):
            self.foreign=True
            if not d["dock_capture"] and self.last_capture is None:return "ROUTE_CONFLICT"
        if d["other_capture"] or d["other_render"]:
            self.other=True
            if d["other_capture"]:return "OTHER_DEVICE"
        if d["dock_capture"]:
            self.last_capture=now
            if d["dock_render"]:
                self.duplex=True
                if d["dock_audible"]:
                    self.heard=True
                    self.speaking_until=now+.50
                return "SPEAKING" if now<self.speaking_until else "LISTENING"
            # After the first duplex proof, a quiet render gap is listening.
            return "LISTENING" if self.duplex else "MIC_ONLY"
        if self.last_capture is not None:
            if now-self.last_capture>=5:return "ENDED"
            return "RELEASING"
        if now-self.start>=self.timeout:return "NO_CALL"
        return "WAIT_FOR_USER_CALL"


def ports_only(d):
    """Checked inventory is useful for display, never for an audio or key lease."""
    return (type(d) is dict and d.get("ok") is False and d.get("ports_verified") is True
            and type(d.get("unlocked")) is bool
            and valid_roles(d)
            and all(type(d.get(k)) is int and 0<=d[k]<=65535 for k in ("dock_mics","dock_speakers")))


def _inventory(blob):
    if type(blob) is not bytes or not 0<len(blob)<=4096:return None
    try:limited=json.loads(blob.decode("utf-8"))
    except (ValueError,RecursionError):return None
    if not ports_only(limited) or limited.get("error")!="owner_80070005":return None
    return {k:limited[k] for k in ("ok","ports_verified","unlocked","dock_roles","unresolved_roles","dock_mics","dock_speakers") if k in limited}


def snapshot(*,timeout=6):
    try:
        result=subprocess.run([str(HERE/"DotCallActivity.exe")],capture_output=True,
                              creationflags=FLAGS,timeout=timeout,check=True)
    except subprocess.CalledProcessError as exc:
        partial=_inventory(exc.stdout) if exc.returncode==3 else None
        if partial is None:raise
        return partial
    return json.loads(result.stdout)


def child(name,arg):
    return subprocess.Popen([str(HERE/name),arg],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,bufsize=0,creationflags=FLAGS)


def stop(proc):
    try:
        if proc.stdin and not proc.stdin.closed:
            proc.stdin.close()
        if proc.stdout:proc.stdout.close()
        if proc.stderr:proc.stderr.close()
        proc.wait(timeout=3)
    except (OSError,subprocess.TimeoutExpired):
        if proc.poll() is None:proc.kill()
        proc.wait(timeout=2)


