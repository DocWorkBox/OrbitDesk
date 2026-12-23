"""Observe one fresh Dot voice trial. No input stream, device writes, or call controls."""
import argparse
import json
import os
from pathlib import Path
import time

TRIGGERS={"KEYWORD":"hits","KEY":"key_hits","TRAY":"tray_hits","PANEL":"panel_hits"}
COUNTERS=(*TRIGGERS.values(),"prepared","duplex","output_signal")
POINTS=("dial","capture","ui","duplex","signal","finish")
ENDS=frozenset("WEB_PAIR WEB_INPUT WEB_OUTPUT WEB_LABELS WEB_MULTIPLE WEB_ROUTE DIFFERENT_PAGE NO_DOT_CALL "
               "AMBIGUOUS IN_USE HOST_TIMEOUT STALE NOT_READY WEB_NOT_READY DIAL_REFUSED NO_CALL "
               "NO_DUPLEX MEDIA_LOST ROUTE_CONFLICT CALL_LIMIT METER_UNAVAILABLE OTHER_DEVICE "
               "ENDED STOPPED CANCELLED CLOSED".split())
STATES=ENDS|set(TRIGGERS)|set("DOCK_CHANGED DOCK_OFFLINE MIC_BUSY AUDIO_BUSY OTHER_INPUT OTHER_OUTPUT MANUAL CHECK_DEFAULT_OUTPUT "
              "NOT_BOUND LOCKED CONNECTING_DOT RECONNECTING LOCAL_KEYWORD PANEL_READY BUTTON_READY RETRY "
              "CHECK_REQUIRED SETTINGS_UNAVAILABLE STARTING OFF DIALING WAIT_FOR_USER_CALL MIC_ONLY LISTENING "
              "SPEAKING RELEASING NO_METER ROTATE".split())
ACTIVE=set("DIALING WAIT_FOR_USER_CALL MIC_ONLY LISTENING SPEAKING RELEASING".split())|set(TRIGGERS)
MAX_AGE=17


def fresh(row,now):
    return (type(row) is dict and type(row.get("at")) is int and 0<=now-row["at"]<MAX_AGE
            and all(type(row.get(k)) is int and 0<=row[k]<2**31 for k in COUNTERS))


def load_fresh(file,now):
    try:
        if file.is_symlink() or file.is_junction() or not file.is_file():return
        with file.open("rb") as handle:raw=handle.read(8193)
        if len(raw)>8192:return
        row=json.loads(raw.decode("utf8"))
        if fresh(row,now):return row
    except (ValueError,OSError,RecursionError):
        return


def ready(row,trigger):
    if row.get("web") is not True:return False
    phase=row.get("state")
    if trigger=="PANEL" and row.get("panel_only") is True:return phase=="PANEL_READY"
    if row.get("panel_only") is not False:return False
    if phase not in ("LOCAL_KEYWORD","BUTTON_READY"):return False
    if trigger=="KEYWORD":return phase=="LOCAL_KEYWORD"
    if trigger=="KEY":return row.get("key_status")=="READY" and row.get("key_action")=="call"
    return True


def timing(row,delta,prior,elapsed):
    raw=row.get("attempt")
    if type(raw) is not dict:return
    points={k:raw[k] for k in POINTS if k in raw}
    if any(type(t) is not int or not 0<=t<=min(960000,elapsed) for t in points.values()):return
    if any(points.get(k)!=v for k,v in prior.items()):return
    for a,b in (("dial","capture"),("dial","ui"),("capture","duplex"),("duplex","signal")):
        if b in points and (a not in points or points[a]>points[b]):return
    if "dial" in points and delta["prepared"]!=1:return
    if ("duplex" in points)!=bool(delta["duplex"]) or ("signal" in points)!=bool(delta["output_signal"]):return
    if ("finish" in points)!=("result" in raw):return
    if "finish" in points:
        if type(raw["result"]) is not str or raw["result"] not in ENDS:return
        if points["finish"]!=max(points.values()):return
    if row.get("call_ui_and_audio") is True and not {"ui","signal"}<=points.keys():return
    return points,raw.get("result")


