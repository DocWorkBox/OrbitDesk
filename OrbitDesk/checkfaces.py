"""A foreground diagnostic through the normal one-way face selector.

This does not open a device or trigger voice. Count a transition only if the
link logged a send and the same display phase returned the requested state
with newer frames. Only aggregate counters, times and state indices leave RAM.
"""
import math
import threading

from .band.link import FACES
from .band.recovery import adjacent, HoldEvidence, held, RECEIPT_MAX_AGE

STEPS=len(FACES)
LIMIT=8
HOLD=1.8
ISSUES=("cancel","manual","voice","theme","disconnected","timeout","hide","exit","gap","lamp","stale")
IDLE={"stage":"idle","count":0}


def response_view(data):
    """Return aggregate delays only. Never keep the requested face in the report."""
    if type(data) is not dict:return None
    n,last,peak=(data.get(k) for k in ("count","recent_ms","max_ms"))
    if (all(type(i) is int for i in (n,last,peak)) and 0<n<2**53
            and 0<=last<=peak<=1000*LIMIT):
        return dict(count=n,recent_ms=last,max_ms=peak)
    return None


class ResponseTimes:
    """Measure link send to the very next matching state receipt.

    No wire identifier exists for a command. Use only changes away from
    the previous face, one send between adjacent healthy receipts. Do not
    infer frame visibility, trigger-to-display time or packet delivery rate.
    """
    def __init__(self):
        self.count=self.slowest=0
        self.reset()

    def reset(self):
        self.origin=self.pending=None

    def sent(self,face,now):
        prior=self.origin
        self.reset()
        if prior is None or face not in FACES:return
        row,when=prior
        if face!=row["state"] and 0<=now-when<RECEIPT_MAX_AGE:
            self.pending=(row,when,face,now)

    def note(self,data,row,now):
        pending=self.pending
        self.reset()
        if not held(row) or row.get("reason")!=0 or row.get("state") not in FACES:return
        self.origin=(row,now)
        if pending is None or row.get("event")!="state":return
        prev,prior,face,sent=pending
        if (row["state"]!=face or not 0<=now-sent<LIMIT
                or not adjacent(prev,row,int((now-prior)*1000))):return
        elapsed=round((now-sent)*1000)
        self.count+=1
        self.slowest=max(self.slowest,elapsed)
        data["responses"]=dict(count=self.count,recent_ms=elapsed,max_ms=self.slowest)


def number(n):
    return type(n) in (int,float) and 0<=n<1e12 and math.isfinite(n)


def view(item,active):
    if not isinstance(item,dict):return IDLE.copy()
    stage,count,delay=item.get("stage"),item.get("count"),item.get("max_ms")
    if (stage not in ("active","passed","stopped","failed")
            or type(count) is not int or not 0<=count<=STEPS
            or stage=="passed" and count!=STEPS
            or count and (type(delay) is not int or not 0<=delay<=1000*LIMIT)):
        return IDLE.copy()
    out={"stage":stage,"count":count}
    if count:out["max_ms"]=delay
    if stage=="active":
        if not active:
            out.update(stage="stopped",reason="disconnected")
        else:
            target=item.get("target")
            if type(target) is not int or not 0<=target<STEPS:return IDLE.copy()
            out["target"]=target
    if stage in ("failed","stopped"):
        reason=item.get("reason")
        if reason not in ISSUES:return IDLE.copy()
        out["reason"]=reason
    return out


class Cycle:
    def __init__(self,persist):
        self.write=persist
        self.lock=threading.Lock()
        self.active=False
        self.closed=False
        self.command=None
        self.previous=None
        self.evidence=HoldEvidence()
        self.count=0
        self.maximum=0

    def _status(self,stage,reason=None):
        doc=dict(stage=stage,count=self.count)
        if self.count:doc["max_ms"]=self.maximum
        if stage=="active":doc["target"]=self.target
        if reason:doc["reason"]=reason
        try:self.write(doc)
        except OSError:self.active=False  # No unobservable test and no link failure.

    def _end(self,reason):
        if self.active:
            self.active=False
            self._status("stopped" if reason in ("cancel","manual","voice","theme","disconnected")
                         else "passed" if reason is None else "failed",reason)

    def close(self):
        with self.lock:
            self.closed=True
            self._end("disconnected")

    def _next(self,now):
        self.started=now
        self.match=self.transmitted=None
        self._status("active")

    def _in_time(self,now):
        # A late but valid receipt still gets its full display time. A long
        # machine suspension must stop the operation, including during hold.
        origin=self.started if self.match is None else self.match
        return 0<=now-origin<LIMIT

    def select(self,regular,cmd,now,block=None):
        with self.lock:
            if self.closed:return regular
            # A fresh action is consumed exactly once, including when refused.
            start=(type(cmd) is dict and set(cmd)=={"check","at"} and cmd["check"]=="start"
                   and number(cmd["at"]))
            mark=cmd["at"] if start else None
            if start and self.command!=mark:
                self.command=mark
                if self.active:
                    self._end(block or "cancel")
                    return regular
                if not 0<=now-mark<4:return regular
                self.count=self.maximum=0
                if block:
                    self._status("stopped",block)
                    return regular
                if not self.previous or not 0<=now-self.previous[1]<20:
                    self._status("failed","stale")
                    return regular
                prior=self.previous[0]["state"]
                # Make the initial test different from both the last received
                # face and the one the ordinary feed would choose now.
                self.target=next(i for i,name in enumerate(FACES) if name not in (prior,regular))
                self.active=True
                self._next(now)
            if self.active:
                if block:self._end(block)
                elif not start:self._end("manual" if type(cmd) is dict and "state" in cmd else "cancel")
                elif not self._in_time(now):self._end("timeout")
                elif self.match is not None and now-self.match>=HOLD:
                    if self.count==STEPS:self._end(None)
                    else:
                        self.target=(self.target+1)%STEPS
                        self._next(now)
            return FACES[self.target] if self.active else regular

    def sent(self,name,now):
        with self.lock:
            if (self.active and name==FACES[self.target] and self.transmitted is None
                    and 0<=now-self.started<LIMIT):
                self.transmitted=now

    def observe(self,row,now):
        with self.lock:
            prior=self.previous
            self.previous=(row,now) if self.evidence.observe(row,now*1000) and row.get("state") in FACES else None
            if not self.active:return
            event=row.get("event")
            if event in ("hide","exit","gap"):
                self._end(event)
            elif not self.previous:self._end("lamp")
            elif not prior or not adjacent(prior[0],row,(now-prior[1])*1000):
                self._end("gap")
            elif not self._in_time(now):self._end("timeout")
            elif (self.match is None and self.transmitted is not None
                  and self.transmitted<=now and event=="state"
                  and row["state"]==FACES[self.target]
                  and row["frames"]>prior[0]["frames"]):
                self.count+=1
                self.maximum=max(self.maximum,round((now-self.transmitted)*1000))
                self.match=now
                self._status("active")
