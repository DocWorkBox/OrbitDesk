"""Simulated socket for a fixed RPK. All packets remain inside the test harness."""
from __future__ import annotations
import json
from pathlib import Path
import shutil
import subprocess
import time
from types import SimpleNamespace
from OrbitDesk.band import transport,wire
from OrbitDesk.band.test_band import SimulatedPeer

pb=wire.message


class PagePeer(SimulatedPeer):
    def __init__(self,page):
        super().__init__(present=True,version=19)
        self.page=page
        self.finish=False
        self.last=None
        self.elapsed=0
        self.packets=0
        self.opened=False
        self.power_during_transfer=0
        self.loading=False
        self.base=time.monotonic()+90
        self.clock=SimpleNamespace(monotonic=lambda:self.base+self.elapsed/1000)

    def __enter__(self):
        self.js=subprocess.Popen([shutil.which("node"),str(Path(__file__).with_name("watch.cjs")),str(self.page)],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        return super().__enter__()

    def __exit__(self,*args):
        try:
            self.js.stdin.close()
            self.js.wait(timeout=4)
            self.js.stdout.close()
            if self.js.returncode:raise AssertionError("compiled fixture failure")
        finally:
            super().__exit__(*args)

    def dispatch(self,action,payload=None):
        self.packets+=1
        if self.packets>4500:raise AssertionError("Unbounded wait for watch receipt")
        self.js.stdin.write(json.dumps(dict(action=action,payload=payload)).encode("ascii")+b"\n")
        self.js.stdin.flush()
        raw=self.js.stdout.readline(16384)
        if not raw:raise AssertionError("unexpected fixture exit")
        return json.loads(raw)

    def advance(self,action,payload=None):
        result=self.dispatch(action,payload)
        self.elapsed=result["elapsed"]
        for msg in result["messages"]:
            data=json.dumps(msg,separators=(",",":")).encode("ascii")
            if msg["orbit"]=="pack_ack" and msg["result"]=="committed":
                self.loading=False
            packet=pb((1,self.target),(2,data))
            self.respond(pb((1,20),(2,9),(22,pb((9,packet)))))
        if result.get("ended"):self.last=result

    def recv(self,n):
        if self.opened and not self.out and not self.last:
            self.advance("exit" if self.finish else "tick")
        return super().recv(n)

    def sendall(self,data):
        kind,_,body=wire.Decoder().read(data)
        if not self.authenticated or kind!=wire.DATA or not body.startswith(wire.CIPHER):
            return super().sendall(data)
        pkt=wire.unpack(transport._cipher(self.rx,body[2:]))
        cmd=wire.one(pkt,1,int),wire.one(pkt,2,int)
        if cmd==(20,8):
            self.commands.append(cmd)
            entry=wire.nested(pkt,22,9)
            assert wire.one(entry,1)==self.target and self.opened
            payload=json.loads(wire.one(entry,2))
            if payload.get("op")=="begin":self.loading=True
            self.advance("send",payload)
            return
        if cmd==(2,1):
            self.commands.append(cmd)
            self.power_during_transfer+=int(self.loading)
            assert set(pkt)=={1,2}
            status=pb((2,pb((1,pb((1,91),(2,1))))))
            self.respond(pb((1,2),(2,1),(4,status)))
            return
        super().sendall(data)
        if cmd==(20,4):
            self.opened=True
            self.advance("open")
