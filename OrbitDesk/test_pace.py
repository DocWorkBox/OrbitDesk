"""Direct and phone links use the same work-only rate control, without hardware."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from OrbitDesk import live


class PacingTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.options={"workEvents":True}
        self.t=300.
        for obj,field,value in [(live,'WORK',self.root/'work'),(live,'FACE',self.root/'face'),
                (live.web,'HOME',self.root),(live.station,'STATUS',self.root/'voice')]:
            self.enterContext(patch.object(obj,field,value))
        self.enterContext(patch.object(live.web,"settings",return_value=self.options))
        self.enterContext(patch.object(live.time,"time",side_effect=lambda:self.t))
        self.enterContext(patch.object(live.time,"monotonic",side_effect=lambda:self.t+80))
        self.feed=live.FaceFeed()

    def at(self,t,name=None):
        self.t=t
        if name is not None:live.signal(name,t)
        return self.feed.current()[0]

    def burst(self):
        self.assertEqual(self.at(300,"working"),"working")
        self.assertEqual(self.at(301,"thinking"),"working")
        self.assertEqual(self.at(303),"thinking")
        self.assertEqual(self.at(305,"working"),"working")
        self.assertEqual(self.at(306,"thinking"),"working")
        self.assertEqual(self.at(310,"working"),"working")
        self.assertEqual(self.at(311,"thinking"),"working")

    def test_stable_on_bursts_but_not_on_first_request(self):
        self.assertEqual(self.at(200,"thinking"),"thinking")
        self.burst()
        for i in range(312,325):
            self.assertEqual(self.at(i,"thinking"),"working")
        self.assertEqual(self.at(325),"thinking")
        self.assertEqual(self.at(410),"thinking")
        self.assertEqual(self.at(414),"idle")
        self.assertEqual(self.at(420,"working"),"working")
        self.assertEqual(self.at(423,"thinking"),"thinking")

    def test_polling_never_refreshes_a_tool_and_no_clock_rollover(self):
        self.at(300,"working")
        self.at(302)
        self.assertEqual(self.at(303,"thinking"),"thinking")
        self.at(305,"working")
        self.assertEqual(self.at(306,"thinking"),"working")
        self.assertEqual(self.at(299),"idle")
        self.assertEqual(self.at(300,"thinking"),"thinking")

    def test_preview_voice_and_attention_are_immediate(self):
        self.burst()
        live.save(live.FACE,dict(state="thinking",at=312))
        self.assertEqual(self.at(312),"thinking")
        live.save(live.station.STATUS,dict(state="LISTENING",at=317,web=True,attempt=dict(ui=40,duplex=50)))
        self.assertEqual(self.at(318),"thinking")
        live.save(live.station.STATUS,dict(state="SPEAKING",at=319,web=True,attempt=dict(ui=40,duplex=50,signal=75)))
        self.assertEqual(self.at(319),"working")
        live.save(live.station.STATUS,dict(state="DIALING",at=320))
        self.assertEqual(self.at(320),"waiting")
        live.save(live.station.STATUS,{})
        for name in ("waiting","done","interrupted","idle"):
            self.assertEqual(self.at(321,name),name)
        self.assertEqual(self.at(322,"thinking"),"thinking")

    def test_disabling_work_clears_the_hold(self):
        self.burst()
        self.options["workEvents"]=False
        self.assertEqual(self.at(312),"idle")
        self.options["workEvents"]=True
        self.assertEqual(self.at(313,"thinking"),"thinking")

    def test_comparison_is_counters_only(self):
        for i in range(120):
            t=300+i*6
            self.at(t,"working")
            self.at(t+1,"thinking")
            self.at(t+3)
            self.at(t+4.5)
        self.assertEqual(self.feed.pace.counts,dict(raw=239,shown=2))
        self.assertEqual(self.at(t+15.5),"thinking")
        self.assertEqual(self.feed.pace.counts["shown"],3)

    def test_all_work_lifetimes_match_the_live_feed_and_end_without_a_refresh(self):
        for i,(name,seconds) in enumerate((("waiting",150),("working",90),("thinking",90),
                                         ("done",10),("interrupted",15))):
            with self.subTest(name=name):
                start=600+i*200
                self.assertEqual(self.at(start,name),name)
                note=live.load(live.WORK)
                for offset in (0.2,seconds/2,seconds-.01,seconds,seconds+1):
                    now=start+offset
                    expected=name if offset<seconds else "idle"
                    self.assertEqual(live.desired(now,{},{},note),expected)
                    self.assertEqual(self.at(now),expected)
                self.assertIsNone(self.feed.pace.sample)

    def test_waiting_reappears_after_preview_and_is_replaced_by_real_work(self):
        self.at(500,"waiting")
        live.save(live.FACE,dict(state="done",at=587))
        self.assertEqual(self.at(590),"done")
        self.assertEqual(self.at(593),"waiting")
        self.assertEqual(self.at(594,"working"),"working")
        self.assertEqual(self.at(684),"idle")

    def test_invalid_new_data_clears_old_work(self):
        self.burst()
        live.save(live.WORK,dict(state="working",at=False))
        self.assertEqual(self.at(312),"idle")
        self.assertEqual(self.at(313,"thinking"),"thinking")
