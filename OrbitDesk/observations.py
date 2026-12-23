"""Local read-only view of the two independent connections.

Public values are constructed from a fixed schema. Never return a worker
response, address, conversation, account, identifier, token or log line.
No radio discovery, device writes, wake-ups, audio capture or pairing.
"""
from __future__ import annotations

from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import socket
import threading
import time
from OrbitDesk import receipts

HOST = "127.0.0.1"
PORT = 17849
DEVICE_PATHS = ("/devices", "/v1/devices")
MAX_POWER_AGE = 210  # band.power.MAX_AGE
CACHE_SECONDS = 5
API_LINKS = {"devices": "/devices", **receipts.PATHS}


def utc(t):
    return datetime.fromtimestamp(t,timezone.utc).isoformat(timespec="milliseconds").replace("+00:00","Z")


def obj(d):
    return d if type(d) is dict else {}


def percent(value):
    return type(value) is int and 0 <= value <= 100


def _record(name,source,at,connection,error):
    row=dict(name=name,connected=connection,battery_percent=None,charging=None,charge_state=None,
             source=source,updated_at=at if source else None,
             battery_source=None,battery_updated_at=None,reasons={})
    if connection is None:
        row["reasons"]["connected"]=error or "未取得有效的连接记录"
    return row


def _missing(row,reason):
    row["reasons"].update(battery_percent=reason,charging=reason,charge_state=reason)
    return row


def _dock(d,at):
    suffix=d.get("suffix")
    selected=type(suffix) is str and re.fullmatch("[0-9A-F]{4}",suffix)
    connected=None
    reason="星眸暂时未返回设备状态" if not d else "尚未选择桌搭"
    audio=(d.get("mic"),d.get("speaker"))
    if selected:
        if d.get("online") is True and audio==("ready","ready"):
            connected=True
        elif d.get("online") is False and audio==("missing","missing"):
            connected=False
        elif "multiple" in audio:
            reason="有多个音频端点，无法唯一确认桌搭"
        elif "ready" in audio:
            reason="只有部分音频端点可用，无法确认双向连接"
        else:
            reason="Windows 音频端点状态不可用"
    row=_record("多功能桌搭"+(" "+suffix if selected else ""),
                "windows_audio_endpoints" if selected else None,at,connected,reason)
    row["mic_ready"]=d.get("mic")=="ready" if selected and d.get("mic") in ("ready","missing") else None
    row["speaker_ready"]=d.get("speaker")=="ready" if selected and d.get("speaker") in ("ready","missing") else None
    if connected is None:return _missing(row,reason)
    if not connected:return _missing(row,"桌搭未连接，未使用历史电量")
    no_charge="Windows 蓝牙免提服务未提供充电状态，USB 在线不能证明正在充电"
    row["reasons"].update(charging=no_charge,charge_state=no_charge)
    if percent(d.get("battery")):
        row.update(battery_percent=d["battery"],battery_source="windows_hfp",battery_updated_at=at,
                   battery_note="时间为电脑读取 Windows 属性的时间。系统可能缓存电量，硬件上报时间未知。")
    else:
        row["reasons"]["battery_percent"]="未取得唯一有效的 Windows 蓝牙免提电量，设备或驱动可能未上报"
    return row


def _band(d,now):
    at=utc(now)
    link=obj(d.get("link"))
    direct=(link.get("running") is True and link.get("route")=="direct"
            and link.get("state") in ("LINKED","SENT","ACK","RECOVERING"))
    devs=d.get("devices")
    reason="星眸暂时未返回设备状态"
    source=connected=model=None
    if direct:
        source,connected="orbit_direct",True
    elif d.get("error"):
        reason="Windows 蓝牙状态不可用"
    elif type(devs) is list:
        source="windows_bluetooth"
        if not devs:
            reason="Windows 未发现可确认的目标手环"
        elif len(devs)!=1:
            reason="有多个候选手环，无法唯一确认当前目标"
        else:
            device=obj(devs[0])
            model=device.get("model_confirmed") is True
            if type(device.get("connected")) is bool:connected=device["connected"]
            else:reason="缺少手环连接记录"
    row=_record("小米手环 9 NFC",source,at,connected,reason)
    row["direct_connected"]=direct if link else None
    row["model_confirmed"]=model
    if model is False:row["model_note"]="Windows 仅识别到手环 9 系列，NFC 版本尚未单独核实"
    if connected is None:return _missing(row,reason)
    if not connected:return _missing(row,"手环未连接，未使用历史电量")
    if not direct:return _missing(row,"Windows 有连接记录，星眸尚未直连，当前通道没有手环电量回报")
    power=obj(link.get("power"))
    age=link.get("power_age")
    if link.get("fresh") is not True or (type(age) is int and age>MAX_POWER_AGE):
        return _missing(row,"手环回执或电量样本已过期，未使用旧读数")
    state=power.get("charge")
    if (not percent(power.get("percent")) or type(age) is not int or not 0<=age<=MAX_POWER_AGE
            or state not in ("charging","unplugged","full","unknown")):
        return _missing(row,"还没有收到有效的手环电池状态")
    row.update(battery_percent=power["percent"],charge_state=state if state!="unknown" else None,
               battery_source="band_status",battery_updated_at=utc(now-age))
    if state in ("charging","unplugged"):row["charging"]=state=="charging"
    elif state=="full":row["reasons"]["charging"]="手环只报告已充满，没有报告充电电流"
    else:row["reasons"].update(charging="手环未报告充电状态",charge_state="手环未报告充电状态")
    return row


