"""Offline simulation of microphone opening, media focus and a physical key."""
from contextlib import ExitStack
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from OrbitDesk.voice import station as s


class Dual(unittest.TestCase):
    def setUp(self):
        self.time=100.
        self.key=SimpleNamespace(action="call",state="ARMING",ready_at=None)
        self.report=SimpleNamespace(key_source=self.key,primed_at=None)
        self.mic=[]
        self.step=lambda:None
        stack=ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(s,"NOW",lambda:self.time))
        stack.enter_context(patch.object(s.time,"sleep",self.advance))
        stack.enter_context(patch.object(s,"listen",side_effect=lambda *args:self.listen(*args)))

    def advance(self,dt):
        self.assertGreater(dt,0)
        self.time+=dt
        self.assertLess(self.time,109)
        self.step()

    def listen(self,detector,report,cancel):
        self.mic.append((self.time,report.primed_at))
        return "KEYWORD"

    def ready(self):
        self.key.ready_at=self.time
        self.key.state="READY"

    def run_wait(self,cancel=lambda:False):
        return s.dual_wait(None,self.report,self.key,cancel)

    def test_shorter_settle_only_after_clean_verified_handoff_and_never_on_a_cold_player(self):
        for kind in ("ZERO","IDLE","RESET","DRAIN","RETRY",None):
            self.time=100.
            self.report.handoff=kind
            self.report.returning_at=98.
            self.report.last_result="ENDED"
            self.ready()
            self.assertEqual(self.run_wait(),"KEYWORD")
            if kind in ("IDLE","ZERO"):
                self.assertGreaterEqual(self.time,100.80)
                self.assertLess(self.time,101.)
            else:self.assertGreaterEqual(self.time,101.49)
        self.time=100.
        self.report.handoff="ZERO"
        self.report.returning_at=33.
        self.ready()
        self.assertEqual(self.run_wait(),"KEYWORD")
        self.assertGreaterEqual(self.time,101.49)

    def test_after_release_overlap_local_mic_with_key_echo_guard(self):
        self.report.handoff="IDLE"
        self.report.returning_at=99.6
        self.report.last_result="ENDED"
        self.key.action="call"
        with patch.object(s.web,"KeyLease",SimpleNamespace):
            self.ready()
            self.assertEqual(self.run_wait(),"KEYWORD")
            self.assertLess(self.mic[0][0]-100,.15)
            self.assertEqual(self.mic[0][1],self.key.ready_at)
            # A fresh media generation that acquired focus late keeps its cold margin.
            self.report.returning_at=87.
            self.time=100.
            self.ready()
            self.assertEqual(self.run_wait(),"KEYWORD")
            self.assertGreaterEqual(self.mic[-1][0]-100,1.49)

    def test_slow_release_does_not_delay_a_fresh_player_and_late_reacquire_still_settles(self):
        with patch.object(s.web,"KeyLease",SimpleNamespace):
            for quiet,early in ((3281,True),(101,False),(5201,False),(True,False),(None,False)):
                self.time=100.
                self.report.handoff="ZERO"
                self.report.return_steps={"quiet":quiet}
                self.report.returning_at=95.8
                self.report.last_result="ENDED"
                self.ready()
                self.assertEqual(self.run_wait(),"KEYWORD")
                self.assertEqual(self.mic[-1][0]<100.16,early,quiet)

    def test_do_not_report_dual_while_native_play_echo_filter_is_running(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        import json
        with TemporaryDirectory() as tmp,patch.object(s,"STATUS",Path(tmp)/"s.json"),patch.object(s.web,"KeyLease",SimpleNamespace):
            r=s.Report()
            r.web=True
            r.key_source=self.key
            self.ready()
            r.last_result="ENDED"
            r.returning_at=99.
            r.begin_setup()
            r.page_ready()
            r.primed_at=self.key.ready_at
            self.key.idle_at=self.key.ready_at
            self.advance(.23)
            r.mark("LOCAL_KEYWORD")
            self.assertNotIn('dual_ready',json.loads(s.STATUS.read_bytes()))
            self.advance(.62)
            r.mark("LOCAL_KEYWORD")
            self.assertTrue(json.loads(s.STATUS.read_bytes()).get('dual_ready'))
            self.assertEqual(r.setup.get("resume"),1230)
            self.assertEqual(s.setup_timing(r.setup).get("dual"),1850)
            for invalid in (True,1200,93000,"wrong"):
                self.assertNotIn('dual',s.setup_timing(dict(r.setup,dual=invalid)))
            self.advance(1.)
            r.mark("LOCAL_KEYWORD",True)
            self.assertEqual(r.setup.get("dual"),1850)

    def test_warm_media_session_before_opening_same_microphone(self):
        def arm():
            if self.time>=100.34 and self.key.state=="ARMING":self.ready()
        self.step=arm
        self.assertEqual(self.run_wait(),"KEYWORD")
        self.assertEqual(len(self.mic),1)
        self.assertGreaterEqual(self.mic[0][0]-self.key.ready_at,1.49)
        self.assertLess(self.time,102.)
        self.assertEqual(self.report.primed_at,self.key.ready_at)

    def test_slow_windows_response_still_gets_a_full_settling_interval(self):
        def arm():
            if self.time>=102.15 and self.key.state=="ARMING":self.ready()
        self.step=arm
        self.assertEqual(self.run_wait(),"KEYWORD")
        self.assertGreaterEqual(self.time-self.key.ready_at,1.49)
        self.assertEqual(self.report.primed_at,self.key.ready_at)

    def test_real_ready_receipt_only_while_exact_media_lease_is_valid(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        import json
        with TemporaryDirectory() as tmp,patch.object(s,"STATUS",Path(tmp)/"s.json"):
            r=s.Report()
            r.web=True
            r.key_source=self.key
            self.ready()
            r.primed_at=self.key.ready_at
            r.mark("LOCAL_KEYWORD",True)
            self.assertIs(json.loads(s.STATUS.read_bytes()).get('dual_ready'),True)
            self.advance(.6)
            self.ready()
            r.mark("LOCAL_KEYWORD",True)
            self.assertIsNone(json.loads(s.STATUS.read_bytes()).get('dual_ready'))
            r.primed_at=self.key.ready_at
            r.mark("KEY",True)
            self.assertIsNone(json.loads(s.STATUS.read_bytes()).get('dual_ready'))

    def test_no_key_or_unavailable_or_other_player_never_delays_voice(self):
        for state in ("OFF","WAIT_MEDIA","UNAVAILABLE"):
            self.key.state=state
            self.assertEqual(self.run_wait(),"KEYWORD")
            self.assertEqual(self.time,100)
            self.assertIsNone(self.report.primed_at)

    def test_hung_arming_cannot_block_the_wake_word(self):
        self.assertEqual(self.run_wait(),"KEYWORD")
        self.assertLess(self.time,102.51)
        self.assertIsNone(self.report.primed_at)

    def test_press_change_or_stop_while_arming_does_not_start_microphone(self):
        self.ready()
        self.assertEqual(self.run_wait(lambda:self.time>=100.3),"PAUSED")
        self.assertEqual(self.mic,[])

    def test_already_playing_for_long_enough_needs_no_extra_wait(self):
        self.ready()
        self.time+=2
        self.assertEqual(self.run_wait(),"KEYWORD")
        self.assertEqual(self.mic,[(102.,100.)])

    def test_late_media_return_releases_capture_and_rearms_once(self):
        self.key.state='WAIT_MEDIA'
        def first(_,report,cancel):
            self.mic.append((self.time,report.primed_at))
            if len(self.mic)>1:return "KEYWORD"
            self.assertFalse(cancel())
            self.ready()
            self.assertTrue(cancel())
            return "PAUSED"
        self.listen=first
        self.assertEqual(self.run_wait(),"KEYWORD")
        self.assertEqual(len(self.mic),2)
        self.assertGreaterEqual(self.mic[-1][0]-self.key.ready_at,1.49)

    def test_late_button_never_replaces_an_audio_conflict_or_real_press(self):
        for result in ("MIC_BUSY","MIC_ERROR","KEYWORD","PAUSED"):
            self.key.state="WAIT_MEDIA"
            self.key.ready_at=None
            def first(_,report,cancel):
                self.ready()
                cancel()
                return result
            self.listen=first
            self.assertEqual(self.run_wait(lambda:result=="PAUSED" and self.key.state=="READY"),result)

    def test_warm_media_during_reload_never_accepts_input_before_the_header(self):
        from contextlib import contextmanager
        for early in (True,False):
            order=[]
            old=SimpleNamespace(is_set=lambda:early,state='READY')
            new=SimpleNamespace(is_set=lambda:False)
            @contextmanager
            def listen_key(role):
                self.assertEqual(role,'call')
                tag='fresh' if order else 'warm'
                order.append(tag+'-open')
                try:yield old if tag=='warm' else new
                finally:order.append(tag+'-close')
            def load():
                order.append('page')
                return 'READY'
            q=SimpleNamespace(refreshing=True,open=load)
            with patch.object(s.web,"key_listener",listen_key):
                with ExitStack() as stack:
                    state,key=s.warm_controls(q,'call',stack)
                    self.assertEqual(state,'READY')
                    self.assertIs(key,new if early else old)
            self.assertEqual(order,['warm-open','page','warm-close']+
                             (['fresh-open','fresh-close'] if early else []))

    def test_verified_return_warms_keys_before_header_without_accepting_early_press(self):
        from contextlib import contextmanager
        order=[]
        @contextmanager
        def key(role):
            order.append("input")
            yield SimpleNamespace(is_set=lambda:False,state="READY")
        def open_page():
            order.append("header")
            return "READY"
        q=SimpleNamespace(refreshing=False,repeats=1,pipe=object(),open=open_page)
        with patch.object(s.web,"key_listener",key),ExitStack() as scope:
            self.assertIsNotNone(s.warm_controls(q,"call",scope)[1])
            self.assertEqual(order,["input","header"])

    def test_closed_or_cold_page_never_uses_a_prewarmed_command(self):
        from contextlib import contextmanager
        for fresh in (True,False):
            markers=[]
            @contextmanager
            def key(role):
                markers.append('open')
                try:yield SimpleNamespace(is_set=lambda:True)
                finally:markers.append('close')
            with patch.object(s.web,"key_listener",key):
                with ExitStack() as stack:
                    q=SimpleNamespace(refreshing=fresh,open=lambda:'DIFFERENT_PAGE')
                    state,k=s.warm_controls(q,'call',stack)
                    self.assertEqual(state,'DIFFERENT_PAGE')
                    self.assertIsNone(k)
            self.assertEqual(markers,['open','close'] if fresh else [])

    def test_return_after_media_does_not_reuse_a_previous_generation(self):
        self.ready()
        self.report.primed_at=self.key.ready_at
        self.key.state="WAIT_MEDIA"
        self.assertEqual(self.run_wait(),"KEYWORD")
        self.assertIsNone(self.report.primed_at)


class Feedback(unittest.TestCase):
    def accepted(self,action="call"):
        key=s.web.KeyLease("none")
        key.action=action
        key._hit.set()
        key._press_exited=True
        key.at=s.web.time.monotonic()
        key.close()
        return key

    def test_tone_once_and_quiet_or_stale_never_play(self):
        from unittest.mock import Mock
        child=Mock()
        child.wait.return_value=0
        with patch.object(s.call,"child",return_value=child) as start,patch.object(s.call,"stop") as stop:
            k=self.accepted()
            self.assertEqual(k.confirm_tone(False),"sent")
            self.assertIsNone(k.confirm_tone(False))
            start.assert_called_once_with("DockKeys.exe","--key-tone")
            stop.assert_called_once_with(child)
            for reason in ("stale","no_press","cancel","mute","none"):
                k=self.accepted()
                if reason=="stale":k.at-=4
                if reason=="no_press":k._hit.clear()
                if reason=="cancel":k._press_exited=False
                if reason=="none":k.action="none"
                self.assertIsNone(k.confirm_tone(reason=="mute"))
            self.assertEqual(start.call_count,1)

    def test_tone_cannot_initiate_a_call_or_fall_back(self):
        for action in ("call","face","hangup"):
            with patch.object(s.call,"child",side_effect=OSError()) as run:
                self.assertEqual(self.accepted(action).confirm_tone(False),"unavailable")
                run.assert_called_once_with("DockKeys.exe","--key-tone")

    def test_tone_setting(self):
        from OrbitDesk import worker
        params=dict(keyword="你好星眸",autostart=False,key="call",muteKeyTone=True)
        self.assertTrue(worker.validate_settings(params)["muteKeyTone"])
        with patch.object(s.web,"settings",return_value=params):
            self.assertTrue(worker.read_settings()["muteKeyTone"])
        for raw in (0,1,None,"true"):
            with self.assertRaises(worker.Refused):
                worker.validate_settings(dict(params,muteKeyTone=raw))
