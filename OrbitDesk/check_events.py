"""Offline smoke check of the packaged local MCP server and optional Codex CLI.

No model turns, credentials, modified user config, trust decisions or tool calls
that can write to a real link. Use --codex with a local Codex executable.
"""
import argparse
import json
import os
from pathlib import Path
from queue import Queue, Empty
import subprocess
import tempfile
import threading
import time

from OrbitDesk import VERSION


class Stdio:
    def __init__(self,command,lab,env):
        self.seq=0
        self.inbox=Queue()
        self.proc=subprocess.Popen(command,cwd=lab,env=env,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        def reader():
            for line in self.proc.stdout:
                if len(line)>1_000_000:break
                try:self.inbox.put(json.loads(line))
                except ValueError:continue
            self.inbox.put(None)
        threading.Thread(target=reader,daemon=True).start()

    def __enter__(self):return self

    def __exit__(self,*_):
        self.proc.stdin.close()
        try:self.proc.wait(6)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            self.proc.wait(5)
        self.proc.stdout.close()

    def request(self,method,params,notify=False):
        self.seq+=1
        msg={"jsonrpc":"2.0","method":method,"params":params}
        if not notify:msg["id"]=self.seq
        self.proc.stdin.write(json.dumps(msg).encode("ascii")+b"\n")
        self.proc.stdin.flush()
        if notify:return
        deadline=time.monotonic()+25
        while time.monotonic()<deadline:
            try:r=self.inbox.get(timeout=max(.01,deadline-time.monotonic()))
            except Empty:break
            if r is None:raise RuntimeError("No response to "+method)
            if "method" in r or r.get("id")!=self.seq:continue
            if "error" in r:raise RuntimeError(method+" error "+str(r["error"].get("code")))
            return r["result"]
        raise TimeoutError(method)


def check(worker,cli=None):
    expect={"orbit_status","orbit_hook","orbit_face"}
    with tempfile.TemporaryDirectory(prefix="isolated-events-",dir=Path(__file__).parent/".build") as tmp:
        lab=Path(tmp).resolve()
        env={k:os.environ[k] for k in ("SYSTEMROOT","WINDIR","PATH","COMSPEC","PATHEXT","PROCESSOR_ARCHITECTURE","SYSTEMDRIVE") if k in os.environ}
        for key in ("CODEX_HOME","HOME","USERPROFILE","APPDATA","LOCALAPPDATA","TEMP","TMP"):
            if key in ("USERPROFILE","HOME"):env[key]=tmp
            else:
                target=lab/key
                target.mkdir()
                env[key]=str(target)
        dev={"name":"orbit_desk_test","title":"Orbit Desk test","version":VERSION}
        req=subprocess.run([str(worker),"--request"],cwd=lab,env=env,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),
            input=b'{"action":"codexConfig"}\n',stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=12,check=True)
        conf=json.loads(req.stdout)["toml"]
        assert str(worker).replace("\\","\\\\") in conf
        (Path(env["CODEX_HOME"])/"config.toml").write_text(conf,encoding="utf8")
        with Stdio([str(worker),"--mcp"],lab,env) as s:
            res=s.request("initialize",{"capabilities":{},"clientInfo":dev,"protocolVersion":"2025-11-25"})
            assert res["serverInfo"]=={"name":"orbit_desk","version":VERSION}
            s.request("notifications/initialized",{},True)
            assert set(v["name"] for v in s.request("tools/list",{})["tools"])==expect
            status=s.request("tools/call",{"name":"orbit_status","arguments":{}})
            assert not status["isError"] and not json.loads(status["content"][0]["text"])["events_enabled"]
            assert s.request("tools/call",{"name":"orbit_hook","arguments":{"event":"Stop"}})["content"][0]["text"]=="{}"
        print("MCP_STDIO_OK",VERSION)
        if not cli:return
        with Stdio([str(cli),"app-server","--listen","stdio://"],lab,env) as s:
            s.request("initialize",{"clientInfo":dev,"capabilities":{"experimentalApi":True}})
            s.request("initialized",{},True)
            hooks=s.request("hooks/list",{"cwds":[str(lab)]})["data"]
            print("HOOKS",[(a["eventName"],a["trustStatus"],a["timeoutSec"]) for row in hooks for a in row["hooks"]])
            print("HOOK_PROBLEMS",[(len(row["errors"]),len(row["warnings"])) for row in hooks])
            rows=s.request("mcpServerStatus/list",{"serverName":"orbit_desk","detail":"full"})["data"]
            print("MCP_SERVERS",[(m["name"],sorted(m["tools"]),bool(m.get("toolsError"))) for m in rows if m["name"]=="orbit_desk"])
            assert any(set(m["tools"])==expect for m in rows if m["name"]=="orbit_desk")
            assert not any(row["errors"] for row in hooks)
            assert sum(len(row["hooks"]) for row in hooks)==6
        print("CODEX_DISCOVERY_OK")


if __name__=="__main__":
    args=argparse.ArgumentParser()
    args.add_argument("--codex",type=Path)
    ns=args.parse_args()
    root=Path(__file__).resolve().parent
    (root/".build").mkdir(exist_ok=True)
    check(root.parent/"outputs"/f"OrbitDesk-{VERSION}-win64"/"engine"/"OrbitWorker.exe",ns.codex)
