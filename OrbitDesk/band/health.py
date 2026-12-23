"""Observe live receipts without persisting the selected face, peer, or raw traffic."""
from __future__ import annotations

from collections import deque
from .recovery import HoldEvidence, adjacent, failed_step, RECEIPT_MAX_AGE
from . import DISPLAY_BUILDS, power, incidents

LIMIT=RECEIPT_MAX_AGE*1000
EVENTS=("show","light","state","beat","resume","gap","hide","exit")
ENDS=("exit","hide","cooldown","stale","input_closed","hidden_again","no_new_frames","error","lost_process","not_returned","not_installed")


def valid(n):
    return type(n) is int and 0<=n<=2**53-1


def refresh_summary(data):
    """A past wait, no live-state or screen-visibility claim."""
    if type(data) is not dict:return None
    count,settle,after=(data.get(k) for k in ("count","settle_ms","next_ms"))
    if (valid(count) and count>0 and valid(settle) and settle<2500 and valid(after) and after<LIMIT):
        return dict(count=count,settle_ms=settle,next_ms=after)
    return None


class RefreshWatch:
    """Use four consecutive receipts. A missed callback has its own counter."""
    def __init__(self):
        self.window=deque(maxlen=4)

    def note(self,d,row,stamp):
        if (row.get("event") not in ("light","beat","state")
                or row.get("light") not in ("held","pending")
                or (row.get("v"),row.get("build")) not in ((8,None),(9,None),(10,None),*DISPLAY_BUILDS)
                or not valid(stamp) or any(not valid(row.get(k)) for k in
                ("seq","phase","ms","frames","ok","fail","reason","pending"))
                or not valid(row.get("gap",0)) or not row["ok"] or not row["frames"]
                or not row["phase"] or row["reason"] not in (0,1,4,5,6) or row["pending"]):
            self.window.clear()
            return
        # After returning to the foreground, reason still describes the last
        # page transition. It must remain constant here. This is read-only and
        # has no effect on the separate, stricter auto-reopen policy.
        signature=(row["v"],row.get("build"),row["phase"],row["reason"],row["fail"],row.get("gap",0))
        if self.window:
            prev=self.window[-1]
            if (signature!=prev["signature"] or row["seq"]!=prev["seq"]+1
                    or not 0<=stamp-prev["stamp"]<LIMIT or not 0<=row["ms"]-prev["ms"]<LIMIT
                    or row["ok"]<prev["ok"] or row["frames"]<prev["frames"]):
                self.window.clear()
        self.window.append(dict(stamp=stamp,signature=signature,
            **{k:row[k] for k in ("event","light","seq","ms","ok","frames")}))
        if len(self.window)<4:return
        a,b,c,e=self.window
        if (a["light"]!="held" or b["event"]!="light" or b["light"]!="pending"
                or c["event"]!="light" or c["light"]!="held" or c["ok"]!=b["ok"]+1
                or e["light"]!="held" or e["frames"]<=c["frames"]):return
        settle=c["ms"]-b["ms"]
        if settle>=2500:return
        prior=refresh_summary(d.get("refresh_waits"))
        d["refresh_waits"]=dict(count=prior["count"]+1 if prior else 1,
                                  settle_ms=settle,next_ms=e["ms"]-c["ms"])


def selected_counts(sample,keys):
    """Projection used for diagnostics. No face names or untrusted payloads."""
    if type(sample) is dict and all(valid(sample.get(k)) for k in keys):
        return {k:sample[k] for k in keys}
    return None


VOLUME=("states","beats","missing","first")


class ReceiptTraffic:
    """Message volume within the observed part of one foreground phase.

    This is independent of frame progression and power callbacks. The first
    recorded sequence may arrive late. Never fill unobserved early counters.
    """
    def __init__(self):
        self.previous=None
        self.phases=0

    def note(self,d,row):
        evt=row.get("event")
        values=tuple(row.get(k) for k in ("phase","seq","ms"))
        if evt not in EVENTS or not all(map(valid,values)):return
        phase,seq,stamp=values
        prev=self.previous
        if values==prev:return
        report=selected_counts(d.get("traffic"),VOLUME)
        if (not report or not prev or phase!=prev[0] or seq<=prev[1] or stamp<prev[2]):
            self.phases+=1
            report=dict(states=0,beats=0,missing=0,first=seq)
        else:
            report["missing"]+=seq-prev[1]-1
        self.previous=values
        if evt=="state":report["states"]+=1
        if evt=="beat":report["beats"]+=1
        if evt=="hide":d["hide_traffic"]=dict(report)
        d["traffic"]=report


