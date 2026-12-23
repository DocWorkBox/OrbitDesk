import unittest
from OrbitDesk.band import health


def ack(**fields):
    return dict(dict(v=8,event="state",state="thinking",light="held",phase=1,seq=16,frames=101,ms=5555,
                ok=3,pending=0,fail=0,reason=0,gap=0,prev=0),**fields)


class HealthTests(unittest.TestCase):
    def test_same_frame_failure_and_immediate_hide_are_counted_once(self):
        for route in ("direct","phone"):
            self.setUp()
            self.d["route"]=route
            self.note(51)
            self.note(51.02,event="light",seq=17,ms=5640,fail=1,light="failed")
            self.assertEqual(self.view(52)["failed_hides"],0)
            self.note(51.02,event="hide",seq=18,ms=5655,fail=1,light="failed",reason=1)
            self.assertEqual(self.view(52)["failed_hides"],1)
            self.assertEqual(self.view(53,False)["failed_hide_ms"],15)
            self.assertFalse(self.view(53)["advancing"])
            self.note(73,phase=2,seq=19,event="resume")
            self.note(74,phase=2,event="hide",seq=20,reason=1)
            self.assertIsNone(self.view(75)["failed_hide_ms"])
            self.assertEqual(self.view(75)["failed_hides"],1)

    def test_bad_failure_sequence_or_invalid_cache_is_not_evidence(self):
        for seq,t in [(18,51.1),(17,54)]:
            self.setUp()
            self.note(51)
            self.note(51.02,event="light",seq=seq,ms=5640,fail=1,light="failed")
            self.note(t,event="hide",seq=seq+1,ms=5655,fail=1,light="failed",reason=1)
            self.assertEqual(self.view(65)["failed_hides"],0)
            self.assertIsNone(self.view(65)["failed_hide_ms"])
        self.d.update(failed_hides=222,failed_hide_ms=True)
        self.assertEqual(self.view(66)["failed_hides"],0)
        self.assertIsNone(self.view(66)["failed_hide_ms"])

    def test_level_is_only_a_recent_configured_reading(self):
        for route in ("direct","phone"):
            self.d={"route":route}
            self.note(140,v=9,build=11,level=0,levelAge=5000,ms=7000)
            self.assertEqual(self.view(144)["display_level"],0)
            self.assertEqual(self.view(144)["display_age"],9)
            self.assertFalse(self.view(144)["advancing"])
            self.assertIsNone(self.view(184)["display_level"])
            self.note(185,v=9,build=11,event="hide",reason=1,level=148,levelAge=2300)
            self.assertEqual(self.view(185)["display_before_hide"],dict(value=148,seconds=2))
            self.note(201,v=9,build=11,event="show",phase=2,ms=0)
            self.assertIsNone(self.view(201)["display_level"])
            self.assertEqual(self.view(201,False)["display_before_hide"]["value"],148)
            self.note(230,v=9,build=11,event="hide",reason=1)
            self.assertIsNone(self.view(230)["display_before_hide"])

    def test_invalid_display_data_never_leaves_the_summary(self):
        self.d.update(display_level=True,display_ms=1000,display_before_hide={"value":256,"seconds":0,"secret":"abc"})
        self.assertIsNone(self.view(2)["display_level"])
        self.assertIsNone(self.view(2)["display_before_hide"])
        self.d.update(display_level=221,display_before_hide=dict(value=240,seconds=46))
        self.assertIsNone(self.view(2,False)["display_level"])
        self.assertIsNone(self.view(2)["display_before_hide"])
        self.d.update(display_before_hide=dict(value=84,seconds=44,private=True))
        self.assertEqual(self.view(2)["display_before_hide"],dict(value=84,seconds=44))

    def setUp(self):
        self.h=health.Tracker()
        self.d={"route":"direct","state":"ACK","ack":0}

    def note(self,t,**data):
        self.h.note(self.d,ack(**data),t)

    def view(self,t,active=True):
        return health.view(self.d,active,t)

    def test_state_volume_follows_foreground_resets_not_lamp_refresh(self):
        for route in ("direct","phone"):
            self.setUp()
            self.d["route"]=route
            for i,what in enumerate(("state","beat","light","light","state","hide")):
                self.note(40+i,event=what,ms=5000+i*1000,seq=i+4,light="pending" if i==2 else "held",
                          reason=1 if what=="hide" else 0)
            expected=dict(states=2,beats=1,missing=0,first=4)
            self.assertEqual(self.view(45)["traffic"],expected)
            self.assertEqual(self.view(45,False)["hide_traffic"],expected)
            self.note(50,event="state",ms=2000,seq=4)
            self.note(55,event="beat",ms=7000,seq=7)
            reading=self.view(56)
            self.assertEqual(reading["traffic"],dict(states=1,beats=1,missing=2,first=4))
            self.assertEqual(reading["hide_traffic"],expected)
            self.note(60,event="resume",phase=2,ms=1800,seq=8)
            self.assertEqual(self.view(61)["traffic"],dict(states=0,beats=0,missing=0,first=8))
            self.note(62,event="state",ms=3000,seq=9,phase=2)
            self.note(63,event="hide",ms=4000,seq=10,phase=2,reason=1)
            self.assertEqual(self.view(64)["hide_traffic"]["states"],1)

    def test_display_volume_never_exposes_raw_activity_or_untrusted_counters(self):
        self.note(25)
        for key in ("traffic","hide_traffic","work_changes"):
            for bad in (True,{"raw":"x"},{"raw":True,"shown":0},-1,
                        {"states":0,"beats":0,"missing":-1,"first":5},{"raw":999,"shown":2**54}):
                self.d[key]=bad
                self.assertIsNone(self.view(27)[key])
        self.d.update(work_changes={"raw":10,"shown":4,"body":"private"},
                      hides=1,hide_traffic={"states":6,"beats":8,"missing":3,"first":4,"id":"private"})
        d=self.view(29)
        self.assertEqual(d["work_changes"],dict(raw=10,shown=4))
        self.assertEqual(d["hide_traffic"],dict(states=6,beats=8,missing=3,first=4))
        self.assertNotIn("private",repr(d))
        self.d["hides"]=0
        self.assertIsNone(self.view(30)["hide_traffic"])

    def test_first_receipt_does_not_verify_animation_or_display(self):
        self.note(12)
        view=self.view(13.9)
        self.assertTrue(view["fresh"])
        self.assertEqual(view["receipt_age"],1)
        self.assertFalse(view["advancing"])
        self.assertNotIn("state",view)
        self.assertNotIn("track",view)
        self.note(15,seq=17,ms=8830,frames=120)
        self.assertTrue(self.view(15)["advancing"])
        for now in (1,35.01,100):
            self.assertFalse(self.view(now)["fresh"] or self.view(now)["advancing"])
        self.assertFalse(self.view(16,False)["fresh"] or self.view(16,False)["advancing"])

    def test_fresh_unchanged_frames_do_not_extend_earlier_growth(self):
        self.note(100)
        self.note(101,seq=17,ms=6000,frames=105)
        self.note(116,seq=18,ms=21000,frames=105)
        self.assertTrue(self.view(119)["advancing"])
        self.assertTrue(self.view(123)["fresh"])
        self.assertFalse(self.view(123)["advancing"])

    def test_interruption_breaks_continuity(self):
        for reset in [dict(phase=2),dict(event="gap",gap=10000),dict(event="hide",reason=1),
                      dict(seq=8),dict(seq=21),dict(ms=500),dict(frames=3),dict(light="failed"),dict(pending=1)]:
            self.setUp()
            self.note(11)
            self.note(12,seq=17,ms=6700,frames=120)
            self.assertTrue(self.view(14)["advancing"])
            self.note(15,**dict(dict(seq=18,ms=9900,frames=125),**reset))
            self.assertFalse(self.view(15)["advancing"],reset)
        self.note(55,seq=19,ms=50000,frames=150)
        self.assertFalse(self.view(55)["advancing"])

    def test_confirmed_span_uses_shorter_clock_never_bridges_discontinuity(self):
        self.note(10,ms=200)
        self.note(21,seq=17,ms=10800,frames=130)
        self.note(22,seq=18,ms=11800,frames=130)
        self.assertEqual(self.view(28)["frame_run_sec"],10)
        self.note(28,seq=19,ms=20100,frames=144)
        self.assertEqual(self.view(28)["frame_run_sec"],18)
        self.note(29,seq=20,ms=21000,frames=144,event="hide",reason=1)
        self.assertIsNone(self.view(30)["frame_run_sec"])
        self.note(49,ms=345,seq=1,frames=3)
        self.note(61,ms=11600,seq=2,frames=7)
        self.assertEqual(self.view(61)["frame_run_sec"],11)
        self.assertEqual(self.view(61)["longest_run_sec"],18)
        self.assertIsNone(self.view(61,False)["frame_run_sec"])
        self.assertEqual(self.view(161,False)["longest_run_sec"],18)
        self.assertIsNone(self.view(81)["frame_run_sec"])

    def test_stalled_frames_break_run_even_with_fresh_beats(self):
        for after,elapsed in [(32,15000),(28,24000)]:
            self.setUp()
            self.note(10,ms=10)
            self.note(11,ms=1010,seq=17,frames=150)
            self.note(24,ms=14100,seq=18,frames=150)
            self.note(after,ms=elapsed,seq=19,frames=150)
            self.assertFalse(self.view(after)["advancing"])
            self.assertEqual(self.view(after)["longest_run_sec"],1)
            self.note(after+3,ms=elapsed+3000,seq=20,frames=200)
            self.assertEqual(self.view(after+3)["frame_run_sec"],3)
            self.assertEqual(self.view(after+3)["longest_run_sec"],3)

    def test_inconsistent_spans_do_not_become_successes(self):
        self.note(3)
        self.note(9,seq=17,ms=11999,frames=140)
        for value in (None,True,"8",9.3,-1,100000000):
            self.d.update(run_ms=value,max_run_ms=value)
            self.assertIsNone(self.view(9)["frame_run_sec"])
            self.assertIsNone(self.view(9)["longest_run_sec"])

    def test_only_summary_remains_after_close(self):
        self.note(20,frames=777,seq=21,ms=12000)
        self.note(30,frames=830,seq=23,ms=22000,event="gap",gap=9999)
        self.note(40,frames=852,seq=24,ms=32000,event="hide",reason=1)
        self.d.update(route="phone",state="OFF",ack=3,light="released",frames=852,end="exit",
                      recoveries=1,private="do not print",phone_id="name",device_id="address")
        out=self.view(600,False)
        self.assertIsNone(out["receipt_age"])
        self.assertEqual(out["hides"],1)
        self.assertEqual(out["gaps"],1)
        self.assertEqual(out["max_gap_ms"],9999)
        self.assertEqual(out["observed_sec"],20)
        self.assertEqual(out["last_event"],"hide")
        self.assertEqual(out["end"],"exit")
        self.assertEqual(out["recoveries"],1)
        self.assertNotIn("address",str(out));self.assertNotIn("do not print",str(out))

    def test_broken_or_old_values_do_not_supply_status(self):
        for invalid in (None,1.2,-4,True,"private",{},[],10**35):
            d=dict(heard_ms=invalid,growth_ms=invalid,first_ms=invalid,hides=invalid,end="private",
                   last_event="outside",recoveries=invalid)
            result=health.view(d,True,20)
            self.assertIsNone(result["receipt_age"])
            self.assertIsNone(result["end"])
            self.assertFalse(result["fresh"] or result["advancing"])
            self.assertNotIn("private",str(result))
            self.assertFalse(result["hides"] or result["recoveries"])


if __name__=="__main__":unittest.main()
