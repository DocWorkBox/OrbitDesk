"""Only simulated receipts and temporary control paths."""
import tempfile
import time
from unittest import TestCase
from pathlib import Path
from unittest.mock import patch
from . import checkfaces as q
from .band import BandError
from .band.test_health import ack


class DesktopControl(TestCase):
    def setUp(self):
        from OrbitDesk import worker as w
        self.worker=w
        self.live=w.live
        self.folder=tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.home=Path(self.folder.name)
        self.condition=dict(running=True,fresh=True,ack=2,route="direct",state="ACK",sync="idle",light="held",last_event="state")
        for item in (patch.object(w.live,"HOME",self.home),patch.object(w.live,"FACE",self.home/"face"),
                     patch.object(w.live,"ORDER",self.home/"order"),patch.object(w.live,"WORK",self.home/"work"),
                     patch.object(w.web,"HOME",self.home),patch.object(w.station,"STATUS",self.home/"voice"),
                     patch.object(w.live,"info",return_value=self.condition)):
            item.start();self.addCleanup(item.stop)

    def run_test(self):
        return self.worker.dispatch("testFaces",{})

    def test_does_not_launch_or_modify_devices_and_refuses_stale_links(self):
        for changes in ({"running":False},{"ack":0},{"fresh":False},{"state":"RECOVERING"},
                        {"state":"LINKED"},{"sync":"syncing"},{"light":"failed"},
                        {"last_event":"hide"},{"sweep":{"stage":"active"}}):
            with patch.dict(self.condition,changes):
                with self.assertRaises(BandError):self.run_test()
        self.assertFalse(self.live.FACE.is_file())
        with self.assertRaises(self.worker.Refused):
            self.worker.dispatch("testFaces",{"source":"other"})
        self.live.save(self.worker.station.STATUS,{"state":"SPEAKING","at":time.time()})
        with self.assertRaises(BandError):self.run_test()
        self.assertFalse(self.live.FACE.is_file())

    def test_only_a_current_link_starts_and_cancels_a_test(self):
        for route in ("direct","phone"):
            self.condition["route"]=route
            out=self.run_test()
            self.assertTrue(out["queued"]);self.assertNotIn("screen",str(out))
            request=self.live.load(self.live.FACE)
            self.assertEqual(request["check"],"start")
            self.assertEqual(set(request),{"check","at"})
            self.assertTrue(0<=time.monotonic()-request["at"]<2)
            self.assertTrue(self.worker.dispatch("cancelFaces",{})["queued"])
            self.assertEqual(self.live.load(self.live.FACE)["check"],"stop")

    def test_real_feed_yields_to_call_without_another_probe(self):
        self.run_test()
        rows=[]
        cycle=q.Cycle(rows.append)
        stream=self.live.FaceFeed(check=cycle)
        cycle.observe(ack(state="idle"),time.monotonic())
        desired=stream.current()[0]
        self.assertNotEqual(desired,"idle")
        self.live.save(self.worker.station.STATUS,dict(state="SPEAKING",at=time.time(),web=True,
            attempt=dict(ui=40,duplex=50,signal=80)))
        self.assertEqual(stream.current()[0],"working")
        self.assertEqual(rows[-1]["reason"],"voice")
        self.live.save(self.worker.station.STATUS,{})
        self.assertEqual(stream.current()[0],"idle")
        self.assertFalse(cycle.active)


