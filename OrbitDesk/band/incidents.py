"""A bounded chronology derived from validated lamp and frame receipts only.

Times in the exported list are relative to the first receipt or incident.
Never persist absolute timestamps, device identifiers, requested faces, raw
packets or a text error. Nothing here can request a reconnect or reopen.
"""
MAX_RECORDS=6
KINDS=("hide","gap","timeout","exit")


def number(value):
    return type(value) is int and 0<=value<2**53


def numeric_code(value):
    return type(value) is int and -999999<=value<=999999


def view(data):
    events=data.get("incidents")
    first,last=data.get("first_ms"),data.get("heard_ms")
    if type(events) is not list or not number(first) or not number(last) or last<first:return []
    out=[]
    for item in events[-MAX_RECORDS:]:
        if type(item) is not dict:continue
        kind,start,phase=item.get("kind"),item.get("offset_ms"),item.get("phase_ms")
        if (kind not in KINDS or not number(start) or not number(phase)
                or start>last-first or (out and start<out[-1]["offset_ms"])):continue
        clean=dict(kind=kind,offset_ms=start,phase_ms=phase)
        gap,delay,code=item.get("gap_ms"),item.get("failed_ms"),item.get("code")
        if kind=="gap" and number(gap):clean["gap_ms"]=gap
        if kind=="hide":
            if number(delay) and delay<=1000:
                clean["failed_ms"]=delay
                if numeric_code(code):clean["code"]=code
            # A launch dispatch can be the final action before a lost link.
            request=item.get("request_ms")
            if number(request) and 15000<=request<=120000:clean["request_ms"]=request
        frames=item.get("new_frames_ms")
        if (kind!="exit" and number(frames) and frames<=last-first-start
                and frames>=clean.get("request_ms",0)):
            clean["new_frames_ms"]=frames
        out.append(clean)
    return out


class Trail:
    def __init__(self):
        self.open=None
        self.previous=None

    def requested(self,data,stamp):
        if self.open is None:return
        start,base=self.open
        if (base["event"]=="hide" and 15000<=stamp-start<=120000
                and data.get("incidents") and data["incidents"][-1].get("kind")=="hide"):
            data["incidents"][-1].setdefault("request_ms",stamp-start)

    def note(self,data,row,stamp,prior,grew,lamp):
        last=self.previous
        self.previous=row
        event=row["event"]
        same=(last is not None and last["phase"]==row["phase"] and last["seq"]<row["seq"]
              and last["ms"]<=row["ms"] and row.get("v")==last.get("v")
              and row.get("build")==last.get("build"))
        increment=row["pending"]-last["pending"] if same else 0
        if increment>0:
            data["missed_callbacks"]=data.get("missed_callbacks",0)+increment
        kind=event if event in ("hide","exit","gap") else "timeout" if increment>0 else None
        if kind is not None:
            record=dict(kind=kind,offset_ms=stamp-data["first_ms"],phase_ms=row["ms"])
            if kind=="gap":record["gap_ms"]=row["gap"]
            if kind=="hide" and lamp and number(data.get("failed_hide_ms")):
                record["failed_ms"]=data["failed_hide_ms"]
                if numeric_code(lamp.get("code")):record["code"]=lamp["code"]
            data["incidents"]=(data.get("incidents",[])+[record])[-MAX_RECORDS:]
            self.open=None if kind=="exit" else (stamp,row)
            return
        if not grew or self.open is None or not prior:return
        start,base=self.open
        if stamp<start or any(base.get(k)!=row.get(k) for k in ("v","build")):return
        if base["event"]=="hide":
            # Old-phase frames delayed in transit cannot prove a new page.
            if (base["phase"]==prior["phase"] and not
                    (prior["seq"]<base["seq"] and prior["ms"]<base["ms"])):return
        data["incidents"][-1]["new_frames_ms"]=stamp-start
        self.open=None
