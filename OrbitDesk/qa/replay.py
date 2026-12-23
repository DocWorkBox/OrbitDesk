"""Read bounded, newline-delimited telemetry on stdin. No external actions.

The same foreground tracker runs in the Windows and Android routes. Only
aggregate counts and a confirmed duration are returned. Excludes user data.
"""
from collections import deque
import json
import sys

from OrbitDesk.band import health, incidents
from OrbitDesk.band.recovery import Recovery

MAX_LINE=4096
MAX_ROWS=100000
FIELDS=("phase","reason","seq","ms","frames","ok","fail","pending","gap")
LIGHT=("pending","held","failed","unsupported","released")


def read(file):
    while True:
        line=file.readline(MAX_LINE+1)
        if not line:return
        if len(line)>MAX_LINE or not line.endswith(b"\n"):raise ValueError
        yield json.loads(line.decode("utf-8-sig"))


class PassiveReplay:
    """Simulate the return policy, never send anything or assume a launch.

    Evaluate each eligible pause independently. A log can contain a later,
    separate link after one has stopped. End-of-file never advances time.
    """
    def __init__(self):
        self.guard=Recovery(self.note,observe_only=True)
        self.stats=dict(windows=0,returned=0,expired=0,cancelled=0,waiting=0,last_ms=[],simulated=True)
        self.start=None
        self.mark=None

    def note(self,tag,**fields):
        if tag=="recovery_wait":
            self.start=self.stamp
            self.stats["windows"]+=1
            self.stats["waiting"]=1
        elif tag=="recovery_cancelled":
            key="expired" if fields.get("reason")=="not_returned" else "cancelled"
            self.stats[key]+=1
            self.stats["waiting"]=0
        elif tag=="returned":
            self.stats["returned"]+=1
            self.stats["last_ms"]=(self.stats["last_ms"]+[self.stamp-self.start])[-6:]
            self.stats["waiting"]=0
        else:raise ValueError("Unexpected simulated action")

    def add(self,row,stamp):
        self.stamp=stamp
        when=stamp/1000
        if self.guard.expired(when):self.guard=Recovery(self.note,observe_only=True)
        mark=row["phase"],row["seq"]
        if self.mark==mark:return
        self.mark=mark
        if self.guard.observe(row,when):self.guard=Recovery(self.note,observe_only=True)


def evaluate(rows,*,history=False,traffic=False,passive=False):
    if type(history) is not bool or type(traffic) is not bool or type(passive) is not bool:raise ValueError
    sim=PassiveReplay() if passive else None
    volumes=deque(maxlen=8)
    phases=0
    counter=health.Tracker()
    data={}
    runs=count=levels=0
    last=version=None
    for row in rows:
        if type(row) is not dict or count>=MAX_ROWS:raise ValueError
        stamp=row.get("monotonic_ms")
        v=row.get("v")
        release=row.get("build",v)
        if (not health.valid(v) or v not in (8,9,10) or not health.valid(release)
                or ("build" in row and (v,release) not in health.DISPLAY_BUILDS)
                or version not in (None,release)
                or not health.valid(stamp) or (last is not None and stamp<last)
                or row.get("event") not in health.EVENTS or row.get("light") not in LIGHT
                or any(not health.valid(row.get(k,0 if k=="gap" else None)) for k in FIELDS)):
            raise ValueError
        clean={name:row.get(name,0) for name in FIELDS}
        clean.update(event=row["event"],light=row["light"],v=v)
        if "build" in row:clean["build"]=release
        if "level" in row or "levelAge" in row:
            value,age=row.get("level"),row.get("levelAge")
            if ("build" not in row or not health.valid(value) or value>255
                    or not health.valid(age) or age>min(clean["ms"],45000)):raise ValueError
            clean.update(level=value,levelAge=age)
            levels+=1
        if clean["light"]=="failed" and incidents.numeric_code(row.get("code")):clean["code"]=row["code"]
        previous="run_ms" in data
        counter.note_ms(data,clean,stamp)
        if sim is not None:sim.add(clean,stamp)
        if traffic:
            if phases!=counter.traffic.phases:
                phases=counter.traffic.phases
                volumes.append({})
            volumes[-1].update(data["traffic"],last=clean["event"],ms=clean["ms"])
        if not previous and "run_ms" in data:runs+=1
        last,version=stamp,release
        count+=1
    if count<1:raise ValueError
    result=dict(receipts=count,runs=runs,longest_run_ms=data.get("max_run_ms"),
                hidden=data.get("hides",0))
    if data.get("failed_hides"):
        result.update(failed_hides=data["failed_hides"],failed_hide_ms=data.get("failed_hide_ms"))
    if version in (11,12,13,14,15):
        result.update(build=version,level_receipts=levels,
                      display_before_hide=data.get("display_before_hide"))
    if traffic:result.update(phases=phases,traffic=list(volumes))
    if history:
        result.update(incidents=incidents.view(data),missed_callbacks=data.get("missed_callbacks",0))
        waits=health.refresh_summary(data.get("refresh_waits"))
        if waits:result["refresh_waits"]=waits
    if sim is not None:result["passive"]=sim.stats
    return result


if __name__=="__main__":
    args=sys.argv[1:]
    if len(set(args))!=len(args) or set(args)-{"--history","--traffic","--passive"}:
        raise SystemExit("Optional: --history --traffic --passive")
    try:print(json.dumps(evaluate(read(sys.stdin.buffer),history="--history" in args,traffic="--traffic" in args,passive="--passive" in args)))
    except (OSError,RecursionError,ValueError,TypeError,OverflowError):
        print("INVALID_TELEMETRY",file=sys.stderr)
        raise SystemExit(1)
