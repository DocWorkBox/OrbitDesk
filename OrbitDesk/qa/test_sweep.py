"""Exercise the worker, both foreground transports and our signed page scripts.

No real Bluetooth radio, key, audio or account. The Android OS and its SDK
are absent here. The Java relay has a separate Wire/Exchange integration test.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from OrbitDesk import worker
from OrbitDesk.band import link, transport, __main__ as cli
from OrbitDesk.band.test_band import D, REQ
from OrbitDesk.creator.loopback import PagePeer
from OrbitDesk.phone import relay
from OrbitDesk.phone.integration import VERSIONS as RELAY_FIXTURES
from OrbitDesk.band import BUNDLE, PIN, VERSION
VERSIONS={**RELAY_FIXTURES,VERSION:(BUNDLE,PIN)}

live=worker.live


class Exercise(PagePeer):
    def __init__(self,script,build,route,interrupt):
        super().__init__(script)
        self.version=build
        self.route=route
        self.interrupt=interrupt
        self.queued=False
        self.seen=[]
        self.timings=0
        self.interleaved=0
        self.results=[]
        self.clock.time=time.time
        self.clock.sleep=time.sleep
        self.raised=None

    def before_tick(self):
        if self.route=="direct":
            # Allow the real foreground feed (200 ms poll) to sample even
            # with the fixture clock advancing faster than wall time.
            time.sleep(.026)
        s=live.info()
        if self.elapsed>63000 or len(self.results)>20:
            raise AssertionError((self.seen,self.results,s.get("sweep")))
        if not self.queued and s.get("last_event")=="state" and s["light"]=="held":
            self.queued=worker.dispatch("testFaces",{})["queued"]
        step=s["sweep"]
        if step["stage"]=="idle":return
        if not self.results or self.results[-1]!=step:
            self.results.append(step)
        if step["stage"] in ("passed","failed","stopped"):
            # Drain the pending return to normal face control before exit.
            if not self.interrupt or self.seen[-1:]==["thinking"]:
                self.finish=True
        elif step["count"]==2 and self.interrupt:
            live.save(live.station.STATUS,dict(state="LISTENING",at=time.time(),web=True,
                attempt=dict(ui=40,duplex=50)))

    def dispatch(self,action,payload=None):
        if action=="tick":
            try:
                self.before_tick()
            except Exception as exc:
                self.raised=exc
                raise
            if self.finish:action="exit"
        if action=="send":
            self.seen.append(payload.get("state"))
            item=live.info()["sweep"]
            if item["stage"]=="active":self.results.append(item)
        reply=super().dispatch(action,payload)
        if action=="send":
            # Count the compiled page's actual packet order independently of
            # the host. A periodic beat can land inside the 270 ms send slot.
            # The requested change must still have its own state receipt, but
            # it is not eligible for adjacent send-to-receipt timing then.
            rows=reply["messages"]
            state=payload["state"]
            if not rows or rows[-1].get("event")!="state" or rows[-1].get("state")!=state:
                raise AssertionError(("missing state reply",state))
            if len(self.seen)>1 and state!=self.seen[-2]:
                if len(rows)==1:self.timings+=1
                elif len(rows)==2 and rows[0].get("event")=="beat" and rows[0].get("state")==self.seen[-2]:
                    self.interleaved+=1
                else:raise AssertionError(("unexpected intervening packet",state))
        return reply


class FakePhone:
    """Only the peer side of the line protocol. Replies come from the RPK."""
    def __init__(self,test):
        self.page=test
        self.q=bytearray()
        self.opened=0

    def settimeout(self,seconds):pass

    def post(self,action,body=None):
        result=self.page.dispatch(action,body)
        self.page.elapsed=result["elapsed"]
        for packet in result["messages"]:
            self.q.extend(b"ACK "+json.dumps(packet,separators=(",",":")).encode("ascii")+b"\n")

    def sendall(self,data):
        if data.startswith(b"ORBIT/1 "):self.q.extend(b"READY "+data.split(b" ",1)[1])
        elif data==b"OPEN\n":
            self.opened+=1
            self.post("open")
        else:
            tag,state,skin=data.decode("ascii").split()
            if tag!="FACE" or state not in link.FACES or skin!="0":raise AssertionError
            self.post("send",dict(state=state,skin=int(skin)))

    def recv(self,n):
        if not self.q:self.post("tick")
        if not self.q:raise TimeoutError
        take=min(91,n,len(self.q))
        data=bytes(self.q[:take])
        del self.q[:take]
        return data


class Sweep(unittest.TestCase):
    def run_one(self,folder,build,route,interrupt=False):
        _,pin=VERSIONS[build]
        archive=BUNDLE if build==VERSION else Path(__file__).resolve().parents[1]/"band"/"assets"/("orbitpet-v%d.rpk"%build)
        raw=archive.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),pin)
        script=folder/"page.js"
        with ZipFile(io.BytesIO(raw)) as z:script.write_bytes(z.read("pages/Face/index.js"))
        peer=Exercise(script,build,route,interrupt)
        phone=FakePhone(peer)

        def simulated_android(_ident,current,emit,stopping):
            with peer:
                return relay.communicate(phone,current,emit,stopping)

        paths={k:folder/k for k in ("STATUS","FACE","ORDER","STOP","WORK","CANCEL","LOCK","MOTION")}
        payload=dict(REQ) if route=="direct" else dict(phone_id="test")
        with (patch.dict(os.environ,{"LOCALAPPDATA":str(folder)}),
              patch.multiple(live,HOME=folder,time=peer.clock,**paths),
              patch.object(live.web,"HOME",folder),
              patch.object(live.station,"STATUS",folder/"SPEECH"),
              patch.object(transport.socket,"socket",return_value=peer) as radio,
              patch.object(cli,"paired_devices",return_value=[D]),
              patch.object(link,"time",peer.clock),patch.object(relay,"time",peer.clock),
              patch.object(relay,"run",simulated_android)):
            live.serve(io.BytesIO(json.dumps(payload).encode("ascii")))
            s=live.info()
            if peer.raised:raise peer.raised
            self.assertTrue(peer.queued,(peer.seen,s))
            self.assertEqual(s["state"],"OFF",(peer.results,s))
            self.assertEqual(s["end"],"exit")
            self.assertFalse(s["running"])
            self.assertFalse(s["screen_verified"])
            self.assertEqual(s["route"],route)
            self.assertTrue(peer.closed)
            self.assertIsNotNone(s.get("responses"))
            self.assertEqual(s["responses"]["count"],peer.timings)
            self.assertGreaterEqual(peer.timings+peer.interleaved,2 if interrupt else 6)
            self.assertEqual(set(s["responses"]),{"count","recent_ms","max_ms"})
            self.assertEqual(s["version"],build)
            self.assertEqual(peer.commands.count((20,4))+phone.opened,1)
            self.assertEqual(radio.call_count,int(route=="direct"))
            if interrupt:
                self.assertEqual(s["sweep"]["stage"],"stopped")
                self.assertEqual(s["sweep"]["reason"],"voice")
                self.assertEqual(s["sweep"]["count"],2)
                self.assertEqual(peer.seen[-1],"thinking")
            else:
                self.assertEqual(s["sweep"]["stage"],"passed")
                self.assertEqual(s["sweep"]["count"],6)
                self.assertEqual(set(peer.seen[1:7]),set(link.FACES))
                self.assertEqual(set(item["count"] for item in peer.results),set(range(7)))
            self.assertFalse(live.load(live.station.STATUS).get("running"))

    def test_both_routes_with_all_compiled_versions(self):
        for route in ("phone","direct"):
            for build in sorted(VERSIONS):
                with self.subTest(route=route,build=build),tempfile.TemporaryDirectory() as home:
                    self.run_one(Path(home),build,route)

    def test_real_feed_returns_to_the_synthetic_call(self):
        for route in ("phone","direct"):
            with self.subTest(route=route),tempfile.TemporaryDirectory() as home:
                self.run_one(Path(home),VERSION,route,True)


if __name__=="__main__":unittest.main()
