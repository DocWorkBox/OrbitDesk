"""Bounded native Windows event queries. Never accept query text from a client."""
import ctypes as c
import os
import re
import time
from datetime import datetime
from xml.etree import ElementTree as ET

AUDIO_MAX=512
BT_MAX=64
NS='{http://schemas.microsoft.com/win/2004/08/events/event}'
BT_QUERY="*[System[Provider[@Name='BTHUSB'] and EventID=16 and TimeCreated[timediff(@SystemTime) <= 900000]]]"
AUDIO="Microsoft-Windows-Audio/Operational"
PNP="Microsoft-Windows-Kernel-PnP/Device Management"


def auth_records():
    return _read("System",BT_QUERY,BT_MAX)


def labels(suffix):
    if type(suffix) is not str or not re.fullmatch(r"[A-F0-9]{4}",suffix):raise ValueError("Invalid selection")
    name="小米手环多功能桌搭"+suffix
    return tuple(name+end for end in (""," Hands-Free"," Stereo"," Hands-Free AG Audio"," 免提"," HandsFree"))


def dock_records(suffix):
    names=" or ".join("Data[@Name='DeviceName']='"+n+"'" for n in labels(suffix))
    q=("*[System[Provider[@Name='Microsoft-Windows-Audio'] and EventID=65 "
       "and TimeCreated[timediff(@SystemTime) <= 86400000]] and EventData["+names+"]]")
    return _read(AUDIO,q,AUDIO_MAX)


def usb_removal(device,now):
    """Most recent surprise removal of one known composite node. No broad query."""
    if (type(device) is not str or not re.fullmatch(
            r"USB\\VID_3654&PID_4655\\[A-Za-z0-9_&.-]{1,128}",device,re.ASCII)):return None
    provider="Microsoft-Windows-Kernel-PnP"
    q=("*[System[Provider[@Name='"+provider+"'] and EventID=1010 "
       "and TimeCreated[timediff(@SystemTime) <= 86400000]] and "
       "EventData[Data[@Name='DeviceInstanceId']='"+device+"']]")
    try:
        items=_read(PNP,q,1)
        if not items:return None
        text=items[0]  # Reverse order from EvtQuery.
        if type(text) is not str or len(text)>16384 or "<!" in text:return None
        root=ET.fromstring(text)
        sys=root.find(NS+"System")
        if (root.tag!=NS+"Event" or sys.findtext(NS+"EventID")!="1010" or
                sys.findtext(NS+"Channel")!=PNP or sys.find(NS+"Provider").get("Name")!=provider):
            return None
        values=[x.text for x in root.find(NS+"EventData").findall(NS+"Data")
                if x.get("Name")=="DeviceInstanceId"]
        if values!=[device]:return None
        stamp=datetime.fromisoformat(sys.find(NS+"TimeCreated").attrib["SystemTime"])
        if stamp.tzinfo is None:return None
        seconds=stamp.timestamp()
        if 0<=now-seconds<=86400:return seconds
    except (OSError,ValueError,KeyError,OverflowError,AttributeError,ET.ParseError):
        return None


def _read(channel,expression,limit):
    if os.name!='nt':raise OSError('Unavailable')
    api=c.WinDLL('wevtapi.dll',use_last_error=True,winmode=0x800)
    handle=c.c_void_p
    u32=c.c_uint32
    ptr=c.POINTER(u32)
    query=api.EvtQuery
    query.argtypes=(handle,c.c_wchar_p,c.c_wchar_p,u32)
    query.restype=handle
    more=api.EvtNext
    more.argtypes=(handle,u32,c.POINTER(handle),u32,u32,ptr)
    more.restype=c.c_int
    render=api.EvtRender
    render.argtypes=(handle,handle,u32,u32,c.c_void_p,ptr,ptr)
    render.restype=c.c_int
    close=api.EvtClose
    close.argtypes=(handle,)
    close.restype=c.c_int
    search=query(None,channel,expression,0x201)  # ChannelPath | ReverseDirection
    if not search:raise OSError('Unavailable')
    recent=[]
    try:
        buf=c.create_unicode_buffer(16384)
        item=handle()
        count=u32()
        size=u32()
        properties=u32()
        until=time.monotonic()+3
        for _ in range(limit+1):
            if time.monotonic()>until:raise OSError("Event query timed out")
            if not more(search,1,c.byref(item),250,0,c.byref(count)):
                if c.get_last_error()==259:break  # ERROR_NO_MORE_ITEMS
                raise OSError('Incomplete')
            try:
                if count.value!=1 or not item.value:raise OSError('Unexpected event')
                if not render(None,item,1,c.sizeof(buf),buf,c.byref(size),c.byref(properties)):
                    recent.append(None)
                else:recent.append(buf.value)
            finally:
                if item.value:close(item)
                item.value=None
        return recent
    finally:close(search)