def devices(snapshot,now=None):
    """Timestamps describe actual PC observations, never the HTTP request time."""
    if now is None:now=time.time()
    at=utc(now)
    d=obj(snapshot)
    if d.get("ok") is not True:d={}
    return dict(schema_version=1,observed_at=at,
                dock=_dock(obj(d.get("dock")),at),band=_band(obj(d.get("band")),now))


class Samples:
    """Single-flight on-demand readings. No polling timer, no stale fallback."""
    def __init__(self,get,clock=time.monotonic):
        self._get,self._clock=get,clock
        self._lock=threading.Lock()
        self._last=self._data=None

    def read(self):
        with self._lock:
            if self._last is not None and 0<=self._clock()-self._last<CACHE_SECONDS:
                return self._data
            try:self._data=devices(self._get())
            except Exception:self._data=devices(None)
            self._last=self._clock()
            return self._data


def local(handler):
    return (handler.client_address[0]==HOST
            and handler.headers.get_all("Host")==[HOST+":"+str(handler.server.server_port)]
            and not any(k.lower() in ("origin","referer","transfer-encoding","upgrade")
                        or k.lower().startswith("sec-fetch-") for k in handler.headers)
            and handler.headers.get_all("Content-Length") in (None,["0"]))


def encode(data):
    return json.dumps(data,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")


class _ReadOnly(BaseHTTPRequestHandler):
    timeout=2
    def log_message(self,*args):pass

    def send_error(self,code,*args,**kwargs):
        self.reply(405 if code==501 else code,{})

    def reply(self,status,value):
        self.close_connection=True
        body=encode(value)
        self.send_response_only(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'none'")
        self.send_header("Connection","close")
        self.end_headers()
        if self.command!="HEAD":self.wfile.write(body)

    def do_GET(self):
        if not local(self):return self.reply(403,{})
        if self.path in DEVICE_PATHS:return self.reply(200,self.server.samples.read())
        if self.path=="/health":return self.reply(200,{"api_version":1,"api":API_LINKS})
        if self.path in receipts.PATHS.values() or re.fullmatch(r"/commands/[a-f0-9]{16}",self.path):
            return self.reply(*receipts.snapshot().route(self.path))
        return self.reply(404,{})


class LocalServer(ThreadingHTTPServer):
    allow_reuse_address=False
    daemon_threads=True
    def server_bind(self):
        if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        super().server_bind()
    def handle_error(self,*args):pass


def bind(get,port=PORT):
    server=LocalServer((HOST,port),_ReadOnly)
    server.samples=Samples(get)
    return server

def child_status():
    # A separate read-only status worker keeps device enumeration and its
    # temporary audio target environment out of any live call or band loop.
    import subprocess
    import sys
    if not getattr(sys,"frozen",False):return None
    p=subprocess.run([sys.executable,"--request"],
        input=b'{"action":"status","args":{"detail":true}}\n',
        stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=6,
        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if p.returncode or len(p.stdout)>65536:return None
    value=json.loads(p.stdout)
    if type(value) is not dict or value.get("ok") is not True:return None
    return {"ok":True,"dock":value.get("dock"),"band":value.get("band")}


def start_local(get=child_status):
    """Only a running standby or direct-link process can host the API.

    Respect another listener. Never stop it, try other ports or forward a
    request to it. All threads die with their parent, with no auto-start.
    """
    stop=threading.Event()
    def run():
        while not stop.is_set():
            try:
                with bind(get) as server:
                    server.timeout=.45
                    while not stop.is_set():server.handle_request()
            except OSError:
                if stop.wait(20):return
    threading.Thread(target=run,name="OrbitDeviceStatus",daemon=True).start()
    return stop
