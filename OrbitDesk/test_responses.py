"""Elapsed times below are entirely simulated. No live endpoints or profiles."""
import unittest
import json

from OrbitDesk import checkfaces
from OrbitDesk.band.test_health import ack


class ReceiptTimingTests(unittest.TestCase):
    def setUp(self):
        self.t=checkfaces.ResponseTimes()
        self.d={}
        self.t.note(self.d,ack(),11)

    def receive(self,when=11.66,**changes):
        row=dict(seq=17,frames=114,ms=6120,state="working")
        self.t.note(self.d,ack(**dict(row,**changes)),when)

    def test_measures_real_changes_from_the_send_not_the_last_beat(self):
        self.t.sent("working",11.425)
        self.receive(11.66)
        self.assertEqual(self.d,{"responses":dict(count=1,recent_ms=235,max_ms=235)})
        self.t.sent("waiting",11.78)
        self.receive(11.94,seq=18,state="waiting",ms=6410,frames=115)
        self.assertEqual(self.d["responses"],dict(count=2,recent_ms=160,max_ms=235))
        self.assertNotIn("working",json.dumps(self.d))
        self.assertNotIn("waiting",json.dumps(self.d))

    def test_excludes_resends_bad_samples_and_intervening_events(self):
        for change in (dict(state="idle"),dict(phase=2),dict(frames=100),dict(ok=1),dict(seq=19),
                dict(event="light"),dict(event="beat"),dict(event="hide"),dict(event="gap"),
                dict(event="exit"),dict(light="pending"),dict(light="failed"),dict(fail=1),
                dict(pending=1),dict(gap=4),dict(event="resume"),dict(ms=2),dict(v=9),
                dict(ms=27000),dict(reason=2)):
            self.setUp()
            self.t.sent("working",11.425)
            self.receive(**change)
            self.receive(12.0,seq=18)
            self.assertFalse(self.d,change)
        for before,after in ((11.77,11.45),(9,11.62),(11.33,19.34),(38,39)):
            self.setUp()
            self.t.sent("working",before)
            self.receive(after)
            self.assertFalse(self.d)
        for name in ("not a face","thinking"):
            self.setUp()
            self.t.sent(name,11.44)
            self.receive(state=name)
            self.assertFalse(self.d)

    def test_never_pairs_across_start_reset_or_two_requests(self):
        self.t=checkfaces.ResponseTimes()
        self.t.sent("working",10.8)
        self.receive()
        self.assertFalse(self.d)
        self.t.sent("waiting",11.77)
        self.t.sent("done",11.79)
        self.receive(12,seq=18,ms=6430,state="done")
        self.assertFalse(self.d)
        self.t.sent("idle",12.1)
        self.t.reset()
        self.receive(12.3,seq=19,ms=6800,state="idle")
        self.assertFalse(self.d)

    def test_diagnostics_only_keep_three_bounded_values(self):
        show=checkfaces.response_view
        good=dict(count=4,recent_ms=40,max_ms=95)
        self.assertEqual(show(dict(good,raw="private")),good)
        for x in (None,[],dict(good,count=True),dict(good,recent_ms="0"),dict(good,recent_ms=-1),
                  dict(good,max_ms=1),dict(good,max_ms=8001),dict(good,count=0),dict(good,count=2**64)):
            self.assertIsNone(show(x))
