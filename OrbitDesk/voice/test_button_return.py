"""End a confirmed button call without speeding up cancellations or KWS."""
from contextlib import ExitStack
from pathlib import Path
import subprocess
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock
from OrbitDesk.voice import station as s, web
from OrbitDesk import docks

BASE=dict(ok=True,dock_mics=1,dock_speakers=1,unlocked=True,dock_roles=0,
          foreign_capture=False,foreign_render=False,other_capture=False,other_render=False,
          dock_capture=False,dock_render=False,dock_audible=False)
POINTS=dict(dial=87,capture=220,duplex=325,ui=810,signal=922,finish=1143,result="STOPPED")


class QuietReturn(unittest.TestCase):
    def setUp(self):
        stack=ExitStack();self.addCleanup(stack.close)
        self.folder=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        def sub(obj,name,value):stack.enter_context(patch.object(obj,name,value))
        for k in ("OFF","HANDOFF","STATUS","END_CALL"):sub(s,k,self.folder/k)
        sub(s.call,"STOP",self.folder/"native-stop")
        self.clock=30.
        sub(s,"NOW",lambda:self.clock)
        def advance(t):self.clock+=t
        sub(s.time,"sleep",advance)
        self.choice=dict(key="toggle",quietStandby=True)
        self.current=dict(self.choice)
        self.host=SimpleNamespace(key_stop_at=29.8,verified=True,used=True,panel=False,
            released=False,revision=("fixed",),unchanged=lambda:True,pipe=SimpleNamespace(clean_exit=True))
        self.r=s.Report()
        self.r.web=True;self.r.last_trigger="KEY";self.r.ui_ok=True
        self.r.attempt=dict(POINTS,end_source="KEY");self.r.last_result="STOPPED"
        self.snap=Mock(return_value=dict(BASE))
        sub(s.call,"snapshot",self.snap)
        sub(web.BIND,"is_file",lambda:True)
        sub(web,"settings",lambda:dict(self.current))
        sub(docks,"same_selection",lambda home:True)
        sub(s.local,"native_busy",lambda:False)

    def valid(self):return s.confirm_key_return(self.host,self.r,self.choice)

    def test_only_two_fresh_checks_may_shorten_the_pause(self):
        self.assertIs(self.valid(),True)
        self.assertEqual(self.snap.call_count,2)
        self.assertGreaterEqual(self.clock-30,.19)
        self.assertTrue(.5<=s.retry_delay("KEY_REARM","STOPPED")<=1)
        self.assertEqual(s.retry_delay("KEYWORD","STOPPED"),4)
        self.assertEqual(s.retry_delay("KEY_REARM","ROUTE_CONFLICT"),4)

    def test_quiet_toggle_only(self):
        for changes in (dict(quietStandby=False),dict(quietStandby=1),dict(key="hangup"),dict(key="call"),dict(_invalid=True)):
            with patch.dict(self.choice,changes),patch.dict(self.current,changes):
                self.assertFalse(self.valid())
        self.current.update(other=True)
        self.assertFalse(self.valid())
        self.snap.assert_not_called()

    def test_block_any_change_or_incomplete_result(self):
        for k,v in dict(panel_only=True,web=False,last_trigger="KEYWORD",ui_ok=False,last_result="ENDED",started_at=29.9).items():
            with patch.object(self.r,k,v):self.assertFalse(self.valid(),k)
        for k in self.r.attempt:
            with patch.object(self.r,'attempt',{n:v for n,v in self.r.attempt.items()if n!=k}):
                self.assertFalse(self.valid(),k)
        for k,v in dict(signal=2222,dial=456,ui=12,capture=True,duplex=-1,result='CANCELLED',end_source='TRAY',issue="LOCK").items():
            with patch.dict(self.r.attempt,{k:v}):self.assertFalse(self.valid(),k)
        self.snap.assert_not_called()

    def test_fresh_bound_closed_host_only(self):
        for at in [None,True,0,21,30.01,float("nan")]:
            with patch.object(self.host,"key_stop_at",at):self.assertFalse(self.valid())
        for k,v in dict(panel=True,verified=False,used=False,released=True,revision=None,unchanged=lambda:False).items():
            with patch.object(self.host,k,v):self.assertFalse(self.valid(),k)
        for value in (False,1,None):
            with patch.object(self.host.pipe,"clean_exit",value):self.assertFalse(self.valid())
        with patch.object(web.BIND,"is_file",return_value=False):self.assertFalse(self.valid())
        self.snap.assert_not_called()

    def test_cancel_native_takeover_or_target_change(self):
        for file in [s.OFF,s.call.STOP,s.HANDOFF,s.END_CALL]:
            file.touch()
            self.assertFalse(self.valid())
            file.unlink()
        with patch.object(s.local,"native_busy",return_value=True):self.assertFalse(self.valid())
        with patch.object(docks,"same_selection",return_value=False):self.assertFalse(self.valid())
        self.snap.assert_not_called()

    def test_monitor_changes_between_return_probes_keep_the_button_ready(self):
        self.snap.side_effect=[dict(BASE,unresolved_roles=7),dict(BASE,dock_roles=7)]
        self.assertTrue(self.valid())
        self.assertEqual(self.snap.call_count,2)

    def test_disallow_warm_meter_or_partial_loss(self):
        for k,v in BASE.items():
            wrong=not v if isinstance(v,bool) else (8 if k=="dock_roles" else 0)
            self.snap.side_effect=[dict(BASE),dict(BASE,**{k:wrong})]
            self.assertFalse(self.valid(),k)
            self.clock=30
        self.snap.side_effect=[dict(BASE,dock_speakers=2)]
        self.assertFalse(self.valid())

    def test_timeout_busy_or_delayed_first_check(self):
        for err in [OSError(),ValueError(),RuntimeError(),subprocess.TimeoutExpired("test",1)]:
            self.snap.side_effect=err
            self.assertFalse(self.valid())
        def wait(**kw):self.clock+=4;return dict(BASE)
        self.snap.side_effect=wait
        self.assertFalse(self.valid())

    def test_check_again_after_second_sample(self):
        def race():self.current.update(quietStandby=False);return dict(BASE)
        for late in (lambda:s.OFF.touch(),lambda:s.END_CALL.touch(),race):
            def snap(**kw):
                if self.snap.call_count==2:late()
                return dict(BASE)
            self.snap.reset_mock()
            self.snap.side_effect=snap
            self.assertFalse(self.valid())
            self.assertEqual(self.snap.call_count,2)
            s.OFF.unlink(missing_ok=True);s.END_CALL.unlink(missing_ok=True)

    def test_marker_only_for_complete_key_stop(self):
        self.assertEqual(s.call_timing(self.r.attempt),self.r.attempt)
        for result in ("CANCELLED","ENDED","ROUTE_CONFLICT",None):
            self.assertNotIn("end_source",s.call_timing(dict(self.r.attempt,result=result)))
        for value in ("PANEL","private",[],None):
            self.assertNotIn("end_source",s.call_timing(dict(POINTS,end_source=value)))
        self.assertNotIn("end_source",s.call_timing(dict(result="STOPPED",end_source="KEY")))


class ClosedHost(unittest.TestCase):
    def test_only_clean_exit(self):
        for outcome,alive,want in ((0,False,True),(0,True,False),(1,False,False),(None,False,False)):
            pipe=web.Pipe.__new__(web.Pipe)
            pipe.proc=Mock();pipe.reader=Mock()
            pipe.reader.is_alive.return_value=alive
            pipe.proc.wait.side_effect=[outcome] if outcome is not None else [subprocess.TimeoutExpired("test",1),0]
            pipe.close()
            self.assertIs(pipe.clean_exit,want)

    def test_only_completed_lease(self):
        q=web.KeyLease("none")
        self.assertFalse(q.retired_press())
        q.action="hangup"
        q._thread=threading.Thread()
        q._hit.set()
        self.assertFalse(q.retired_press())
        q._done.set()
        q._press_exited=True
        self.assertTrue(q.retired_press())
        q._proc=object()
        self.assertFalse(q.retired_press())
