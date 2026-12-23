import unittest
from unittest.mock import patch,Mock
import subprocess
import contextlib
import io
import threading
from pathlib import Path
import tempfile
from OrbitDesk import worker as w


class DockTests(unittest.TestCase):
    def test_initial_single_page_redirect_gets_a_fresh_preflight_before_any_call(self):
        view=w.web.Session()
        view.pipe=Mock()
        view.pipe.command.side_effect=["DIFFERENT_PAGE","CHECKING","READY"]
        with patch.object(w.web.time,"sleep"):
            self.assertEqual(view.ready(26),"READY")
        self.assertEqual([c.args[0] for c in view.pipe.command.call_args_list],["STANDBY","STANDBY","STANDBY"])
        self.assertFalse(view.used)

    def test_triggered_session_must_not_follow_a_redirect_or_retry_a_dial(self):
        view=w.web.Session()
        view.used=True
        view.pipe=Mock()
        view.pipe.command.side_effect=["DIFFERENT_PAGE","READY"]
        with patch.object(w.web.time,"sleep"):
            self.assertEqual(view.ready(3),"DIFFERENT_PAGE")
        view.pipe.command.assert_called_once_with("PREPARE")

    def test_redirect_loop_is_bounded_and_requires_explicit_recheck(self):
        view=w.web.Session()
        view.pipe=Mock()
        view.pipe.command.return_value="DIFFERENT_PAGE"
        with patch.object(w.web.time,"sleep"):
            self.assertEqual(view.ready(26),"DIFFERENT_PAGE")
        self.assertEqual(view.pipe.command.call_count,3)
        self.assertEqual({c.args[0] for c in view.pipe.command.call_args_list},{"STANDBY"})

    def test_dormant_session_never_selects_endpoints_or_grants_media(self):
        view=w.web.Session()
        view.pipe=Mock()
        view.pipe.command.side_effect=["NOT_LOADED","NO_DOT_CALL","CHECKING","READY"]
        with patch.object(w.web.time,"sleep"):
            self.assertEqual(view.ready(26),"READY")
        self.assertEqual([c.args for c in view.pipe.command.call_args_list],[("STANDBY",)]*4)

    def test_wake_does_not_wait_for_a_new_contact_or_retry(self):
        for state in ("DIFFERENT_PAGE","NOT_LOADED","NO_DOT_CALL","IN_USE","AMBIGUOUS","CHECKING"):
            view=w.web.Session()
            view.used=True
            view.pipe=Mock()
            view.pipe.command.side_effect=[state,"READY"]
            with patch.object(w.web.time,"sleep"):
                self.assertEqual(view.ready(3),state)
            view.pipe.command.assert_called_once_with("PREPARE")

    def test_only_a_live_tray_action_can_request_a_manual_call(self):
        for host,expected in [("DotVoice.exe",True),("WebMeter.exe",False)]:
            fake=Mock(stdout=io.BytesIO(b"VIEW 55\nTRAY_CALL\nREADY\n"),stdin=io.BytesIO())
            with patch.object(w.web.subprocess,"Popen",return_value=fake):
                pipe=w.web.Pipe(w.web.HOST/host,"--station")
                pipe.reader.join(1)
                self.assertEqual(pipe.receive(),"VIEW 55")
                self.assertTrue(hasattr(pipe,"tray"))
                self.assertEqual(pipe.tray.is_set(),expected)
                self.assertEqual(pipe.control_source,"TRAY" if expected else None)
                self.assertEqual(pipe.receive(),"READY" if expected else "TRAY_CALL")
                pipe.close()

    def test_one_key_toggle_and_tray_use_the_same_bound_session(self):
        for command,event,expect,lease in (("toggle","first","KEY",["call","hangup"]),
                                          ("none","tray","TRAY",["none","none"]),
                                          ("none","panel","PANEL",["none","none"]),
                                          ("call","first","KEY",["call","none"]),
                                          ("hangup","voice","KEYWORD",["none","hangup"])):
            calls=[]
            report=w.station.Report()
            session=Mock()
            session.open.return_value="READY"
            session.pipe.proc.poll.return_value=None
            session.pipe.tray=threading.Event()
            opts={"key":command,"keyword":"你好星眸","autostart":False}
            @contextlib.contextmanager
            def keys(action,*args,**kwargs):
                calls.append(action)
                hit=threading.Event()
                if len(calls)==1 and event=="first" and action=="call":
                    hit.at=w.web.time.monotonic()
                    hit.set()
                yield hit
            def hear(detector,report,cancel):
                if event in ("tray","panel"):
                    session.pipe.control_source=event.upper()
                    session.pipe.tray.set()
                return "PAUSED" if cancel() else ("KEYWORD" if event=="voice" else "ROTATE")
            with tempfile.TemporaryDirectory() as home,patch.object(w.station,"END_CALL",Path(home)/"stop"),patch.object(w.station,"paused",return_value=False),patch.object(w.station,"listen",side_effect=hear),patch.object(w.station.Report,"mark"),patch.object(w.web,"Session",return_value=session),patch.object(w.web,"settings",return_value=opts),patch.object(w.web,"key_listener",keys),patch.object(w.web,"dial",return_value="ENDED") as dial:
                w.station.web_round(Mock(),report,opts)
                self.assertEqual(calls,lease)
                dial.assert_called_once()
                self.assertEqual(dial.call_args.args[3],expect)
                session.close.assert_called_once()

    def test_meter_ignores_only_its_own_proven_silent_sibling_output(self):
        code=(w.web.HOST/"WebMeter.cs").read_text("utf8")
        self.assertIn("IsKeySibling",code)
        self.assertIn("dock && !capture",code)
        self.assertIn("DockKeys.exe",code)
        self.assertIn("SameParent",code)

    def test_recovery_requires_explicit_boolean_preference(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(w.web,"HOME",Path(tmp)),patch.object(w,"SETTINGS",Path(tmp)/"settings.json"):
            opts=w.read_settings()
            self.assertFalse(opts.get("reconnect",False))
            self.assertFalse(w.handle({"action":"settings","args":dict(opts,reconnect=1)})["ok"])
            self.assertTrue(w.handle({"action":"settings","args":dict(opts,reconnect=True)})["ok"])
            self.assertTrue(w.read_settings()["reconnect"])
            self.assertTrue(w.handle({"action":"settings","args":opts})["ok"])
            self.assertFalse(w.read_settings().get("reconnect",False))

    def test_detach_only_after_local_consent_and_when_not_in_use(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)/"OrbitDesk";(home/"Dot").mkdir(parents=True)
            legacy=Path(tmp)/"OrbitMimi";legacy.mkdir()
            current=home/"Dot"/"choice.v2";old=legacy/"mimi.v1"
            current.touch();old.touch();(legacy/"WebView").mkdir()
            with patch.object(w.web,"HOME",home),patch.object(w.station,"LOCK",home/"lock"),patch.object(w.station,"ROOT",home):
                self.assertFalse(w.handle(dict(action="unbindDot",args={}))["ok"])
                self.assertTrue(current.exists() and old.exists())
                with w.station.local.exclusive(w.station.LOCK):
                    self.assertFalse(w.handle(dict(action="unbindDot",args={"confirmed":True}))["ok"])
                self.assertTrue(current.exists() and old.exists())
                self.assertTrue(w.handle(dict(action="unbindDot",args={"confirmed":True}))["ok"])
                self.assertFalse(w.web.BIND.is_file() or current.exists() or old.exists())
                self.assertTrue((legacy/"WebView").is_dir())

    @patch.object(w.docks,"chosen",return_value="01AF")
    @patch.object(w.docks,"configure",return_value="01AF")
    def test_manual_reconnect_is_selected_dock_only(self,configure,chosen):
        for rc,want in [(0,None),(3,"NO_DOCK_PAIR"),(4,"DOCK_OFFLINE"),(5,"DEFAULT_CHANGED")]:
            d=Mock(returncode=rc,stdout=b"private sample")
            with patch.object(w.subprocess,"run",return_value=d) as run:
                result=w.handle(dict(action="reconnect",args={}))
                self.assertEqual(result["ok"],rc==0)
                self.assertEqual(result.get("error"),want)
                self.assertNotIn("private",str(result))
                self.assertTrue(run.called)
                self.assertTrue(str(run.call_args.args[0][0]).endswith("DockReconnect.exe"))
                self.assertEqual(run.call_args.args[0][1:],["--connect"])
        with patch.object(w.subprocess,"run") as run:
            self.assertFalse(w.handle(dict(action="reconnect",args={"address":"another"}))["ok"])
            run.assert_not_called()

    @patch.object(w.docks,"chosen",return_value="01AF")
    @patch.object(w.docks,"configure",return_value="01AF")
    def test_reconnect_failure_does_not_spawn_a_second_connection(self,configure,chosen):
        with patch.object(w.subprocess,"run",side_effect=subprocess.TimeoutExpired([],25)) as run:
            self.assertEqual(w.handle(dict(action="reconnect"))["error"],"TIMEOUT")
            self.assertEqual(run.call_count,1)

    def test_drop_request_only_once_after_stable_online_period(self):
        gate=getattr(w.station,"ReconnectGate",None)
        self.assertIsNotNone(gate)
        gate=gate()
        # Do not attempt to turn on a device that has never been connected.
        self.assertFalse(gate.check(0,"DOCK_OFFLINE"))
        self.assertFalse(gate.check(1,"LOCAL_KEYWORD"))
        self.assertFalse(gate.check(61,"LOCAL_KEYWORD"))
        self.assertFalse(gate.check(62,"DOCK_OFFLINE"))
        self.assertFalse(gate.check(70,"DOCK_OFFLINE"))
        self.assertTrue(gate.check(80,"DOCK_OFFLINE"))
        self.assertFalse(gate.check(1200,"DOCK_OFFLINE"))
        self.assertFalse(gate.check(1201,"LOCAL_KEYWORD"))
        self.assertFalse(gate.check(1262,"LOCAL_KEYWORD"))
        self.assertFalse(gate.check(1263,"DOCK_OFFLINE"))
        self.assertTrue(gate.check(1287,"DOCK_OFFLINE"))

    def test_lock_or_conflict_cancels_auto_reconnect(self):
        for state in ("LOCKED","MIC_BUSY","AUDIO_BUSY","CHECK_DEFAULT_OUTPUT","NO_METER"):
            gate=getattr(w.station,"ReconnectGate",None)
            self.assertIsNotNone(gate)
            gate=gate()
            for t,event in [(0,"LOCAL_KEYWORD"),(60,"LOCAL_KEYWORD"),(61,"DOCK_OFFLINE"),(62,state),(80,"DOCK_OFFLINE"),(150,"DOCK_OFFLINE")]:
                self.assertFalse(gate.check(t,event))
