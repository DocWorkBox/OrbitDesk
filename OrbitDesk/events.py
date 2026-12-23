"""A local, line-delimited MCP server for expressions. No other controls."""
import json
import time
from pathlib import PureWindowsPath
from OrbitDesk import VERSION, live, observations, WORK_STATES as STATES


VERSIONS=("2025-11-25","2025-06-18","2025-03-26","2024-11-05")
LIMIT=32768


def configuration(entry):
    """TOML for the selected installation. No interpolation of Codex payloads."""
    path=PureWindowsPath(entry)
    if (not path.is_absolute() or path.name!="OrbitWorker.exe" or str(path).startswith("\\\\")
            or any(ord(c)<32 for c in str(path)) or ".." in path.parts):
        raise ValueError("invalid installation")
    lines=['[mcp_servers.orbit_desk]',"command = "+json.dumps(str(path),ensure_ascii=False),
           'args = ["--mcp"]','startup_timeout_sec = 15','tool_timeout_sec = 3']
    for event in STATES:
        lines.extend(["","[[hooks."+event+"]]","[[hooks."+event+".hooks]]",'type = "mcp_tool"',
            'server = "orbit_desk"','tool = "orbit_hook"','input = { event = "'+event+'" }','timeout = 2'])
    return "\n".join(lines)+"\n"


def describe(name,text,key=None,values=()):
    schema={"type":"object","properties":{},"additionalProperties":False}
    if key:
        schema["required"]=[key]
        schema["properties"][key]={"type":"string","enum":list(values)}
    return {"name":name,"description":text,"inputSchema":schema,
        "annotations":{"readOnlyHint":not key,"destructiveHint":False,"openWorldHint":False}}


TOOLS=[describe("orbit_status","读取星眸桌搭脱敏直连状态。不能判断物理屏幕是否发光。"),
       describe("orbit_devices","只读桌搭与手环的连接、电量、充电和来源。缺失值为 null。"),
       describe("orbit_latest","只读直连中最近的表情指令、回执和手环动作。无法确认屏幕实际显示。"),
       describe("orbit_face","在已同意联动的手环上短暂预览一种表情。","state",live.FACES),
       describe("orbit_hook","仅供工作事件钩子使用，不返回权限决定。","event",STATES)]


def content(data,failed=False):
    return {"content":[{"type":"text","text":json.dumps(data,ensure_ascii=True,separators=(",",":"))}],
            "isError":failed}


def call_tool(name,args):
    if not isinstance(args,dict):return content({"error":"INVALID_ARGS"},True)
    if name=="orbit_devices" and not args:
        return content(observations.Samples(observations.child_status).read())
    if name=="orbit_latest" and not args:
        book=live.receipts.snapshot()
        return content({**book.route("/commands/latest")[1],
                        "event":book.motion,"screen_verified":False})
    if name=="orbit_status" and not args:
        d=live.info()
        state=d.get("state")
        linked=d.get("running") is True and state in ("LINKED","SENT","ACK","RECOVERING")
        confirmed=(linked and state=="ACK" and d.get("fresh") is True
            and live.health.valid(d.get("ack")) and d["ack"]>0
            and d.get("last_event") in ("beat","light","state","show","resume"))
        out={"linked":linked,"confirmed":confirmed,"advancing":confirmed and d.get("advancing") is True,
             "keep_request":confirmed and d.get("light")=="held","screen_verified":False,
             "events_enabled":live.web.settings().get("workEvents") is True}
        responses=live.checkfaces.response_view(d.get("responses"))
        if responses and linked:out["responses"]=responses
        for key in ("frames","ack","version","receipt_age"):
            if type(d.get(key)) is int and 0<=d[key]<2**53:out[key]=d[key]
        return content(out)
    if name=="orbit_hook" and set(args)=={"event"} and type(args["event"]) is str and args["event"] in STATES:
        try:
            if live.web.settings().get("workEvents") is True and live.running():
                live.signal(STATES[args["event"]],time.time())
        except (OSError,ValueError,RuntimeError):
            pass
        # This hook only observes. No approval, denial, context or continuation.
        return content({})
    if name=="orbit_face" and set(args)=={"state"} and args["state"] in live.FACES:
        if live.web.settings().get("workEvents") is not True:
            return content({"error":"DISABLED"},True)
        try:return content(live.preview(args["state"]))
        except (live.BandError,OSError) as e:
            return content({"error":"PREVIEW_BUSY" if isinstance(e,live.BandError) and str(e)=="PREVIEW_BUSY" else "NO_LINK"},True)
    return content({"error":"INVALID_TOOL_OR_ARGUMENTS"},True)


def failure(i,code,reason):
    return {"jsonrpc":"2.0","id":i,"error":{"code":code,"message":reason}}


class Client:
    def __init__(self):
        self.negotiated=False
        self.ready=False

    def process(self,message):
        if type(message) is not dict or message.get("jsonrpc")!="2.0" or type(message.get("method")) is not str:
            return failure(None,-32600,"Invalid request")
        method=message["method"]
        if "id" not in message:
            if self.negotiated and method=="notifications/initialized":self.ready=True
            return None
        key=message["id"]
        if type(key) not in (int,str) or len(str(key))>128:return failure(None,-32600,"Invalid request")
        params=message.get("params",{})
        if type(params) is not dict:return failure(key,-32602,"Invalid params")
        if method=="initialize" and not self.negotiated:
            requested=params.get("protocolVersion")
            if not isinstance(requested,str):return failure(key,-32602,"Invalid protocol version")
            self.negotiated=True
            result={"protocolVersion":requested if requested in VERSIONS else VERSIONS[0],
                    "capabilities":{"tools":{"listChanged":False}},
                    "serverInfo":{"name":"orbit_desk","version":VERSION}}
        elif method=="ping":result={}
        elif not self.ready:return failure(key,-32002,"Not initialized")
        elif method=="tools/list":result={"tools":TOOLS}
        elif method=="tools/call":result=call_tool(params.get("name"),params.get("arguments",{}))
        else:return failure(key,-32601,"Method not found")
        return {"jsonrpc":"2.0","id":key,"result":result}


def fields(pairs):
    d=dict(pairs)
    if len(d)!=len(pairs):raise ValueError()
    return d


def serve(source,sink):
    client=Client()
    while True:
        line=source.readline(LIMIT+1)
        if not line:break
        try:
            if len(line)>LIMIT:
                while line and not line.endswith(b"\n"):line=source.readline(LIMIT+1)
                raise ValueError()
            answer=client.process(json.loads(line.decode("utf8"),object_pairs_hook=fields))
        except (ValueError,UnicodeError,RecursionError):
            answer=failure(None,-32700,"Parse error")
        except Exception:
            answer=failure(None,-32603,"Internal error")
        if answer is None:continue
        try:
            sink.write((json.dumps(answer,ensure_ascii=True,separators=(",",":"))+"\n").encode("ascii"))
            sink.flush()
        except (BrokenPipeError,OSError):break
