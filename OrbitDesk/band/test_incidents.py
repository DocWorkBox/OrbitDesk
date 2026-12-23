"""Privacy and timing contracts for the interruption list."""
import unittest
import json
from . import health, link
from .test_health import ack
from .test_pending import items


class Timing(unittest.TestCase):
    def setUp(self):
        self.d={}
        self.t=health.Tracker()
        self.first=725000

    def row(self,offset,**change):
        self.t.note_ms(self.d,ack(**change),self.first+offset)

    def view(self):
        return health.view(self.d,True,(self.d["heard_ms"]+1)/1000)["incidents"]

    def test_phase_reset_proves_new_frames_and_uses_host_delay_only(self):
        self.row(0,ms=30000,seq=80)
        self.row(150,ms=30134,seq=81,frames=108,event="hide",reason=1)
        self.assertEqual(self.view(),[dict(kind="hide",offset_ms=150,phase_ms=30134)])
        self.t.requested(self.d,(self.first+15151)/1000)
        self.row(16800,event="show",ms=2,seq=1,frames=0,ok=0,light="pending")
        self.row(16822,event="light",ms=41,seq=2,frames=2,ok=1)
        self.row(18976,event="state",ms=2187,seq=3,frames=11,ok=2)
        self.assertEqual(self.view(),[dict(kind="hide",offset_ms=150,phase_ms=30134,request_ms=15001,new_frames_ms=18826)])
        self.row(19134,ms=2350,seq=4,frames=12)
        self.assertEqual(self.view()[0]["new_frames_ms"],18826)
        self.assertNotIn("recoveries",self.d)

    def test_same_phase_replays_and_an_exit_never_confirm_a_reopen(self):
        self.row(0)
        self.row(33,event="hide",ms=5570,seq=17,reason=1)
        self.row(200,ms=5744,seq=18,frames=102)
        self.row(400,ms=5984,seq=19,frames=103)
        self.row(430,event="exit",ms=6023,seq=20,reason=3)
        self.row(450,ms=52,seq=1,frames=1)
        self.row(890,ms=393,seq=2,frames=5)
        self.t.requested(self.d,(self.first+901)/1000)
        self.assertEqual([r["kind"] for r in self.view()],["hide","exit"])
        for row in self.view():
            self.assertNotIn("new_frames_ms",row)
            self.assertNotIn("request_ms",row)

    def test_same_frame_lamp_code_and_gap_stay_separate(self):
        self.row(0,frames=100)
        self.row(92,seq=17,ms=5640,frames=100,fail=1,event="light",light="failed",code=-200)
        self.row(93,seq=18,ms=5655,frames=100,fail=1,event="hide",light="failed",reason=1)
        self.row(5000,seq=19,phase=2,ms=10,frames=2)
        self.row(5050,seq=20,phase=2,ms=98,frames=2)
        self.assertNotIn("new_frames_ms",self.view()[0])
        self.row(7000,seq=21,phase=2,ms=2079,frames=13)
        self.row(28000,seq=22,phase=2,ms=23000,frames=14,event="gap",reason=6,gap=20921)
        self.row(28100,seq=23,phase=2,ms=23102,frames=14,gap=20921)
        self.row(29400,seq=24,phase=2,ms=24412,frames=21,gap=20921)
        a,b=self.view()
        self.assertEqual((a["code"],a["failed_ms"],a["new_frames_ms"]),(-200,15,6907))
        self.assertEqual((b["kind"],b["gap_ms"],b["new_frames_ms"]),("gap",20921,1400))
        self.assertNotIn("code",b)

    def test_late_callback_recorded_once_never_conflated_with_hide(self):
        for row in items():
            self.t.note_ms(self.d,row,self.first+row["ms"])
        self.assertEqual(self.view(),[
            dict(kind="timeout",offset_ms=5000,phase_ms=5000,new_frames_ms=6000),
            dict(kind="hide",offset_ms=11500,phase_ms=11500)])
        self.assertEqual(health.view(self.d,False,9000)["missed_callbacks"],1)

    def test_history_bounded_and_sanitized(self):
        self.row(0)
        for i in range(12):
            self.row((i+1)*300,seq=17+i,event="gap",reason=6,gap=8000,state="do not export")
        self.assertEqual([x["offset_ms"] for x in self.view()],[2100,2400,2700,3000,3300,3600])
        raw=self.d["incidents"][-1]
        raw.update(name="secret",code=-3,request_ms=800,new_frames_ms=5430107)
        self.assertNotIn("secret",str(self.view()))
        self.assertNotIn("state",str(self.view()))
        self.assertNotIn("code",self.view()[-1])
        self.assertNotIn("request_ms",self.view()[-1])
        self.assertNotIn("new_frames_ms",self.view()[-1])
        for bad in (None,1,{},[{}],[dict(raw,kind="private")],[dict(raw,phase_ms=True)],[dict(raw,offset_ms=5000)]):
            self.d["incidents"]=bad
            self.assertEqual(self.view(),[])

    def test_optional_numeric_code_only_when_lamp_failed(self):
        for val in (True,None,"failed",1.6,-1000000,1000000,{},[123]):
            raw=ack(orbit="ack",event="light",light="failed",code=val)
            self.assertNotIn("code",link.diagnostics(json.dumps(raw).encode()))
        for val in (-999999,0,411,999999):
            raw=ack(orbit="ack",event="light",light="failed",code=val)
            self.assertEqual(link.diagnostics(json.dumps(raw).encode())["code"],val)
            raw["light"]="held"
            self.assertNotIn("code",link.diagnostics(json.dumps(raw).encode()))
