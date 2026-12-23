"""On demand only. Summarize paired audio-port outages for the selected desk.

Events are operating system observations, never physical power evidence. No
message, endpoint ID, label or absolute time is returned, logged or persisted.
"""
from datetime import datetime,timezone
from itertools import islice
from xml.etree import ElementTree as ET
from . import winlog,usbview

MAX=winlog.AUDIO_MAX
NS=winlog.NS
STABLE_US=2_000_000
TOGETHER_US=2_000_000


def unavailable():
    return dict(result="unavailable",count=0,episodes=[],limited=True)


def parse(xml,labels,now):
    if type(xml) is not str or len(xml)>16384 or "<!" in xml:raise ValueError
    root=ET.fromstring(xml)
    sys=root.find(NS+"System")
    if root.tag!=NS+"Event" or sys is None:raise ValueError
    if (sys.findtext(NS+"EventID")!="65" or sys.findtext(NS+"Channel")!=winlog.AUDIO or
            sys.find(NS+"Provider").get("Name")!="Microsoft-Windows-Audio"):return
    data={}
    for d in root.find(NS+"EventData").findall(NS+"Data"):
        name=d.get("Name")
        if not name or name in data:raise ValueError
        data[name]=d.text
    if not data.get("DeviceName"):raise ValueError
    if data["DeviceName"] not in labels:return
    rid=int(sys.findtext(NS+"EventRecordID"))
    stamp=datetime.fromisoformat(sys.find(NS+"TimeCreated").attrib["SystemTime"])
    if stamp.tzinfo is None or not 0<rid<2**64:raise ValueError
    # Subtract event times at full datetime precision. Rounding each
    # age before differencing made a repeated query move both the result
    # and the boundary decisions by up to a millisecond.
    delta=now-stamp
    age_us=(delta.days*86400+delta.seconds)*1_000_000+delta.microseconds
    if not 0<=age_us<=86_400_000_000:return
    flow=data["flow"]
    state=data["NewState"]
    key=data["DeviceId"]
    if flow not in ("0","1") or state not in ("1","2","4","8") or not key or len(key)>512:raise ValueError
    if flow=="1" and data["DeviceName"].endswith(" Stereo"):raise ValueError
    return rid,(-age_us,int(flow),key,int(state))


def reduce(rows,suffix,now,*,include_usb=False):
    labels=winlog.labels(suffix)
    records={}
    capped=False
    for index,xml in enumerate(islice(rows,MAX+1)):
        if index==MAX:
            capped=True
            break
        try:
            item=parse(xml,labels,now)
        except (TypeError,ValueError,KeyError,AttributeError,OverflowError,ET.ParseError):
            return unavailable()
        if item is None:continue
        number,row=item
        if number in records and records[number]!=row:return unavailable()
        records[number]=row
    # Never join events across a backwards clock jump.
    timeline=[records[k] for k in sorted(records)]
    if any(a[0]>b[0] for a,b in zip(timeline,timeline[1:])):return unavailable()
    live=[set(),set()]
    since=None
    first={}
    before_s=None
    history=[]
    armed=False
    previous=None
    def settle(now_us):
        nonlocal armed,previous
        if since is None or now_us-since<STABLE_US:return
        if previous is not None:
            history[-1]["back_ms"]=(since-previous+500)//1000
            previous=None
        armed=True
    for t,flow,endpoint,state in timeline:
        settle(t)
        if first and t-min(first.values())>TOGETHER_US:
            armed=False
            first.clear()
        if state in (2,4):
            # Disabled/removed endpoints do not prove a Bluetooth outage.
            live=[set(),set()]
            first.clear()
            armed=False
            since=previous=None
            continue
        if state==1:
            if endpoint not in live[flow]:
                live[flow].add(endpoint)
                if first:
                    first.clear()
                    armed=False
                    since=None
                if all(live) and since is None:since=t
            continue
        if endpoint not in live[flow]:continue
        if armed and not first:
            # Stop the clock at the first disappearing port. A remaining
            # hands-free endpoint must not extend the pre-drop interval.
            if since is None:return unavailable()
            before_s=(t-since)//1_000_000
        live[flow].remove(endpoint)
        if not all(live):since=None
        if not armed:continue
        first.setdefault(flow,t)
        if not any(live):
            if len(first)==2:
                history.append(dict(age_s=(-t)//1_000_000,spread_ms=(t-min(first.values())+500)//1000,
                    first="same" if first[0]==first[1] else "mic" if first[1]<first[0] else "speaker",
                    before_s=before_s,back_ms=None))
                previous=last_loss=t
            first.clear()
            armed=False
    settle(0)
    if capped and not history:return unavailable()
    if not history and not capped and timeline:
        # Windows can discard the initial DeviceStateActive rows while keeping
        # the disconnect burst. Report these observations independently; never
        # turn them into a timed outage or a claim about physical power.
        first_ports={}
        last_port=None
        for stamp,flow,_,state in timeline:
            if state!=8 or stamp-timeline[0][0]>TOGETHER_US:break
            first_ports.setdefault(flow,stamp)
            last_port=stamp
        if (len(first_ports)==2 and -last_port>=STABLE_US
                and not any(row[3] in (2,4) or (row[3]==1 and row[0]-last_port<STABLE_US) for row in timeline)):
            audio=dict(age_s=(-last_port)//1_000_000,
                       spread_ms=(last_port-timeline[0][0]+500)//1000,
                       first="same" if first_ports[0]==first_ports[1] else
                             "mic" if first_ports[1]<first_ports[0] else "speaker")
            if include_usb:
                offset=removal_offset(dict(audio,back_ms=None),now,loss_us=last_port)
                if offset is not None and not any(
                    t>=last_port and state==1 and t-last_port<=(offset+2)*1_000_000
                    for t,_,_,state in timeline):audio["usb_offset_s"]=offset
            return dict(result="partial",limited=False,count=0,episodes=[],ports=audio)
    if include_usb and history and not capped:
        offset=removal_offset(history[-1],now,loss_us=last_loss)
        if offset is not None:history[-1]["usb_offset_s"]=offset
    return dict(result="found" if history else "none",limited=capped,count=len(history),
                episodes=history[-3:][::-1])


def removal_offset(episode,now,*,loss_us=None):
    """Relative wall time only. The USB device may not be the paired speaker."""
    epoch=now.timestamp()
    removed=usbview.last_removal(epoch)
    if removed is None:return None
    # Use the exact event delta so a query just before or after a wall-clock
    # second boundary cannot move the relative time.
    offset=round(removed-epoch-(loss_us/1000000 if loss_us is not None else -episode["age_s"]))
    if abs(offset)>600:return None
    back=episode["back_ms"]
    if back is not None and (offset+2)*1000>=back:return None
    return offset


def inspect(suffix):
    try:
        rows=winlog.dock_records(suffix)
        now=datetime.now(timezone.utc)
        return reduce(rows,suffix,now,include_usb=True)
    except (OSError,ValueError,AttributeError,OverflowError):
        return unavailable()
