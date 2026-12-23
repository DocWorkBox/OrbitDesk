"""Local MCP integration test with a synthetic status directory only.

Optional --packaged exercises the trusted release in outputs. The communications
channel is stdin/stdout. No live Bluetooth peer, login, microphone or desktop UI.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from OrbitDesk import VERSION
from OrbitDesk.voice.locks import exclusive

ROOT=Path(__file__).resolve().parents[2]


def exchange(command,home,probes,version):
    messages=[dict(jsonrpc="2.0",id=1,method="initialize",params=dict(
                  protocolVersion="2025-11-25",capabilities={},clientInfo=dict(name="desk-local-test",version="1"))),
              dict(jsonrpc="2.0",method="notifications/initialized")]
    for i,(name,value) in enumerate(probes,2):
        messages.append(dict(jsonrpc="2.0",id=i,method="tools/call",
                             params=dict(name=name,arguments=value)))
    env=dict(os.environ,APPDATA=str(home),LOCALAPPDATA=str(home),PYTHONDONTWRITEBYTECODE="1")
    for k in ("PYTHONPATH","PYTHONHOME","ORBIT_DOCK_PIN","ORBIT_DOCK_SUFFIX","ORBIT_PACKAGED"):
        env.pop(k,None)
    data=b"".join(json.dumps(item).encode("ascii")+b"\n" for item in messages)
    proc=subprocess.run(command,cwd=ROOT,env=env,input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
        timeout=20,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if proc.returncode or len(proc.stdout)>65536 or b"private-fixture" in proc.stdout:
        raise ValueError("Unexpected reply or privacy failure")
    rows=[json.loads(x) for x in proc.stdout.splitlines()]
    if ([item.get("id") for item in rows] != list(range(1,len(probes)+2))
            or rows[0]["result"]["serverInfo"]!={"name":"orbit_desk","version":version}):
        raise ValueError("MCP framing or version")
    return [json.loads(x["result"]["content"][0]["text"]) for x in rows[1:]]


def validate(command,version):
    status=("orbit_status",{})
    hook=("orbit_hook",dict(event="PermissionRequest"))
    preview=("orbit_face",dict(state="idle"))
    with tempfile.TemporaryDirectory(prefix="orbit-fixture-") as folder:
        root=Path(folder).resolve()
        base=root/"OrbitDesk"
        tmp=base/"direct"
        tmp.mkdir(parents=True)
        work=tmp/"work.json"
        face=tmp/"preview.json"
        stats=tmp/"health.json"
        def ask(*tests):return exchange(command,root,tests,version)
        def put(r):stats.write_text(json.dumps(r),"utf8")
        resp=dict(count=2,recent_ms=120,max_ms=250)
        def record(age=0,**changes):
            now=int(time.monotonic()*1000)-age
            return dict(dict(state="ACK",route="direct",version=13,ack=3,
                last_event="beat",light="held",frames=122,heard_ms=now,growth_ms=now,first_ms=now-20000,
                responses=dict(resp,test="private-fixture"),nickname="private-fixture"),**changes)
        put(record())
        stale,hook_out,blocked=ask(status,hook,preview)
        if stale["linked"] or stale["keep_request"] or stale["screen_verified"]:
            raise ValueError("Disconnected receipt reported as a live hold")
        if hook_out or blocked.get("error")!="DISABLED" or work.exists() or face.exists():
            raise ValueError("Unexpected activity before local opt-in")
        (base/"settings.json").write_text(json.dumps(dict(workEvents=True,key="none",
                                  keyword="你好星眸",autostart=False)),"utf8")
        with exclusive(tmp/"connection.lock"):
            put(record())
            fresh,h,manual=ask(status,hook,preview)
            if (not all(fresh[k] is True for k in ("linked","confirmed","keep_request","advancing"))
                  or fresh["screen_verified"] or fresh.get("responses")!=resp or not 0<=fresh["receipt_age"]<20):
                raise ValueError("Valid synthetic hold missing")
            if (h or not manual.get("queued") or manual.get("screen_verified") is not False
                 or json.loads(work.read_text())["state"]!="waiting" or json.loads(face.read_text())["state"]!="idle"):
                raise ValueError("Opted-in synthetic hook or preview failure")
            for example in (record(age=120000),record(last_event="hide"),record(state="RECOVERING")):
                put(example)
                result=ask(status)[0]
                if not result["linked"] or any(result[k] for k in
                        ("keep_request","confirmed","advancing","screen_verified")):
                    raise ValueError("Stale or hidden receipt counted")
    return "MCP_OK 5 status checks, gated hook and preview"


def command(packaged):
    if packaged:
        path=ROOT/"outputs"/("OrbitDesk-"+VERSION+"-win64")/"engine"/"OrbitWorker.exe"
        if not path.is_file() or path.resolve()!=path:raise ValueError("Missing test release")
        return [str(path),"--mcp"]
    return [sys.executable,"-B",str(ROOT/"OrbitDesk"/"worker.py"),"--mcp"]


if __name__=="__main__":
    if sys.argv[1:] not in ([],["--packaged"]):raise SystemExit("Optional: --packaged")
    print(validate(command(bool(sys.argv[1:])),VERSION))
