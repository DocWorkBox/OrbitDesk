"""Wake detector startup with fake times, endpoints, keys and web sessions."""
from contextlib import ExitStack
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock,patch
from OrbitDesk import docks
from . import station as s
from .test_station import sample


class Arrival(unittest.TestCase):
    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        home=Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(patch.multiple(s,**{key:home/key for key in
            ("OFF","HANDOFF","END_CALL","LOCK","STATUS")}))
        stack.enter_context(patch.multiple(s.call,STOP=home/"call-stop",LOCK=home/"call-lock"))
        stack.enter_context(patch.object(s.web,"BIND",home/"binding"))
        s.web.BIND.touch()
        self.choice=dict(keyword="你好星眸",quietStandby=True,key="none",autostart=False)
        self.t=0.0
        mock=lambda obj,name,**kw:stack.enter_context(patch.object(obj,name,**kw))
        mock(s,"NOW",side_effect=lambda:self.t)
        mock(s,"delay",side_effect=self.advance)
        self.options=mock(s.web,"settings",return_value=self.choice)
        self.create=mock(s.subprocess,"Popen")
        self.proc=self.create.return_value
        self.proc.wait.side_effect=self.tick
        self.proc.stdout=self.proc.stderr=None
        self.proc.stdin.closed=False
        self.proc.stdin.close.side_effect=lambda:setattr(self.proc.stdin,"closed",True)
        self.arrive=1.0
        self.exitcode=0
        self.conflict=mock(s.local,"native_busy",return_value=False)
        self.launch=mock(s.web,"Session")
        self.mic=mock(s.call,"child",side_effect=AssertionError("no microphone"))
        self.keys=mock(s.web,"key_listener",side_effect=AssertionError("no media lease"))
        self.open=mock(s.web,"dial",side_effect=AssertionError("no dial"))
        self.pair=mock(s,"reconnect",side_effect=AssertionError("no reconnect"))
        self.snapshot=mock(s.call,"snapshot",return_value=sample(dock_speakers=0))
        self.listen=mock(s,"listen",side_effect=AssertionError("no listening"))
        mock(docks,"configure",return_value=True)
        self.r=s.Report()
        self.r.mark("DOCK_OFFLINE")

    def advance(self,seconds):
        self.t+=seconds

    def tick(self,timeout):
        if self.proc.stdin.closed:return 5
        self.advance(timeout)
        if self.t>=self.arrive:return self.exitcode
        raise subprocess.TimeoutExpired("watch",timeout)

    def test_event_wakes_only_the_offline_check(self):
        s.wait_dock(self.r,self.choice)
        self.assertLess(self.t,1.35)
        self.assertGreaterEqual(self.t,1)
        args,kw=self.create.call_args
        self.assertEqual([Path(args[0][0]).name,*args[0][1:]],["DotCallActivity.exe","--await-dock"])
        self.assertEqual(kw["stdin"],subprocess.PIPE)
        self.assertEqual(kw["stdout"],subprocess.DEVNULL)
        self.assertEqual(kw["stderr"],subprocess.DEVNULL)
        self.assertEqual(kw["creationflags"],s.call.FLAGS)
        self.assertTrue(self.proc.stdin.closed)
        self.assertFalse(self.r.hits)
        self.assertEqual(self.r.state,"DOCK_OFFLINE")
        self.launch.assert_not_called()

    def test_monitor_unavailable_and_no_tight_loop(self):
        self.create.side_effect=OSError("Unavailable")
        s.wait_dock(self.r,self.choice)
        self.assertAlmostEqual(self.t,5,places=2)
        self.create.side_effect=None
        self.exitcode=3
        self.t=0
        s.wait_dock(self.r,self.choice)
        self.assertAlmostEqual(self.t,5,places=2)
        self.assertTrue(self.proc.stdin.closed)
        self.launch.assert_not_called()

    def test_exit_handoff_change_and_stalled_helper(self):
        self.arrive=999
        for control in ("off","manual","unbind","settings","native","stalled"):
            self.proc.stdin.closed=False
            self.t=0
            self.options.return_value=self.choice
            self.conflict.return_value=False
            s.OFF.unlink(missing_ok=True)
            s.HANDOFF.unlink(missing_ok=True)
            s.web.BIND.touch()
            def action(timeout):
                if self.t>.4 and not self.proc.stdin.closed:
                    if control=="off":s.OFF.touch()
                    if control=="manual":s.HANDOFF.touch()
                    if control=="unbind":s.web.BIND.unlink(missing_ok=True)
                    if control=="settings":self.options.return_value=dict(self.choice,key="face")
                    if control=="native":self.conflict.return_value=True
                return self.tick(timeout)
            self.proc.wait.side_effect=action
            self.r=s.Report()
            s.wait_dock(self.r,self.choice)
            self.assertTrue(self.proc.stdin.closed,control)
            if control=="stalled":
                self.assertGreaterEqual(self.t,45)
                self.assertLess(self.t,53)
                self.assertLess(self.t-self.r.last,16)
            else:self.assertLess(self.t,5,control)
        self.launch.assert_not_called()

    def test_offline_wait_does_not_consume_opted_recovery(self):
        self.arrive=80
        self.r=s.Report()
        self.r.mark("LOCAL_KEYWORD")
        self.t=45
        self.r.mark("LOCAL_KEYWORD")
        self.r.mark("DOCK_OFFLINE")
        s.wait_dock(self.r,self.choice)
        self.assertTrue(self.r.recovery)
        self.assertGreaterEqual(self.t,60)
        self.assertLess(self.t,64)
        self.pair.assert_not_called()

    def test_one_port_return_during_grace_restarts_both_down_timer(self):
        self.choice["reconnect"]=True
        self.r=s.Report()
        self.r.mark("LOCAL_KEYWORD")
        self.t=45
        self.r.mark("LOCAL_KEYWORD")
        self.r.mark("DOCK_OFFLINE")
        self.arrive=90
        checked=[]
        def follow():
            checked.append(self.t)
            return sample(dock_mics=0,dock_speakers=int(50<=self.t<=56))
        self.snapshot.side_effect=follow
        s.wait_dock(self.r,self.choice)
        self.assertTrue(self.r.recovery)
        self.assertGreaterEqual(self.t,71)
        self.assertLess(self.t,77)
        self.assertGreater(len(checked),5)
        self.pair.assert_not_called()

    def test_audio_ownership_change_cancels_the_reconnect_grace(self):
        self.choice["reconnect"]=True
        self.r=s.Report()
        self.r.mark("LOCAL_KEYWORD")
        self.t=45
        self.r.mark("LOCAL_KEYWORD")
        self.r.mark("DOCK_OFFLINE")
        self.arrive=78
        def conflict():
            return sample(dock_mics=0,dock_speakers=0,foreign_render=True)
        self.snapshot.side_effect=conflict
        s.wait_dock(self.r,self.choice)
        self.assertFalse(self.r.recovery)
        self.assertFalse(self.r.gate.armed)
        self.pair.assert_not_called()

    def test_partial_is_not_complete_and_never_acts_without_a_fresh_measurement(self):
        self.r.mark("LOCAL_KEYWORD")
        self.t=48
        self.r.mark("LOCAL_KEYWORD")
        self.r.offline(sample(dock_speakers=0))
        self.t+=30
        self.r.offline(sample(dock_mics=0))
        self.assertFalse(self.r.recovery)
        self.assertTrue(self.r.gate.armed)
        self.t+=30
        self.r.offline(sample(dock_mics=0,dock_speakers=0))
        self.assertFalse(self.r.recovery)
        self.t+=14.9
        self.r.offline(sample(dock_mics=0,dock_speakers=0))
        self.assertFalse(self.r.recovery)
        self.t+=.2
        self.r.offline(sample(dock_mics=0,dock_speakers=0))
        self.assertTrue(self.r.recovery)
        self.r.offline(sample(dock_speakers=0))
        self.assertFalse(self.r.recovery)
        self.pair.assert_not_called()

    def test_failure_to_sample_during_grace_invalidates_outage(self):
        self.choice["reconnect"]=True
        self.r=s.Report()
        self.r.mark("LOCAL_KEYWORD")
        self.t=45
        self.r.mark("LOCAL_KEYWORD")
        self.r.mark("DOCK_OFFLINE")
        self.arrive=90
        self.snapshot.side_effect=OSError("unavailable")
        s.wait_dock(self.r,self.choice)
        self.assertFalse(self.r.gate.armed)
        self.assertFalse(self.r.recovery)
        self.t+=20
        self.r.offline(sample(dock_mics=0,dock_speakers=0))
        self.assertFalse(self.r.recovery)
        self.pair.assert_not_called()

    def test_only_a_new_full_snapshot_can_continue(self):
        for device in (dict(foreign_capture=True),dict(dock_roles=8),dict(foreign_render=True),
                       dict(unlocked=False),dict(dock_mics=2),dict(other_render=True),{}):
            self.t=0
            s.OFF.unlink(missing_ok=True)
            self.proc.stdin.closed=False
            seen=[]
            def snapshot():
                seen.append(self.t)
                if len(seen)==1:return sample(dock_mics=0)
                if len(seen)>2:s.OFF.touch();return sample(unlocked=False)
                if device:s.OFF.touch()
                return sample(**device)
            def session(detector,report,choice):
                self.assertFalse(device)
                self.assertIsNone(detector)
                s.OFF.touch()
                return "PAUSED"
            self.snapshot.side_effect=snapshot
            with patch.object(s,"web_round",side_effect=session) as setup:
                s.standby(self.r)
            self.assertEqual(len(seen),2)
            self.assertGreaterEqual(seen[1],1)
            self.assertLess(seen[1],1.35)
            self.assertEqual(setup.call_count,int(not device))
        self.open.assert_not_called()
        self.mic.assert_not_called()

    def test_settings_changed_during_hidden_page_load(self):
        startup=dict(self.choice,quietStandby=False,key="call")
        def page():
            self.options.return_value=dict(startup,_invalid=True)
            return "READY"
        self.launch.return_value.open.side_effect=page
        self.launch.return_value.pipe.proc.poll.return_value=None
        self.assertEqual(s.web_round(Mock(),self.r,startup),"PAUSED")
        self.keys.assert_not_called()
        self.mic.assert_not_called()
        self.open.assert_not_called()

    def test_preparation_times_finish_once_and_never_claim_a_call(self):
        self.r.web=True
        self.r.begin_setup()
        self.advance(.987)
        self.r.page_ready()
        self.assertFalse(self.r.setup)
        self.advance(.59)
        self.r.mark("LOCAL_KEYWORD")
        self.assertEqual(self.r.setup,dict(page=987,ready=1577))
        self.advance(8)
        self.r.mark("LOCAL_KEYWORD")
        self.assertEqual(self.r.setup,dict(page=987,ready=1577))
        self.assertEqual(self.r.attempt,{})
        self.assertEqual(self.r.hits,0)
        self.r.begin_setup()
        self.assertEqual(self.r.setup,{})
        self.advance(1)
        self.r.mark("LOCAL_KEYWORD")
        self.assertEqual(self.r.setup,{})
        self.r.begin_setup()
        self.advance(1)
        self.r.page_ready()
        self.advance(.03)
        self.r.mark("BUTTON_READY")
        self.assertEqual(self.r.setup,dict(page=1000,ready=1030))

    def test_bad_preparation_timings_are_dropped(self):
        for item in ([],None,True,{},dict(ready=100),dict(page=89,ready=63),
                    dict(page=True,ready=1),dict(page=2,ready=3.5),dict(page=-1,ready=1),
                    dict(page=10,ready=90001)):
            self.assertEqual(s.setup_timing(item),{})
        self.assertEqual(s.setup_timing(dict(page=1,ready=100,extra="ignore")),dict(page=1,ready=100))
        self.r.web=True
        self.r.begin_setup()
        self.advance(1)
        self.r.page_ready()
        self.advance(120)
        self.r.mark("BUTTON_READY")
        self.assertEqual(self.r.setup,{})

    def test_short_retries_release_the_lock_and_check_inputs_each_time(self):
        self.snapshot.return_value=sample()
        session=self.launch.return_value
        stamps=[]
        def opening():
            stamps.append(self.t)
            if len(stamps)==5:s.OFF.touch()
            return "PAGE_NETWORK"
        def wait(seconds):
            if seconds>.35:
                with s.local.exclusive(s.call.LOCK):pass
            self.advance(seconds)
        session.open.side_effect=opening
        with patch.object(s,"delay",side_effect=wait):
            s.standby(self.r)
        delta=[round(b-a,2) for a,b in zip(stamps,stamps[1:])]
        self.assertEqual(delta,[1.10,2.85,6.35,15.35])
        self.assertEqual(self.snapshot.call_count,5)
        self.assertEqual(session.close.call_count,5)
        self.mic.assert_not_called()
        self.keys.assert_not_called()
        self.open.assert_not_called()

    def test_temporary_failure_cannot_queue_a_call_or_continue_after_consent_change(self):
        self.snapshot.return_value=sample()
        for fault in ("HOST_TIMEOUT","PAGE_NETWORK"):
            self.options.return_value=self.choice
            self.launch.reset_mock()
            s.OFF.unlink(missing_ok=True)
            self.launch.return_value.open.return_value=fault
            def wait(seconds):
                if seconds==5:
                    s.OFF.touch()
                elif seconds>.35:
                    self.assertLess(seconds,1)
                    self.options.return_value=dict(self.choice,quietStandby=False)
            with patch.object(s,"delay",side_effect=wait):
                s.standby(s.Report())
            self.assertEqual(self.launch.call_count,1)
            self.mic.assert_not_called()
            self.keys.assert_not_called()
            self.open.assert_not_called()

    def test_retry_count_down_only_for_temporary_page_faults(self):
        for cause in ("LOGIN_REQUIRED","NO_DOT_CALL","AMBIGUOUS","IN_USE","DIFFERENT_PAGE",
                      "WEB_INPUT","INVALID_NAME","CANCELLED","HOST_ERROR","STALE","unknown"):
            self.assertEqual(self.r.page_failed(cause),15)
        self.assertEqual(self.r.page_failed("HOST_TIMEOUT"),15)
        self.r.page_ready()
        self.assertEqual([self.r.page_failed("HOST_TIMEOUT") for _ in range(6)],[.75,2.5,6,15,15,15])
        self.r.page_ready()
        self.assertEqual(self.r.page_failed("PAGE_NETWORK"),.75)
        self.assertEqual(self.r.page_failed("LOGIN_REQUIRED"),15)
        self.assertEqual(self.r.page_failed("PAGE_NETWORK"),15)
        self.r.page_ready()
        self.assertEqual(self.r.page_failed("HOST_TIMEOUT"),.75)

    def test_actual_elapsed_includes_the_failed_page_and_old_call_is_never_replayed(self):
        self.r.web=True
        self.r.last_result="ENDED"
        self.r.returning_at=self.t
        self.advance(.6)
        self.r.begin_setup()
        self.advance(3)
        self.advance(self.r.page_failed("HOST_TIMEOUT"))
        self.r.begin_setup()
        self.advance(5)
        self.r.page_ready()
        self.advance(1)
        self.r.mark("LOCAL_KEYWORD")
        self.assertEqual(self.r.setup,dict(page=5000,ready=6000,resume=10350,handoff="RETRY",
                                            retries=1,total=9750))
        self.r.begin_setup()
        self.advance(1)
        self.r.page_ready()
        self.advance(.5)
        self.r.mark("LOCAL_KEYWORD",True)
        self.assertEqual(self.r.setup,dict(page=1000,ready=1500))
        self.open.assert_not_called()

    def test_sanitize_retry_data(self):
        for meta in (dict(total=2000),dict(retries=2),dict(total=100,retries=1),
                     dict(total=2000,retries=-1),dict(total=3600001,retries=1),
                     dict(total=True,retries=True),dict(total=2019,retries=1000)):
            self.assertEqual(s.setup_timing(dict(page=42,ready=125,**meta)),dict(page=42,ready=125))
        self.assertEqual(s.setup_timing(dict(page=42,ready=125,total=2041,retries=1,other='private')),
                        dict(page=42,ready=125,total=2041,retries=1))

    def test_real_loop_uses_only_the_same_iteration_for_startup(self):
        self.options.return_value=self.choice
        def open_page():
            self.t+=2.8
            return "READY"
        session=self.launch.return_value
        session.open.side_effect=open_page
        session.pipe.proc.poll.return_value=None
        session.pipe.tray.is_set.return_value=False
        self.keys.side_effect=None
        self.keys.return_value.__enter__.return_value.is_set.return_value=False
        def quiet(report,cancel):
            self.t+=.355
            report.mark("BUTTON_READY")
            self.assertEqual(report.setup,dict(page=3150,ready=3505))
            s.OFF.touch()
            return "PAUSED"
        self.snapshot.return_value=sample()
        with patch.object(s,"quiet_wait",side_effect=quiet) as watch:
            s.standby(self.r)
        watch.assert_called_once()
        self.mic.assert_not_called()
        self.open.assert_not_called()
