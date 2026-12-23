"""Unit tests of the read-only trial observer. Nothing is dialled."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from OrbitDesk.qa.call_trial import Trial, load_fresh, run
from OrbitDesk.voice import station


def base(**extra):
    return dict(dict(at=100,hits=2,key_hits=0,tray_hits=0,panel_hits=0,prepared=2,
                     duplex=2,output_signal=2,last_trigger="KEYWORD",web=True,
                     key_status="READY",key_action="call",panel_only=False,
                     call_ui_and_audio=True,state="LOCAL_KEYWORD",
                     attempt=dict(dial=50,capture=100,ui=600,duplex=300,signal=750,finish=5500,result="ENDED")),**extra)


def active(**extra):
    return base(**dict(dict(at=105,hits=3,prepared=3,duplex=3,output_signal=3,
                 state="SPEAKING",attempt=dict(dial=200,capture=610,duplex=620,ui=830,signal=990)),**extra))


class TrialTest(unittest.TestCase):
    def start(self, **kwargs):
        t=Trial("KEYWORD")
        self.assertEqual(t.feed(base(**kwargs),100)["step"],"READY")
        return t

    def test_offline_and_stale_not_ready(self):
        t=Trial("KEYWORD")
        for row in (base(state="DOCK_OFFLINE"),base(web=False),base(at=200),base(at=0),
                    base(at=True),None,{},base(hits=False),base(state="SPEAKING")):
            self.assertEqual(t.feed(row,100)["step"],"WAIT")
        self.assertFalse(t.verdict()["signal_confirmed"])

    def test_previous_success_is_never_a_pass(self):
        t=self.start()
        self.assertEqual(t.feed(base(at=110),110)["step"],"READY")
        self.assertEqual(t.timeout()["step"],"NO_TRIGGER")
        self.assertFalse(t.verdict()["signal_confirmed"])

    def test_one_signal_then_clean_close(self):
        t=self.start()
        self.assertEqual(t.feed(active(),105)["step"],"SIGNAL")
        self.assertFalse(t.done)
        self.assertEqual(t.feed(active(at=109,attempt=dict(active()["attempt"],finish=4000,result="ENDED"),
                                       state="ENDED"),109)["step"],"COMPLETE")
        self.assertTrue(t.done)
        self.assertTrue(t.verdict()["signal_confirmed"])
        self.assertEqual(t.verdict()["timing_ms"]["signal"],990)

    def test_mid_call_timeout_and_failure_never_count_as_clean_close(self):
        for reason in ("MEDIA_LOST","ROUTE_CONFLICT","HOST_TIMEOUT"):
            t=self.start()
            v=t.feed(active(state=reason,attempt=dict(active()["attempt"],finish=1210,result=reason)),105)
            self.assertEqual(v["step"],"INTERRUPTED")
            self.assertTrue(v["signal_confirmed"])
            self.assertFalse(v["clean_end"])
        t=self.start()
        t.feed(active(),105)
        self.assertEqual(t.timeout()["step"],"OPEN_AT_CUTOFF")
        self.assertFalse(t.verdict()["clean_end"])

    def test_trigger_only_or_no_output_is_inconclusive(self):
        t=self.start()
        v=t.feed(active(state="KEYWORD",prepared=2,duplex=2,output_signal=2,
                        call_ui_and_audio=False,attempt={}),105)
        self.assertEqual(v["step"],"TRIGGER")
        v=t.feed(active(state="LISTENING",output_signal=2,call_ui_and_audio=False,
                        attempt=dict(dial=200,ui=830,duplex=620,capture=610)),106)
        self.assertEqual(v["step"],"DUPLEX")
        v=t.feed(active(state="ENDED",output_signal=2,call_ui_and_audio=False,
                        attempt=dict(dial=200,ui=830,duplex=620,capture=610,finish=1100,result="ENDED")),107)
        self.assertEqual(v["step"],"NO_PROOF")
        self.assertFalse(v["signal_confirmed"])

    def test_ui_and_meter_are_independently_needed(self):
        t=self.start()
        no_ui={k:v for k,v in active()["attempt"].items() if k!="ui"}
        self.assertFalse(t.feed(active(attempt=no_ui,call_ui_and_audio=False),105)["signal_confirmed"])
        self.assertTrue(t.feed(active(),106)["signal_confirmed"])
        t=self.start()
        self.assertFalse(t.feed(active(call_ui_and_audio=False),105)["signal_confirmed"])

    def test_source_and_counter_consistency(self):
        for row in (active(hits=4),active(tray_hits=1),active(key_hits=1),active(panel_hits=1),
                    active(last_trigger="PANEL"),active(prepared=4),active(duplex=2),
                    active(hits=1),active(output_signal=2),active(at=99),active(web=False)):
            with self.subTest(row=row):
                t=self.start()
                self.assertEqual(t.feed(row,105)["step"],"INVALIDATED")
                self.assertFalse(t.verdict()["signal_confirmed"])

    def test_simultaneous_button_and_voice_are_not_merged(self):
        t=self.start()
        t.feed(active(),105)
        t.feed(active(at=106,key_hits=1,last_trigger="KEY"),106)
        self.assertEqual(t.verdict()["step"],"INVALIDATED")
        self.assertFalse(t.verdict()["signal_confirmed"])

    def test_key_trial_requires_the_selected_key(self):
        t=Trial("KEY")
        for row in (base(key_action="face"),base(key_status="WAIT_MEDIA")):
            self.assertEqual(t.feed(row,100)["step"],"WAIT")
        self.assertEqual(t.feed(base(state="BUTTON_READY"),100)["step"],"READY")
        self.assertTrue(t.feed(active(last_trigger="KEY",hits=2,key_hits=1),105)["signal_confirmed"])

    def test_panel_and_tray_explicit(self):
        for trigger,field in (("PANEL","panel_hits"),("TRAY","tray_hits")):
            t=Trial(trigger)
            start=base(state="PANEL_READY" if trigger=="PANEL" else "LOCAL_KEYWORD",
                       panel_only=trigger=="PANEL")
            self.assertEqual(t.feed(start,100)["step"],"READY")
            row=active(hits=2,last_trigger=trigger,panel_only=trigger=="PANEL",**{field:1})
            self.assertEqual(t.feed(row,105)["step"],"SIGNAL")

    def test_malformed_order_or_missing_clock_fails_closed(self):
        for attrs in (dict(signal=1),dict(capture=False),dict(duplex=600),dict(ui=-1),
                      dict(finish=10,result="ENDED"),dict(dial=3000000),dict(result="private"),
                      dict(finish=4000),dict(signal=90000)):
            t=self.start()
            self.assertEqual(t.feed(active(attempt=dict(active()["attempt"],**attrs)),105)["step"],"INVALIDATED")
        t=self.start()
        t.feed(active(),105)
        self.assertEqual(t.feed(active(at=106,attempt=dict(active()["attempt"],signal=1100)),106)["step"],"INVALIDATED")

    def test_heartbeat_expiration_does_not_bridge_outage(self):
        t=self.start()
        self.assertEqual(t.feed(None,108)["step"],"READY")
        self.assertEqual(t.feed(None,118)["step"],"INVALIDATED")
        self.assertFalse(t.feed(active(at=119),119)["signal_confirmed"])
        t=self.start()
        self.assertEqual(t.feed(active(at=130),130)["step"],"INVALIDATED")

    def test_no_passthrough_data(self):
        t=self.start()
        row=active(state="private",device="private",attempt=dict(private="private",**active()["attempt"]))
        self.assertNotIn("private",json.dumps(t.feed(row,105)))
        self.assertNotIn("private",json.dumps(Trial("KEYWORD").feed(base(state="private"),100)))
        with self.assertRaises(ValueError):Trial("private")

    def test_read_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"status"
            self.assertIsNone(load_fresh(p,100))
            for raw in (b"{}",b"[]",b"\xff",b"x"*18000,json.dumps(base(at=20)).encode()):
                p.write_bytes(raw)
                self.assertIsNone(load_fresh(p,100))
            p.write_text(json.dumps(base()),"utf8")
            self.assertEqual(load_fresh(p,100)["at"],100)

    def test_actual_writer_never_needs_hardware(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"status.json"
            t=Trial("KEYWORD")
            with patch.object(station,"STATUS",p),patch.object(station,"NOW") as now,patch.object(station.time,"time") as wall:
                a=station.Report()
                a.web=True
                now.return_value=100.0
                wall.return_value=100
                a.mark("LOCAL_KEYWORD")
                self.assertEqual(t.feed(load_fresh(p,100),100)["step"],"READY")
                a.trigger("KEYWORD")
                self.assertEqual(t.feed(load_fresh(p,100),100)["step"],"TRIGGER")
                a.prepared=1
                for key,offset in (("dial",.8),("capture",.9),("duplex",.95),("ui",1),("signal",1.1)):
                    now.return_value=100+offset
                    a.observe(key)
                wall.return_value=101
                a.duplex=a.heard=1
                a.ui_ok=True
                a.mark("SPEAKING")
                self.assertEqual(t.feed(load_fresh(p,101),101)["step"],"SIGNAL")
                wall.return_value=102
                now.return_value=102
                a.finish("STOPPED")
                a.mark("STOPPED")
                self.assertEqual(t.feed(load_fresh(p,102),102)["step"],"COMPLETE")


if __name__=="__main__":unittest.main()
