"""No real microphone, media session, call, Bluetooth access or profile."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch,Mock
from contextlib import ExitStack
import tempfile,time,os,sys,subprocess
from OrbitDesk import worker as w
from OrbitDesk.voice import station

class KeyCheck(TestCase):
    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        home=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.multiple(station,ROOT=home,STATUS=home/"status.json",LOCK=home/"station.lock",
                         OFF=home/"disabled",HANDOFF=home/"manual"))
        stack.enter_context(patch.object(station.call,"LOCK",home/"audio.lock"))
        stack.enter_context(patch.object(station.local,"STATE",home))
        self.snapshot=stack.enter_context(patch.object(station.call,"snapshot",return_value=dict(
            ok=True,unlocked=True,dock_roles=0,dock_mics=1,dock_speakers=1,foreign_capture=False,
            foreign_render=False,dock_render=False,dock_audible=False,other_render=False,
            other_capture=False,dock_capture=False)))
        self.dial=stack.enter_context(patch.object(station.web,"dial",side_effect=AssertionError("real call")))
        self.mic=stack.enter_context(patch.object(station,"listen",side_effect=AssertionError("no audio")))
        self.spawn=stack.enter_context(patch.object(station.call,"child",side_effect=self.helper))
        self.ready=Mock()
        self.procs=[]
        self.events=["ARMING","READY","TEST_PAUSE"]
        self.api=w.buttoncheck

    def helper(self,name,mode):
        self.assertEqual((name,mode),("DockKeys.exe","--test-key"))
        self.assertTrue(station.key_testing())
        self.assertTrue(station.local.native_busy())
        code="import sys;print("+repr("\n".join(self.events))+",flush=True);sys.stdin.readline()"
        proc=subprocess.Popen([sys.executable,"-B","-c",code],stdout=subprocess.PIPE,stdin=subprocess.PIPE,
                    stderr=subprocess.PIPE,creationflags=station.call.FLAGS)
        self.procs.append(proc)
        return proc

    def trial(self,cancel=lambda:False):
        return self.api.run({"confirmed":True},self.ready,cancel)

    def test_read_only_press_recognizes_play_separately_and_releases_lease(self):
        for kind in ("PAUSE","PLAY","TIMEOUT","BUSY","LOST"):
            with self.subTest(kind=kind):
                self.ready.reset_mock()
                self.events=["ARMING","READY","TEST_"+kind]
                self.assertEqual(self.trial(),{"ok":True,"button":kind})
                self.ready.assert_called_once()
                self.assertFalse(station.key_testing())
                self.assertFalse(station.local.native_busy())
                self.assertIsNotNone(self.procs[-1].poll())
        self.dial.assert_not_called()
        self.mic.assert_not_called()

    def test_only_ready_then_test_event_may_pass_and_timing_is_revocable(self):
        for rows in (["START"],["TEST_PAUSE"],["READY","START"],["READY","READY"],["READY","unknown"]):
            self.events=rows
            self.assertFalse(self.trial()["ok"])
        self.events=["TEST_BUSY"]
        self.ready.reset_mock()
        self.assertEqual(self.trial(),{"ok":True,"button":"BUSY"})
        self.ready.assert_not_called()
        self.events=["READY"]
        self.ready.reset_mock()
        self.assertEqual(self.trial(lambda:self.ready.called)["error"],"CANCELLED")
        self.assertFalse(station.key_testing())
        self.assertFalse(station.local.native_busy())

    def test_active_call_stale_state_or_legacy_listener_never_disturbed(self):
        for state in ("LISTENING","SPEAKING","DIALING","CONNECTING_DOT","RELEASING","PANEL_READY","LOCAL_KEYWORD"):
            with patch.object(station,"status",return_value=dict(state=state,web=True,running=True,at=int(time.time()),
                        key_test_supported=state!="LOCAL_KEYWORD")):
                self.assertEqual(self.trial()["error"],"STOP_FIRST")
        self.spawn.assert_not_called()
        self.snapshot.assert_not_called()

    def test_pause_is_cooperative_and_never_changes_settings_or_login_status(self):
        with patch.object(station,"status",return_value=dict(running=True,at=int(time.time()),web=True,
            key_test_supported=True,state="LOCAL_KEYWORD",panel_only=False,disabled=False)):
            self.assertEqual(self.trial()["button"],"PAUSE")
        self.assertFalse(station.OFF.exists())
        self.assertFalse(station.HANDOFF.exists())
        self.assertFalse(station.key_testing())
        self.assertFalse(station.local.native_busy())

    def test_offline_and_loading_key_tests_use_local_lease_only(self):
        for state in ("STARTING","CONNECTING_DOT","PAGE_NETWORK","PAGE_CERTIFICATE","HOST_TIMEOUT","NOT_READY","NOT_BOUND"):
            with self.subTest(state=state),patch.object(station,"status",return_value=dict(
                    running=True,state=state,web=state!="STARTING",at=int(time.time()),key_test_supported=True,
                    local_checks=True,panel_only=False)):
                self.assertEqual(self.trial()["button"],"PAUSE")
                self.assertFalse(station.key_testing())
        self.dial.assert_not_called()
        self.mic.assert_not_called()

    def test_real_lock_yields_during_standby_and_restores_same_session(self):
        import threading
        from contextlib import contextmanager
        for stage in ("opening","ready"):
            with self.subTest(stage=stage),ExitStack() as guards:
                report=station.Report()
                opts=dict(keyword="你好星眸",key="call",autostart=False)
                session=Mock(refreshing=False,repeats=0,verified=False)
                session.pipe.proc.poll.return_value=None
                session.pipe.tray=threading.Event()
                session.unchanged.return_value=True
                session.pipe.command.side_effect=lambda name,**kw:{"LOCAL_HOLD":"HELD","LOCAL_RESUME":"RESUMED"}[name]
                answers=[]
                ready=threading.Event()
                waits=[]
                def check():
                    answers.append(self.trial())
                    ready.set()
                def start_test():
                    task=threading.Thread(target=check,daemon=True)
                    task.start()
                    end=time.monotonic()+3
                    while not station.key_testing() and time.monotonic()<end and not ready.is_set():time.sleep(.01)
                    self.assertTrue(station.key_testing())
                def start():
                    if stage=="opening":
                        start_test()
                        self.assertTrue(session.waiting())
                        self.assertTrue(ready.wait(3))
                    session.verified=True
                    return "READY"
                session.open.side_effect=start
                armed=[]
                @contextmanager
                def lease(action):
                    self.assertTrue(station.local.native_busy())
                    self.assertFalse(station.key_testing())
                    k=Mock(state="READY",action=action)
                    k.is_set.return_value=False
                    armed.append(k)
                    try:yield k
                    finally:armed.remove(k)
                def controls(detector,r,key,cancel):
                    waits.append("input")
                    self.assertTrue(station.local.native_busy())
                    self.assertFalse(cancel())
                    if stage=="ready" and len(waits)==1:
                        start_test()
                        self.assertTrue(cancel())
                        session.pipe.tray.set() # stale panel event may not be replayed
                        return "PAUSED"
                    self.assertFalse(session.pipe.tray.is_set())
                    return "LOCKED"
                guards.enter_context(patch.object(station,"paused",return_value=False))
                guards.enter_context(patch.object(station.web,"settings",side_effect=lambda:opts.copy()))
                guards.enter_context(patch.object(station.web,"BIND",Mock()))
                guards.enter_context(patch.object(station.web,"key_listener",lease))
                guards.enter_context(patch.object(station,"dual_wait",side_effect=controls))
                with station.local.exclusive(station.LOCK),station.standby_inputs(report):
                    self.assertEqual(station._one_round(None,report,opts,session),"LOCKED")
                self.assertTrue(ready.wait(3))
                self.assertEqual(answers,[{"ok":True,"button":"PAUSE"}])
                self.assertFalse(armed)
                self.assertEqual(len(waits),2 if stage=="ready" else 1)
                session.open.assert_called_once()
                self.assertTrue(all(row[0][0] in ("LOCAL_HOLD","LOCAL_RESUME") for row in session.pipe.command.call_args_list))
                self.assertFalse(station.local.native_busy())
                self.dial.assert_not_called()

    def test_bad_request_no_dock_busy_and_locked_fail_closed(self):
        for obj in ({},{"confirmed":1},{"confirmed":True,"key":"call"},{"confirmed":False},None):
            self.assertFalse(self.api.run(obj,self.ready,lambda:False)["ok"])
        for p,reason in (({"dock_mics":0},"DOCK_OFFLINE"),({"dock_roles":1},"CHECK_DEFAULT_OUTPUT"),
                         ({"unlocked":False},"LOCKED"),({"foreign_capture":True},"MIC_BUSY")):
            with patch.dict(self.snapshot.return_value,p):
                self.assertEqual(self.trial()["error"],reason)
        self.assertEqual(self.trial(lambda:True)["error"],"CANCELLED")
        self.spawn.assert_not_called()
        self.assertFalse(station.key_testing())
        self.assertFalse(w.handle({"action":"testKey","args":{"confirmed":True}})["ok"])

    def test_press_during_explicit_test_does_not_call_or_open_mic(self):
        with station.local.exclusive(station.key_test_file()):
            self.assertTrue(station.key_testing())
            self.assertEqual(station._one_round(None,Mock(),{},Mock()),"KEY_CHECK")
        self.assertFalse(station.key_testing())
        self.dial.assert_not_called()
        self.mic.assert_not_called()