class Trial:
    def __init__(self,trigger):
        if trigger not in TRIGGERS:raise ValueError("Unknown trigger")
        self.trigger=trigger
        self.baseline=None
        self.last=self.t0=None
        self.step="WAIT"
        self.times={}
        self.reason=None
        self.signal=False
        self.done=False
        self.phase="UNAVAILABLE"
        self.seen=False
        self.panel=None

    def verdict(self):
        return dict(trigger=self.trigger,step=self.step,station=self.phase,timing_ms=dict(self.times),
                    signal_confirmed=self.signal,clean_end=self.step=="COMPLETE",result=self.reason)

    def end(self,step):
        self.step=step
        self.done=True
        if step=="INVALIDATED":
            self.signal=False
            self.times={}
            self.reason=None
        return self.verdict()

    def timeout(self):
        if self.done:return self.verdict()
        if self.signal:return self.end("OPEN_AT_CUTOFF")
        if self.seen:return self.end("NO_PROOF")
        return self.end("NOT_READY" if self.baseline is None else "NO_TRIGGER")

    def feed(self,row,now):
        if self.done:return self.verdict()
        if self.last is not None and (now-self.last>=MAX_AGE or now<self.last):
            return self.end("INVALIDATED")
        if not fresh(row,now):return self.verdict()
        phase=row.get("state")
        self.phase=phase if type(phase) is str and phase in STATES else "UNKNOWN"
        current={k:row[k] for k in COUNTERS}
        if self.baseline is None:
            if ready(row,self.trigger):
                self.step="READY"
                self.baseline=current
                self.last=self.t0=row["at"]
                self.panel=row["panel_only"]
            return self.verdict()
        if row["at"]<self.last or row.get("panel_only") is not self.panel or row.get("web") is not True:
            return self.end("INVALIDATED")
        self.last=row["at"]
        delta={k:v-self.baseline[k] for k,v in current.items()}
        if not any(delta.values()) and not self.seen:
            if not ready(row,self.trigger):return self.end("INVALIDATED")
            return self.verdict()
        if (any(v not in (0,1) for v in delta.values()) or
            any(delta[k]!=int(s==self.trigger) for s,k in TRIGGERS.items()) or
            row.get("last_trigger")!=self.trigger):
            return self.end("INVALIDATED")
        self.seen=True
        valid=timing(row,delta,self.times,(self.last-self.t0+1)*1000)
        if valid is None:return self.end("INVALIDATED")
        self.times,self.reason=valid
        if self.signal and row.get("call_ui_and_audio") is not True:return self.end("INVALIDATED")
        self.signal=row.get("call_ui_and_audio") is True and {"dial","capture","ui","duplex","signal"}<=self.times.keys()
        if self.reason:
            if not self.signal:return self.end("NO_PROOF")
            return self.end("COMPLETE" if self.reason in ("ENDED","STOPPED") else "INTERRUPTED")
        if self.phase not in ACTIVE:return self.end("INVALIDATED")
        self.step=("SIGNAL" if self.signal else "DUPLEX" if "duplex" in self.times else
                   "CAPTURE" if "capture" in self.times else "DIAL" if "dial" in self.times else "TRIGGER")
        return self.verdict()


def run(file,seconds,trigger):
    trial=Trial(trigger)
    until=time.monotonic()+seconds
    last=None
    while not trial.done and time.monotonic()<until:
        now=int(time.time())
        current=trial.feed(load_fresh(file,now),now)
        if current!=last:
            print(json.dumps(current,separators=(",",":")),flush=True)
            last=current
        if not trial.done:time.sleep(.25 if trial.seen or trial.baseline else .9)
    if not trial.done:print(json.dumps(trial.timeout(),separators=(",",":")),flush=True)
    return 0 if trial.step=="COMPLETE" else 2


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--seconds",type=int,default=180)
    cli.add_argument("--trigger",type=str.upper,choices=tuple(TRIGGERS),default="KEYWORD")
    opts=cli.parse_args()
    if not 1<=opts.seconds<=1800:cli.error("Duration must be between 1 and 1800 seconds")
    if os.name!="nt" or not os.environ.get("LOCALAPPDATA"):cli.error("Windows profile required")
    file=Path(os.environ["LOCALAPPDATA"])/"OrbitDesk"/"standby-state"/"status.json"
    raise SystemExit(run(file,opts.seconds,opts.trigger))
