"""Manual standby and local trigger contracts. All microphone and web helpers are doubles."""
import json
import queue
from contextlib import contextmanager, nullcontext
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock,patch

from OrbitDesk import worker as w

s=w.station
web=w.web
def sample(**extra):
    return dict(dict(unlocked=True,ok=True,dock_mics=1,dock_speakers=1,dock_roles=0,
        dock_capture=False,dock_render=False,dock_audible=False,other_capture=False,
        other_render=False,foreign_capture=False,foreign_render=False),**extra)


class StandbyTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        def fake(ctx):
            active=ctx.start()
            self.addCleanup(ctx.stop)
            return active
        fake(patch.multiple(s,**{k:self.folder/k for k in ("LOCK","OFF","HANDOFF","STATUS","END_CALL")}))
        fake(patch.object(s,"ROOT",self.folder))
        fake(patch.multiple(s.call,STOP=self.folder/"call-stop",LOCK=self.folder/"call-lock"))
        fake(patch.object(w,"SETTINGS",self.folder/"settings.json"))
        fake(patch.object(web,"HOME",self.folder))
        fake(patch.object(w.docks,"configure",return_value="01AF"))
        fake(patch.object(w.live,"WORK",self.folder/"work.json"))
        self.mic=fake(patch.object(s.call,"child",side_effect=AssertionError("no capture or media key child")))
        self.web=fake(patch.object(web,"Session"))
        self.dial=fake(patch.object(web,"dial",return_value="ENDED"))
        self.snap=fake(patch.object(s.call,"snapshot",return_value=sample()))
        self.r=s.Report()
        self.options=dict(key="none",keyword="你好青禾",autostart=False,quietStandby=True)

    def test_settings_preserve_explicit_quiet_mode_only(self):
        for invalid in (0,1,"on",None,[]):
            self.assertFalse(w.handle(dict(action="settings",args=dict(self.options,quietStandby=invalid)))["ok"])
        self.assertTrue(w.handle(dict(action="settings",args=self.options))["ok"])
        self.assertEqual(w.read_settings(),self.options)
        self.assertTrue(web.settings()["quietStandby"])
        self.assertTrue(w.handle(dict(action="settings",args={k:v for k,v in self.options.items() if k!="quietStandby"}))["ok"])
        self.assertNotIn("quietStandby",w.read_settings())

    def test_broken_settings_never_authorize_new_input_or_hotkeys(self):
        for bad in ("{","[]","null",json.dumps(dict(self.options,keyword="")),
                    json.dumps(dict(self.options,key="call",autostart=True,quietStandby=1)),
                    json.dumps(dict(self.options,strictWake="false")),json.dumps(dict(self.options,nearWord="x")),
                    json.dumps(dict(self.options,unexpected=True)),
                    json.dumps(self.options)[:-1]+',"quietStandby":false}'):
            w.SETTINGS.write_text(bad,"utf-8")
            self.assertTrue(web.settings().get("_invalid"),bad[:15])
            self.assertTrue(w.read_settings()["quietStandby"])
            self.assertFalse(w.read_settings()["autostart"])
            self.assertEqual(w.read_settings()["key"],"none")
        with patch.object(web.BIND,"is_file",return_value=True),\
             patch.object(s.local,"native_busy",return_value=False),\
             patch.object(s,"delay",side_effect=lambda *_:s.OFF.touch()),\
             patch("OrbitDesk.voice.kws.Detector",side_effect=AssertionError("no decoder")):
            s.standby(self.r)
        self.assertEqual(self.r.last_result,"SETTINGS_UNAVAILABLE")
        self.web.assert_not_called()
        self.mic.assert_not_called()
        self.dial.assert_not_called()

    def test_losing_quiet_settings_during_standby_cannot_restart_the_mic(self):
        w.SETTINGS.write_text(json.dumps(self.options),"utf8")
        def hold(model,report,options):
            self.assertIsNone(model)
            w.SETTINGS.unlink()
            return "PAUSED"
        def delay(*_):
            if self.r.state=="SETTINGS_UNAVAILABLE":s.OFF.touch()
        with patch.object(web.BIND,"is_file",return_value=True),\
             patch.object(s.local,"native_busy",return_value=False),patch.object(s,"web_round",side_effect=hold) as listen,\
             patch.object(s,"delay",side_effect=delay),patch("OrbitDesk.voice.kws.Detector",side_effect=AssertionError("no decoder")):
            s.standby(self.r)
        listen.assert_called_once()
        self.assertEqual(self.r.last_result,"SETTINGS_UNAVAILABLE")
        self.mic.assert_not_called()

    def test_quiet_standby_checks_device_and_does_not_open_the_microphone(self):
        for row,result in ((sample(),"PAUSED"),(sample(foreign_capture=True),"MIC_BUSY"),
                            (sample(dock_speakers=0),"DOCK_OFFLINE"),(sample(unlocked=False),"LOCKED"),
                            (sample(dock_roles=1),"PAUSED"),(sample(unresolved_roles=7),"PAUSED")):
            q=queue.Queue()
            q.put((s.NOW(),row))
            with patch.object(s,"meter",return_value=nullcontext(q)) as meter:
                self.assertEqual(s.quiet_wait(self.r,lambda:q.empty()),result)
                meter.assert_called_once_with(None)
        self.assertEqual(self.r.state,"BUTTON_READY")
        self.mic.assert_not_called()
        self.dial.assert_not_called()
        self.assertFalse(self.r.hits)

    def test_a_running_quiet_station_cannot_be_switched_to_open_mic(self):
        self.assertTrue(w.handle(dict(action="settings",args=self.options))["ok"])
        with patch.object(s,"running",return_value=True):
            self.assertTrue(w.handle(dict(action="settings",args=dict(self.options,key="face")))["ok"])
            normal={k:v for k,v in self.options.items() if k!="quietStandby"}
            self.assertEqual(w.handle(dict(action="settings",args=normal)).get("error"),"STOP_FIRST")
            self.assertTrue(w.read_settings().get("quietStandby"))

    def test_expired_press_does_not_call_or_switch_face(self):
        choice=dict(self.options,key="call")
        session=self.web.return_value
        session.open.return_value="READY"
        session.pipe.proc.poll.return_value=None
        session.pipe.tray=threading.Event()
        pressed=threading.Event()
        pressed.set()
        pressed.at=web.time.monotonic()-3.5
        with patch.object(web,"key_listener",return_value=nullcontext(pressed)),\
                patch.object(s,"quiet_wait",return_value="PAUSED"),patch.object(web,"settings",return_value=choice):
            self.assertEqual(s.web_round(None,self.r,choice),"PAUSED")
            self.dial.assert_not_called()

    def test_normal_web_session_can_use_tray_or_key_without_keyword(self):
        for action,trigger in (("none","TRAY"),("toggle","KEY")):
            choice=dict(self.options,key=action)
            session=self.web.return_value
            session.open.return_value="READY"
            session.pipe.proc.poll.return_value=None
            session.pipe.tray=threading.Event()
            session.pipe.control_source=trigger
            pressed=threading.Event()
            def quiet(report,cancel):
                self.assertFalse(cancel())
                pressed.at=web.time.monotonic()
                (pressed if trigger=="KEY" else session.pipe.tray).set()
                self.assertTrue(cancel())
                return "PAUSED"
            self.dial.reset_mock()
            with patch.object(web,"key_listener",side_effect=lambda action:nullcontext(pressed if action!="hangup" else threading.Event())),\
                    patch.object(s,"quiet_wait",side_effect=quiet),patch.object(s,"listen") as listen,\
                    patch.object(web,"settings",return_value=choice):
                self.assertEqual(s.web_round(None,self.r,choice),"KEYWORD")
                listen.assert_not_called()
                self.dial.assert_called_once()
                self.assertEqual(self.dial.call_args[0][-1],trigger)
                self.assertFalse(self.dial.call_args[0][2]())
        self.mic.assert_not_called()

    def test_no_dial_on_conflict_or_if_user_changes_mode_before_release(self):
        session=self.web.return_value
        session.open.return_value="READY"
        session.pipe.proc.poll.return_value=None
        session.pipe.tray=threading.Event()
        def conflict(report,cancel):
            session.pipe.tray.set()
            return "LOCKED"
        with patch.object(s,"quiet_wait",side_effect=conflict),patch.object(web,"settings",return_value=self.options):
            self.assertEqual(s.web_round(None,self.r,self.options),"LOCKED")
        self.dial.assert_not_called()
        with patch.object(s,"quiet_wait",return_value="PAUSED"),patch.object(web,"settings",return_value=dict(self.options,quietStandby=False)):
            self.assertEqual(s.web_round(None,self.r,self.options),"PAUSED")
        self.dial.assert_not_called()

    def test_a_new_quiet_session_does_not_construct_a_keyword_model(self):
        opts=self.options
        def check(model,report,options):
            self.assertIsNone(model)
            self.assertEqual(options,opts)
            s.OFF.touch()
            return "PAUSED"
        with patch.object(web,"settings",return_value=opts),patch.object(web.BIND,"is_file",return_value=True),\
             patch.object(s.local,"native_busy",return_value=False),patch.object(s,"web_round",side_effect=check),\
             patch.object(s,"delay"),patch("OrbitDesk.voice.kws.Detector",side_effect=AssertionError("no decoder")):
            s.standby(self.r)
        self.mic.assert_not_called()
        self.dial.assert_not_called()

    def test_sensitive_wake_refreshes_while_preserving_the_keyword(self):
        opts=dict(self.options,quietStandby=False,nearWord="你好青松")
        for invalid in (0,1,None,"yes",[]):
            with self.assertRaises(w.Refused):w.validate_settings(dict(opts,sensitiveWake=invalid))
        with self.assertRaises(w.Refused):w.validate_settings(dict(opts,sensitiveWake=True,strictWake=True))
        self.assertTrue(w.handle(dict(action="settings",args=dict(opts,sensitiveWake=True)))["ok"])
        self.assertTrue(w.read_settings().get("sensitiveWake"))
        seen=[]
        def check(model,report,options):
            self.assertIsInstance(model,s.WakeSlot)
            seen.append(model.generation().mode)
            if len(seen)==1:opts["sensitiveWake"]=True
            else:s.OFF.touch()
            return "PAUSED"
        with patch.object(web,"settings",side_effect=lambda:dict(opts)),patch.object(web.BIND,"is_file",return_value=True),\
             patch.object(s.local,"native_busy",return_value=False),patch.object(s,"web_round",side_effect=check),\
             patch.object(s,"delay"),patch("OrbitDesk.voice.kws.Detector",side_effect=[Mock(mode="base",on_activity=None),Mock(mode="sensitive",on_activity=None)]) as build:
            s.standby(self.r)
        self.assertEqual(seen,["base","sensitive"])
        build.assert_called_with("你好青禾",near_word="你好青松",sensitive=True)
        self.mic.assert_not_called()
        self.dial.assert_not_called()

    def test_stricter_wake_is_opt_in_and_rebuilds_when_only_setting_changes(self):
        opts=dict(self.options,quietStandby=False,nearWord="你好青松")
        w.validate_settings(dict(opts,strictWake=True))
        for invalid in (0,1,None,"true",[]):
            with self.assertRaises(w.Refused):w.validate_settings(dict(opts,strictWake=invalid))
        self.assertTrue(w.handle(dict(action="settings",args=dict(opts,strictWake=True)))["ok"])
        self.assertIs(w.read_settings()["strictWake"],True)
        self.assertTrue(w.handle(dict(action="settings",args=opts))["ok"])
        self.assertNotIn("strictWake",w.read_settings())
        seen=[]
        def check(model,report,options):
            self.assertIsInstance(model,s.WakeSlot)
            seen.append(model.generation().mode)
            if len(seen)==1:opts["strictWake"]=True
            else:s.OFF.touch()
            return "PAUSED"
        with patch.object(web,"settings",side_effect=lambda:dict(opts)),patch.object(web.BIND,"is_file",return_value=True),\
             patch.object(s.local,"native_busy",return_value=False),patch.object(s,"web_round",side_effect=check),\
             patch.object(s,"delay"),patch("OrbitDesk.voice.kws.Detector",side_effect=[Mock(mode="base",on_activity=None),Mock(mode="reduced",on_activity=None)]) as build:
            s.standby(self.r)
        self.assertEqual(seen,["base","reduced"])
        build.assert_called_with("你好青禾",near_word="你好青松",strict=True)
        self.mic.assert_not_called()
        self.dial.assert_not_called()


if __name__=="__main__":unittest.main()