class CheckFaces(TestCase):
    def setUp(self):
        self.events=[]
        self.c=q.Cycle(self.events.append)
        self.t=500.0
        self.n=5
        self.note("idle",event="beat")
        self.cmd={"check":"start","at":self.t}
        self.step=.08

    def note(self,name,**args):
        r=ack(**dict(dict(seq=self.n,frames=80+self.n,state=name,ms=round((self.t-400)*1000)),**args))
        self.c.observe(r,self.t)
        self.n+=1

    def pick(self,default="idle",block=None):
        return self.c.select(default,self.cmd,self.t,block)

    def test_healthy_all_faces_and_no_reactivation(self):
        seen=[]
        for i in range(6):
            name=self.pick()
            self.assertNotIn(name,seen)
            seen.append(name)
            self.c.sent(name,self.t)
            self.t+=self.step
            self.note(name)
            self.assertEqual(self.events[-1]["count"],i+1)
            self.assertEqual(self.events[-1]["max_ms"],80)
            self.assertEqual(self.pick("working"),name)
            self.t+=2
        self.assertEqual(set(seen),set(q.FACES))
        self.assertEqual(self.pick("working"),"working")
        self.assertEqual(self.events[-1]["stage"],"passed")
        self.assertNotIn("thinking",str(self.events))
        self.assertEqual(self.pick("waiting"),"waiting")
        self.assertEqual(self.events[-1]["stage"],"passed")

    def test_a_valid_late_receipt_gets_the_full_visibility_interval(self):
        name=self.pick()
        self.c.sent(name,self.t)
        self.t+=7.9
        self.note(name)
        self.t+=.3
        self.note(name,event="beat")
        self.assertEqual(self.pick(),name)
        self.t+=1.6
        self.assertNotEqual(self.pick(),name)
        self.assertTrue(self.c.active)
        self.assertEqual(self.events[-1]["count"],1)
        self.assertEqual(self.events[-1]["max_ms"],7900)

    def test_nothing_to_verify_when_not_fresh(self):
        for mode in ("before","late","old_foreground","orphan","disconnected"):
            with self.subTest(mode=mode):
                self.setUp()
                if mode=="before":self.cmd["at"]+=1
                if mode=="late":self.cmd["at"]-=5
                if mode=="old_foreground":self.t+=23;self.cmd['at']=self.t
                if mode=="orphan":self.c=q.Cycle(self.events.append)
                if mode=="disconnected":self.note("idle",event="hide",reason=1)
                self.assertEqual(self.pick(),"idle")
                self.assertFalse(self.c.active)

    def test_matching_state_needs_a_send_and_new_frames(self):
        for kind in ("unsent","other","heartbeat","same_frame","not_held","reordered","new_phase","stale","gap","hide","exit"):
            with self.subTest(kind=kind):
                self.setUp()
                name=self.pick()
                if kind!="unsent":self.c.sent(name,self.t)
                self.t+=.1 if kind!="stale" else 9
                change={"heartbeat":dict(event="beat"),"same_frame":dict(frames=85),
                        "not_held":dict(light="pending"),"reordered":dict(seq=4),
                        "new_phase":dict(phase=2),"gap":dict(event="gap",gap=8800),
                        "hide":dict(event="hide",reason=1),"exit":dict(event="exit",reason=3)}
                self.note("idle" if kind=="other" else name,**change.get(kind,{}))
                self.assertFalse(any(r["count"]>0 for r in self.events))
                self.t+=9
                self.assertEqual(self.pick("idle"),"idle")
                self.assertFalse(self.c.active)

    def test_stop_voice_theme_and_silence_return_control(self):
        for kind in ("voice","theme","cancel","manual","stop","timeout"):
            with self.subTest(kind=kind):
                self.setUp()
                name=self.pick()
                self.c.sent(name,self.t)
                self.t+=9 if kind=="timeout" else .3
                if kind=="stop":self.c.close()
                elif kind=="cancel":self.cmd=dict(check="stop",at=self.t)
                elif kind=="manual":self.cmd=dict(state="working",at=self.t)
                self.assertEqual(self.pick("working",kind if kind in ("voice","theme") else None),"working")
                self.assertFalse(self.c.active)
                self.note(name)
                self.assertEqual(self.events[-1]["count"],0)
                self.assertNotEqual(self.events[-1]["stage"],"passed")

    def test_unknown_status_is_cleaned_and_cannot_stay_running(self):
        for bad in ({},None,{"stage":"private","count":2},{"stage":"passed","count":1},
                    {"stage":"passed","count":6,"max_ms":-2},{"stage":"active","count":True}):
            self.assertEqual(q.view(bad,True)["stage"],"idle")
        row={"stage":"active","count":3,"target":1,"private":"never","max_ms":104}
        self.assertNotIn("never",str(q.view(row,True)))
        self.assertEqual(q.view(row,False)["stage"],"stopped")
        self.assertEqual(q.view(row,False)["reason"],"disconnected")

    def test_second_request_cannot_be_held_and_started_later(self):
        name=self.pick()
        self.t+=.01
        self.cmd=dict(check="start",at=self.t)
        self.pick("idle","voice")
        self.assertFalse(self.c.active)
        self.t+=.1
        self.assertEqual(self.pick(),"idle")
        self.assertFalse(self.c.active)
