"""No real account, process, audio device or invocation of a dial command."""
from pathlib import Path
import io
import tempfile
import threading
from unittest import TestCase
from unittest.mock import Mock,patch
from OrbitDesk import worker as w

s=w.station
web=w.web

def sample(**extra):
    return dict(dict(unlocked=True,ok=True,dock_mics=1,dock_speakers=1,dock_roles=0,
        dock_capture=False,dock_render=False,dock_audible=False,other_capture=False,
        other_render=False,foreign_capture=False,foreign_render=False),**extra)


class PanelTests(TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder=Path(temp.name)
        def fake(ctx):
            active=ctx.start()
            self.addCleanup(ctx.stop)
            return active
        fake(patch.multiple(s,**{k:folder/k for k in ("LOCK","OFF","HANDOFF","STATUS","END_CALL")}))
        fake(patch.object(s,"ROOT",folder))
        fake(patch.multiple(s.call,STOP=folder/"stop",LOCK=folder/"call-lock"))
        fake(patch.object(web,"HOME",folder))
        self.mic=fake(patch.object(s,"listen",side_effect=AssertionError("no keyword session")))
        self.child=fake(patch.object(s.call,"child",side_effect=AssertionError("no key listener")))
        fake(patch.object(web,"Pipe",side_effect=AssertionError("unexpected process")))
        self.bound=fake(patch.object(web,"BIND"))
        self.bound.is_file.return_value=True
        self.session=fake(patch.object(web,"Session"))
        self.target=self.session.return_value
        self.target.open.return_value="READY"
        self.target.pipe.proc.poll.return_value=None
        self.target.pipe.tray=threading.Event()
        self.target.pipe.control_source=None
        self.wait=fake(patch.object(s,"quiet_wait",return_value="PANEL_TIMEOUT"))
        self.dial=fake(patch.object(web,"dial",return_value="ENDED"))
        self.snap=fake(patch.object(s.call,"snapshot",return_value=sample()))
        self.options=dict(key="toggle",keyword="你好星眸",autostart=True)
        fake(patch.object(web,"settings",return_value=self.options))

    def test_open_or_timeout_alone_never_calls(self):
        s.OFF.touch()
        s.panel()
        self.assertTrue(s.OFF.exists())
        self.assertFalse(s.running())
        self.dial.assert_not_called()
        self.target.close.assert_called_once()
        self.session.assert_called_once_with(panel=True)
        self.assertEqual(s.status()["last_result"],"PANEL_TIMEOUT")
        self.assertEqual(s.status()["state"],"OFF")
        self.assertFalse(s.END_CALL.exists())

    def test_only_click_explicitly_releases_a_single_call(self):
        s.OFF.touch()
        def manual(report,cancel,**kwargs):
            self.assertTrue(s.running() and s.status()["panel_only"])
            self.assertTrue(s.OFF.exists())
            self.assertFalse(cancel())
            self.target.pipe.control_source="PANEL"
            self.target.pipe.tray.set()
            self.assertTrue(cancel())
            return "PAUSED"
        def dial(session,report,stop,source):
            self.assertEqual(source,"PANEL")
            self.assertFalse(stop())
            report.trigger(source)
            s.main("hangup")
            self.assertTrue(stop())
            return "ENDED"
        self.wait.side_effect=manual
        self.dial.side_effect=dial
        s.panel()
        self.dial.assert_called_once()
        self.assertTrue(s.OFF.exists())
        self.assertEqual(s.status()["panel_hits"],1)
        self.assertEqual(s.status()["last_trigger"],"PANEL")
        self.assertEqual(s.status()["last_result"],"ENDED")
        self.assertFalse(s.running())

    def test_wrong_source_stop_timeout_or_missing_web_never_releases(self):
        def tray(report,cancel,**kwargs):
            self.target.pipe.control_source="TRAY"
            self.target.pipe.tray.set()
            return "PAUSED"
        self.wait.side_effect=tray
        s.panel()
        self.dial.assert_not_called()
        self.assertFalse(s.OFF.exists())
        self.target.pipe.tray.clear()
        def cancel(report,check,**kwargs):
            self.target.pipe.control_source="PANEL"
            self.target.pipe.tray.set()
            s.main("hangup")
            return "PAUSED"
        self.wait.side_effect=cancel
        s.panel()
        self.dial.assert_not_called()
        self.target.open.return_value="NO_DOT_CALL"
        s.panel()
        self.dial.assert_not_called()
        self.assertEqual(s.status()["last_result"],"NO_DOT_CALL")

    def test_no_panel_for_missing_binding_changed_route_or_existing_session(self):
        self.bound.is_file.return_value=False
        s.panel()
        self.bound.is_file.return_value=True
        for change in (dict(unlocked=False),dict(foreign_capture=True),dict(dock_roles=1),dict(dock_mics=0)):
            self.snap.return_value=sample(**change)
            s.panel()
        self.snap.return_value=sample()
        with s.local.exclusive(s.LOCK):
            s.panel()
        self.dial.assert_not_called()
        self.session.assert_not_called()
        self.assertFalse(s.OFF.exists())

    def test_no_public_call_command(self):
        with patch.object(w.subprocess,"Popen") as proc:
            for command in ("call","dial","dialDot","panel","openPanel","callPanel","manual","trigger"):
                self.assertFalse(w.handle(dict(action=command,args={"confirmed":True}))["ok"])
            proc.assert_not_called()

    def test_first_control_signal_cannot_be_overwritten_or_forwarded_by_meter(self):
        # Cover the actual child-pipe reader with a fake stdout stream.
        from OrbitDesk.voice.web import HOST
        for exe,opt,expected in (("DotVoice.exe","--panel",True),("DotVoice.exe","--station",True),
                                 ("WebMeter.exe","--panel",False),("DotVoice.exe","--setup",False)):
            data=b"VIEW 143\nPANEL_CALL\nTRAY_CALL\nREADY\n"
            child=Mock(stdout=io.BytesIO(data),stdin=io.BytesIO())
            with patch.object(web.subprocess,"Popen",return_value=child):
                channel=self.real_pipe(HOST/exe,opt)
                channel.reader.join(1)
                self.assertEqual(channel.receive(),"VIEW 143")
                self.assertEqual(channel.tray.is_set(),expected)
                self.assertEqual(channel.control_source,"PANEL" if expected else None)
                self.assertEqual(channel.receive(),"READY" if expected else "PANEL_CALL")
                channel.close()

    def test_no_stale_or_forged_user_intent(self):
        session=Mock(used=False)
        session.pipe.tray.is_set.return_value=True
        report=s.Report()
        with patch.object(web.time,"monotonic",return_value=120):
            for trigger,seen,at in [("PANEL","PANEL",112),("PANEL","TRAY",119),("TRAY","PANEL",119),
                                    ("PANEL","PANEL",121),("TRAY","TRAY",0)]:
                session.pipe.tray_at=at
                session.pipe.control_source=seen
                self.assertEqual(self.dial_real(session,report,lambda:False,trigger),"STALE")
            self.assertFalse(session.used)
            session.ready.assert_not_called()

    dial_real=staticmethod(web.dial)
    real_pipe=web.Pipe