class Tracker:
    """Use two reports in a single foreground phase to establish advancing frames."""
    def __init__(self):
        self.previous=self.lamp=None
        self.evidence=HoldEvidence()
        self.events=incidents.Trail()
        self.waits=RefreshWatch()
        self.traffic=ReceiptTraffic()
        self.start=self.progress=None

    def requested(self,d,now):
        self.events.requested(d,int(now*1000))

    def power(self,d,row,now):
        sample=power.reading(row)
        if sample and d.get("route")=="direct":
            d.update(power=sample,power_ms=int(now*1000))

    def note(self,d,row,now):
        self.note_ms(d,row,int(now*1000))

    def note_ms(self,d,row,stamp):
        self.traffic.note(d,row)
        self.waits.note(d,row,stamp)
        prev=self.previous
        then=d.get("heard_ms")
        if not valid(then):d["first_ms"]=stamp
        d.update(heard_ms=stamp,last_event=row["event"])
        # Optional configured brightness. No refresh from this field alone.
        level,elapsed=row.get("level"),row.get("levelAge")
        d.pop("display_level",None)
        d.pop("display_ms",None)
        reading=(valid(level) and level<=255 and valid(elapsed) and elapsed<=min(45000,row["ms"])
                 and (row.get("v"),row.get("build")) in DISPLAY_BUILDS)
        if reading and stamp>=elapsed and row["event"] not in ("hide","exit"):
            d.update(display_level=level,display_ms=stamp-elapsed)
        lamp,self.lamp=self.lamp,None
        if prev and valid(then) and failed_step(prev,row,stamp-then,True):
            self.lamp=row
        if row["event"]=="hide":
            d["hides"]=d.get("hides",0)+1
            d.pop("failed_hide_ms",None)
            if lamp and valid(then) and failed_step(lamp,row,stamp-then,False):
                d["failed_hides"]=d.get("failed_hides",0)+1
                d["failed_hide_ms"]=row["ms"]-lamp["ms"]
            d.pop("display_before_hide",None)
            if reading:d["display_before_hide"]=dict(value=level,seconds=elapsed//1000)
            d.pop("before_hide",None)
            at=d.get("power_ms")
            sample=power.reading(d.get("power"))
            if d.get("route")=="direct" and sample and valid(at) and 0<=stamp-at<=power.MAX_AGE*1000:
                d["before_hide"]=dict(sample,seconds=(stamp-at)//1000)
        if row["event"]=="gap":
            d["gaps"]=d.get("gaps",0)+1
            d["max_gap_ms"]=max(row["gap"],d.get("max_gap_ms",0))
        current=self.evidence.observe(row,stamp)
        continuous=(prev is not None and current and valid(then) and adjacent(prev,row,stamp-then)
                    and self.progress is not None and 0<=stamp-self.progress[0]<LIMIT
                    and 0<=row["ms"]-self.progress[1]<LIMIT)
        if not continuous:
            d.pop("growth_ms",None)
            d.pop("run_ms",None)
            self.start=self.progress=(stamp,row["ms"]) if current else None
        elif row["frames"]>prev["frames"]:
            # Count only up to observed growth. Neither a fresh heartbeat nor
            # the passing of wall time extends a stalled animation.
            self.progress=stamp,row["ms"]
            elapsed=min(stamp-self.start[0],row["ms"]-self.start[1])
            d.update(growth_ms=stamp,run_ms=elapsed,max_run_ms=max(elapsed,d.get("max_run_ms",0)))
        self.events.note(d,row,stamp,prev,continuous and row["frames"]>prev["frames"],lamp)
        self.previous=row if current else None


def view(d,running,now):
    """A stored summary is never evidence of a currently illuminated display."""
    first,last,growth=(d.get(k) for k in ("first_ms","heard_ms","growth_ms"))
    stamp=int(now*1000)
    span=(last-first)//1000 if valid(last) and valid(first) and first<=last else 0
    age=stamp-last if running and valid(last) and last<=stamp else None
    fresh=age is not None and age<LIMIT
    advanced=fresh and valid(growth) and growth<=last and stamp-growth<LIMIT
    maximum=d.get("max_run_ms")
    best=maximum//1000 if valid(maximum) and valid(last) and valid(first) and maximum<=last-first else None
    run=d.get("run_ms")
    current=(run//1000 if advanced and best is not None and valid(run) and run<=maximum
             and run<=growth-first else None)
    counters={key:d.get(key) if valid(d.get(key)) else 0 for key in
              ("hides","gaps","max_gap_ms","recoveries","reopen_attempts","missed_callbacks")}
    failures,delay=d.get("failed_hides"),d.get("failed_hide_ms")
    if not valid(failures) or failures>counters["hides"]:failures=0
    if not failures or not valid(delay) or delay>1000:delay=None
    counters.update(failed_hides=failures,failed_hide_ms=delay)
    level=level_age=before_level=None
    at,value=d.get("display_ms"),d.get("display_level")
    if running and valid(at) and valid(value) and value<=255 and 0<=stamp-at<=45000:
        level,level_age=value,(stamp-at)//1000
    stored=d.get("display_before_hide")
    if (type(stored) is dict and valid(stored.get("value")) and stored["value"]<=255
            and valid(stored.get("seconds")) and stored["seconds"]<=45):
        before_level=dict(value=stored["value"],seconds=stored["seconds"])
    sample=age_power=before=None
    if d.get("route")=="direct":
        at=d.get("power_ms")
        sample=power.reading(d.get("power")) if valid(at) else None
        if sample and running and at<=stamp:age_power=(stamp-at)//1000
        snapshot=d.get("before_hide")
        normalized=power.reading(snapshot)
        if normalized and valid(snapshot.get("seconds")) and snapshot["seconds"]<=power.MAX_AGE:
            before=dict(normalized,seconds=snapshot["seconds"])
    return dict(fresh=fresh,advancing=advanced,observed_sec=span,incidents=incidents.view(d),
                longest_run_sec=best,frame_run_sec=current,
                traffic=selected_counts(d.get("traffic"),VOLUME),
                hide_traffic=selected_counts(d.get("hide_traffic"),VOLUME) if counters["hides"] else None,
                work_changes=selected_counts(d.get("work_changes"),("raw","shown")),
                refresh_waits=refresh_summary(d.get("refresh_waits")),
                display_level=level,display_age=level_age,display_before_hide=before_level,
                power=sample,power_age=age_power,before_hide=before,
                receipt_age=None if age is None else age//1000,
                last_event=d.get("last_event") if d.get("last_event") in EVENTS else None,
                end=d.get("end") if d.get("end") in ENDS else None,**counters)
