"""Offline contracts for a second wake after a clean, user-ended call."""
import json
from pathlib import Path
from contextlib import contextmanager
import tempfile, threading, unittest, time
from unittest.mock import patch,Mock
from . import web as w, station as st
from .test_station import sample


class View:
    def __init__(self):
        self.proc=Mock()
        self.proc.poll.return_value=None
        self.tray=threading.Event()
        self.control_source=None
        self.tray_at=None
        self.commands=[]
        self.eof=self.closed=0
        self.live="CALL_UI"
        self.release="RELEASED"

    def receive(self,*a):return "VIEW 12"

    def command(self,name,timeout=3):
        self.commands.append(name)
        return dict(STANDBY="READY",PREPARE="READY",DIAL="DIALING",LIVE=self.live,RELEASE=self.release,RENEW="RENEWED")[name]

    def end_input(self):self.eof+=1
    def close(self):self.closed+=1


class ReturnTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.view=View()
        self.t=0.
        self.bad=False
        self.stuck=False
        self.back=True
        self.meter=Mock()
        self.meter.receive.side_effect=self.read
        self.ticks=0
        self.options={'key':'none','autostart':False,'keyword':'你好青禾'}
        self.report=st.Report()
        for target,key,obj in [
          (w,'HOME',self.root),(st,'STATUS',self.root/'status'),(st,'END_CALL',self.root/'end'),
          (st,'OFF',self.root/'off'),(st,'HANDOFF',self.root/'manual'),(st.call,'STOP',self.root/'stop'),
          (w,'settings',lambda:dict(self.options)),(w,'Pipe',self.start),(w.call,'snapshot',sample),
          (w.time,'monotonic',lambda:self.t),(w.time,'monotonic_ns',lambda:round(1e9*self.t)),(st,'NOW',lambda:self.t)]:
            p=patch.object(target,key,obj);p.start();self.addCleanup(p.stop)
        self.marker=self.root/'Dot'/'choice.v3'
        self.marker.parent.mkdir()
        self.marker.write_bytes(b'fixture marker')

    def start(self,exe,*args):
        if exe.name=='WebMeter.exe':
            self.ticks=0
            return self.meter
        self.assertEqual(exe.name,'DotVoice.exe')
        self.assertFalse(self.view.commands,'unexpected second page launch')
        return self.view

    def read(self,*a):
        self.t+=.21
        self.ticks+=1
        self.assertLess(self.ticks,65)
        if self.ticks==1:
            self.view.live='CALL_UI'
            return json.dumps(sample())
        if self.ticks<10:
            return json.dumps(sample(dock_capture=True,dock_render=True,dock_audible=True))
        self.view.live='RETURNED' if self.back else 'DIALING'
        return json.dumps(sample(foreign_capture=self.bad,dock_render=self.stuck))

    def dial(self,panel=False):
        q=w.Session(panel=panel)
        self.assertEqual(q.open(),"READY")
        self.assertEqual(w.dial(q,self.report,lambda:False,"KEYWORD"),"ENDED")
        return q

    def test_early_return_with_no_mic_has_a_bounded_reason_and_no_second_dial(self):
        for state in ('NOT_ASKED','PENDING','DENIED','MISSING','BUSY','FAILED','OPENED','untrusted'):
            with self.subTest(state=state):
                self.view=View()
                def empty(*args):
                    self.t+=.24
                    self.ticks+=1
                    self.view.live='CALL_UI' if self.ticks<7 else 'RETURNED'
                    return json.dumps(sample())
                self.meter.receive.side_effect=empty
                prior=self.view.command
                def read(name,timeout=3):
                    if name=='CAPTURE_STATE':return state
                    return prior(name,timeout)
                self.view.command=read
                q=w.Session()
                self.assertEqual(q.open(),"READY")
                self.assertEqual(w.dial(q,self.report,lambda:False,"KEY"),"NO_CALL")
                self.assertFalse(q.released)
                self.assertEqual(self.view.commands.count("DIAL"),1)
                self.assertLess(self.report.attempt["finish"],7500)
                trace=st.call_timing(self.report.attempt)
                self.assertEqual(trace.get("capture_status"),state if state!='untrusted' else None)
                self.assertNotIn("capture",trace)
                q.close()

    def _reply_limit(self,arrival,expected):
        # Synthetic session timestamps only. No microphone or network.
        def meter(*a):
            self.ticks+=1
            if self.ticks==1:
                self.t+=.20
                return json.dumps(sample())
            self.assertLess(self.ticks,1000)
            now=self.ticks-1
            self.t+=1.
            self.view.live='CALL_UI'
            return json.dumps(sample(dock_capture=True,dock_render=True,dock_audible=arrival(now)))
        self.meter.receive.side_effect=meter
        q=w.Session()
        self.assertEqual(q.open(),"READY")
        self.assertEqual(w.dial(q,self.report,lambda:False,"KEYWORD"),"CALL_LIMIT")
        trace=st.call_timing(self.report.attempt)
        self.assertEqual(trace.get('limit'),expected)
        self.assertEqual(self.view.commands.count('DIAL'),1)
        return self.ticks-1

    def test_reply_timeout_default_and_opt_in_are_distinct(self):
        self.assertIn(self._reply_limit(lambda t:t<=2,"NO_REPLY_60"),(62,63))

    def test_long_wait_opt_in_extends_only_after_the_first_reply(self):
        self.options['longReplyWait']=True
        self.assertIn(self._reply_limit(lambda t:t<=2 or t==84,"NO_REPLY_180"),(264,265))

    def test_long_wait_does_not_extend_a_call_without_a_single_reply(self):
        self.options['longReplyWait']=True
        self.assertIn(self._reply_limit(lambda t:False,"NO_REPLY_60"),(60,61))

    def test_reply_wait_is_per_call_and_the_absolute_limit_still_wins(self):
        self.options['longReplyWait']=True
        self.assertIn(self._reply_limit(lambda t:t%5==1,"DURATION_900"),(900,901))

    def test_call_limits_only_export_safe_reasons(self):
        for code in ("NO_REPLY_60","NO_REPLY_180","DURATION_900"):
            self.assertEqual(st.call_timing(dict(result="CALL_LIMIT",limit=code)),
                             dict(result="CALL_LIMIT",limit=code))
            self.assertNotIn("limit",st.call_timing(dict(result="ENDED",limit=code)))
        for bad in (None,True,60,"private",[],{}):
            self.assertEqual(st.call_timing(dict(result="CALL_LIMIT",limit=bad)),dict(result="CALL_LIMIT"))

    def test_capture_status_only_exposes_one_bounded_reason_for_a_failed_attempt(self):
        self.assertEqual(st.call_timing(dict(result="ENDED",capture_status="OPENED")),dict(result="ENDED"))
        for bad in ('NotReadableError: details',[],None,'OPENED URL',True):
            self.assertNotIn("capture_status",st.call_timing(dict(result="NO_CALL",capture_status=bad)))

    def test_after_call_wait_for_clean_document_without_retrying_the_old_dial(self):
        self.view.release='RELOADING'
        q=self.dial()
        self.assertTrue(q.released)
        nxt=q.take_next()
        self.assertTrue(nxt.refreshing)
        self.assertEqual(q.handoff, 'FRESH')
        self.assertEqual(st.setup_timing(dict(page=880,ready=1400,resume=1990,handoff=q.handoff))["handoff"],'FRESH')
        self.assertFalse(nxt.verified)
        old=self.t
        prior=self.view.command
        def loading(name,timeout=3):
            if name=="STANDBY" and self.t-old<4:return "NOT_LOADED"
            return prior(name,timeout)
        self.view.command=loading
        with patch.object(w.time,"sleep",side_effect=lambda t:setattr(self,"t",self.t+t)):
            self.assertEqual(nxt.open(),"READY")
        self.assertGreaterEqual(self.t-old,4)
        self.assertEqual(self.view.commands.count("DIAL"),1)
        self.assertEqual(self.view.commands.count("PREPARE"),1)
        self.assertEqual(self.view.commands.count("RELEASE"),1)
        self.assertEqual(w.dial(q,self.report,lambda:False,"KEYWORD"),"STALE")
        self.assertEqual(w.dial(nxt,self.report,lambda:False,"KEYWORD"),"ENDED")
        self.assertEqual(self.view.commands.count("DIAL"),2)
        q.close();nxt.close()

    def test_reload_never_lends_a_key_to_a_loading_or_different_conversation(self):
        self.view.release='RELOADING'
        q=self.dial();nxt=q.take_next()
        self.assertIsNotNone(nxt)
        self.assertEqual(w.dial(nxt,self.report,lambda:False,"KEYWORD"),"STALE")
        self.view.command=lambda *a,**k:"NOT_LOADED"
        nxt.waiting=lambda:False
        self.assertEqual(nxt.open(),"PAUSED")
        self.assertFalse(nxt.verified)
        self.assertEqual(self.view.commands.count("DIAL"),1)
        q.close();nxt.close()

    def test_return_revokes_lease_and_tray_click_before_another_trigger(self):
        q=self.dial()
        self.assertIn("RELEASE",self.view.commands)
        self.assertLess(self.t,4)
        self.assertEqual(self.view.eof,0)
        self.view.tray.set();self.view.control_source='TRAY';self.view.tray_at=self.t
        newer=q.take_next()
        self.assertIsNotNone(newer)
        self.assertIsNone(q.take_next())
        self.assertEqual(w.dial(q,self.report,lambda:False,"KEYWORD"),"STALE")
        self.assertFalse(newer.pipe.tray.is_set())
        self.assertIsNone(newer.pipe.control_source)
        self.assertIsNone(newer.pipe.tray_at)
        self.assertEqual(newer.open(),"READY")
        self.assertEqual(self.view.commands.count("STANDBY"),2)
        self.assertEqual(self.view.commands.count("DIAL"),1)
        self.assertEqual(w.dial(newer,self.report,lambda:False,"TRAY"),"STALE")
        self.assertEqual(w.dial(newer,self.report,lambda:False,"KEYWORD"),"ENDED")
        self.assertEqual(self.view.commands.count("DIAL"),2)
        q.close();newer.close()
        self.assertEqual(self.view.closed,1)
        self.assertEqual(self.report.hits,2)

    def test_first_standby_check_after_handoff_keeps_two_observations_with_a_shorter_gap(self):
        for repeat,first in ((1,'CHECKING'), (0,'CHECKING'), (1,'NOT_LOADED')):
            q=w.Session()
            q.pipe=View()
            q.repeats=repeat
            q.pipe.command=Mock(side_effect=[first,'READY'])
            with patch.object(w.time,'sleep') as delay:
                self.assertEqual(q.ready(3),"READY")
                self.assertEqual(q.pipe.command.call_count,2)
                delay.assert_called_once()
                elapsed=delay.call_args.args[0]
                self.assertGreaterEqual(elapsed,.2)
                if repeat and first=='CHECKING':self.assertLess(elapsed,.26)
                else:self.assertEqual(elapsed,.35)
            self.assertFalse(q.used)
            self.assertFalse(q.verified)

    def test_keep_identity_failures_distinct_from_a_passive_timeout(self):
        for state,expected in (("NO_DOT_CALL","NO_DOT_CALL"),("NOT_LOADED","HOST_TIMEOUT"),
                ("PAGE_NETWORK","PAGE_NETWORK"),("CHECKING","HOST_TIMEOUT"),("IN_USE","IN_USE")):
            q=w.Session()
            q.pipe=View()
            q.pipe.command=Mock(return_value=state)
            q.waiting=Mock(return_value=True)
            def wait(n):self.t+=n
            with patch.object(w.time,"sleep",side_effect=wait):
                self.assertEqual(q.ready(.76),expected)
            self.assertFalse(q.used)
            self.assertFalse(q.verified)
            self.assertTrue(all(c.args==("STANDBY",) for c in q.pipe.command.call_args_list))

    def test_disable_while_page_is_loading_exits_without_rearming_or_sending_a_trigger(self):
        q=w.Session()
        q.pipe=View()
        q.pipe.command=Mock(side_effect=["NOT_LOADED","READY"])
        q.waiting=Mock(return_value=False)
        with patch.object(w.time,"sleep") as wait:
            self.assertEqual(q.ready(3),"PAUSED")
        wait.assert_not_called()
        q.pipe.command.assert_called_once_with("STANDBY")
        self.assertFalse(q.used)
        self.assertFalse(q.verified)

    def test_active_dialog_never_restarts_the_standby_timer(self):
        q=w.Session()
        q.pipe=View()
        q.used=True
        q.pipe.command=Mock(side_effect=["PREPARING","READY"])
        q.waiting=Mock(return_value=False)
        with patch.object(w.time,"sleep"):
            self.assertEqual(q.ready(3),"READY")
        q.waiting.assert_not_called()

    def test_clean_handoff_requires_two_headers_and_multiple_quiet_samples_in_under_300ms(self):
        first=[]
        def reading(*args):
            self.ticks+=1
            self.t+=.25 if self.ticks<10 else .06
            self.assertLess(self.ticks,50)
            if self.ticks==1:return json.dumps(sample())
            if self.ticks<10:return json.dumps(sample(dock_capture=True,dock_render=True,dock_audible=True))
            if not first:first.append(self.t)
            self.view.live='RETURNED'
            return json.dumps(sample())
        self.meter.receive.side_effect=reading
        q=self.dial()
        self.assertTrue(q.released)
        self.assertGreaterEqual(self.t-first[0],.15)
        self.assertLess(self.t-first[0],.30)
        self.assertEqual(self.view.commands.count('RELEASE'),1)
        q.close()

    def _rapid_samples(self, *, tail=0., cadence=.06, patch_sample=None, slow_after=None):
        # First loss of capture is observed on a normal 250 ms call boundary.
        # A continued renderer is checked every 60 ms in the native meter.
        self.view=View()
        self.t=0.
        self.report=st.Report()
        self.report.web=True
        turns=[]
        first=[]
        release=[]
        prior=self.view.command
        def invoke(name,timeout=3):
            if first and name=='LIVE':turns.append((self.t-first[0],self.view.live))
            if name=='RELEASE':release.append(self.t-first[0])
            return prior(name,timeout)
        self.view.command=invoke
        def reading(*args):
            self.ticks+=1
            self.t+=.25 if self.ticks<=10 else cadence
            self.assertLess(self.ticks,130)
            if self.ticks==1:return json.dumps(sample())
            if self.ticks<10:
                return json.dumps(sample(dock_capture=True,dock_render=True,dock_audible=True))
            if not first:first.append(self.t)
            if 'RELEASE' in self.view.commands:return json.dumps(sample())
            if self.ticks==slow_after:self.t+=.19
            elapsed=self.t-first[0]
            self.view.live='RETURNED'
            chime=.06<=elapsed<tail
            d=sample(dock_render=True,dock_zero=not chime,dock_audible=chime)
            if patch_sample:patch_sample(self.ticks-10,d)
            return json.dumps(d)
        self.meter.receive.side_effect=reading
        q=self.dial()
        self.assertEqual(self.view.commands.count('DIAL'),1)
        self.assertTrue(q.released)
        self.assertEqual(q.handoff,'ZERO')
        self.assertEqual(len(release),1)
        q.close()
        return release[0],turns

    def test_high_rate_silent_renderer_can_release_after_repeated_independent_checks(self):
        for tail in (0.,.17,1.76,2.08):
            with self.subTest(tail=tail):
                elapsed,turns=self._rapid_samples(tail=tail)
                self.assertGreaterEqual(elapsed-tail,.29)
                self.assertLess(elapsed-tail,.55)
                self.assertGreaterEqual(sum(name=='RETURNED' and at>=tail for at,name in turns),3)

    def test_high_rate_drain_never_bridges_a_blip_or_lost_track(self):
        for variant in ('noise','low','uncertain','mic','changed','unknown','late'):
            with self.subTest(case=variant):
                def patch_sample(i,d):
                    if i!=4:return
                    if variant=='noise':d.update(dock_audible=True,dock_zero=False)
                    if variant=='low':d['dock_zero']=False
                    if variant=='uncertain':d['diagnostic']='shared_session_excluded'
                    if variant=='mic':d['dock_capture']=True
                    if variant=='changed':self.view.live='DIALING'
                    if variant=='unknown':d.pop('dock_zero')
                elapsed,turns=self._rapid_samples(patch_sample=patch_sample,
                                                   slow_after=14 if variant=='late' else None)
                after=.43 if variant=='late' else .24
                self.assertGreaterEqual(elapsed-after,.29)
                self.assertGreaterEqual(sum(name=='RETURNED' and at>after+.001 for at,name in turns),3)

    def test_sparse_renderer_samples_keep_full_drain_time(self):
        for delay in (.15,.22,.25):
            with self.subTest(cadence=delay):
                elapsed,_=self._rapid_samples(cadence=delay)
                self.assertGreaterEqual(elapsed,.78)

    def test_silent_return_overlaps_header_checks_with_a_full_quiet_interval(self):
        self.stuck=True
        self.report.web=True
        first=[]
        original=self.read
        def reading(*args):
            d=json.loads(original(*args))
            if self.ticks>=10:
                if not first:first.append(self.t)
                d['dock_zero']=True
                if 'RELEASE' in self.view.commands:
                    d.update(dock_render=False,dock_zero=False)
            return json.dumps(d)
        self.meter.receive.side_effect=reading
        q=self.dial()
        self.assertTrue(q.released)
        self.assertGreaterEqual(self.t-first[0],.78)
        self.assertLess(self.t-first[0],1.27)
        self.assertEqual(q.handoff,'ZERO')
        self.assertEqual(self.view.commands.count('DIAL'),1)
        q.close()

    def test_digital_zero_streak_may_not_span_positive_or_missing_samples(self):
        for variant in ('reappeared','missing','gap','button','other'):
            self.view=View()
            self.t=0
            self.stuck=True
            first=[]
            def reading(*args):
                d=json.loads(self.read(*args))
                if self.ticks>=10:
                    d['dock_zero']=True
                    if self.ticks==13:
                        if variant=='reappeared':d['dock_audible']=True
                        if variant=='missing':d.pop('dock_zero')
                        if variant=='gap':self.t+=.62
                        if variant=='button':self.view.live='DIALING'
                        if variant=='other':d['diagnostic']=True
                        first.append(self.t)
                    if 'RELEASE' in self.view.commands:
                        d.update(dock_render=False,dock_zero=False)
                return json.dumps(d)
            self.meter.receive.side_effect=reading
            q=self.dial()
            self.assertTrue(q.released)
            interval=self.t-first[0]-.21
            self.assertGreaterEqual(interval,.78 if variant!='button' else .60)
            self.assertEqual(self.view.commands.count('DIAL'),1)
            q.close()

    def test_handoff_reason_codes_identify_fallback_without_raw_browser_messages(self):
        for case,expected in (('clean','IDLE'),('view','BUTTON'),('audio','PLAYBACK'),
                              ('refused','RESET'),('gap','DRAIN'),('mic','TRACK'),('cap','LIMIT')):
            self.view=View()
            self.t=0
            self.stuck=case in ('audio','gap')
            self.back=case!='view'
            if case=='refused':self.view.release='RELOAD'
            def reading(*args):
                d=json.loads(self.read(*args))
                if self.ticks>=10:
                    if case=='gap':d['dock_zero']=True
                    if case=='mic':self.view.live='MIC'
                return json.dumps(d)
            self.meter.receive.side_effect=reading
            q=w.Session()
            self.assertEqual(q.open(),"READY")
            if case=='cap':q.repeats=7
            self.assertEqual(w.dial(q,self.report,lambda:False,"KEYWORD"),"ENDED")
            self.assertEqual(q.handoff,expected,case)
            self.assertEqual(q.released,case=='clean',case)
            self.assertEqual(self.view.commands.count('DIAL'),1)
            q.close()

    def test_shortcut_diagnostics_carry_only_into_actual_ready_after_the_same_call(self):
        for code in ('IDLE','ZERO','DRAIN','BUTTON','TRACK','PLAYBACK','LIMIT','RESET','UI','SIGNAL'):
            sample=dict(page=230,ready=1443,resume=2555,handoff=code)
            self.assertEqual(st.setup_timing(sample),sample)
            self.assertNotIn("handoff",st.setup_timing(dict(sample,resume=None)))
        for bad in ('real nickname',[],{},False,1,None,'__proto__','constructor'):
            self.assertNotIn("handoff",st.setup_timing(dict(sample,handoff=bad)))
        seen=[]
        def listener(det,report,cancel):
            report.mark("LOCAL_KEYWORD",True)
            seen.append(dict(report.setup))
            return 'KEYWORD' if len(seen)==1 else 'PAUSED'
        with patch.object(w,'key_listener',self.keys),patch.object(st,'listen',side_effect=listener):
            self.report.begin_setup()
            self.assertEqual(st.web_round(None,self.report,self.options),'PAUSED')
        self.assertEqual(len(seen),2)
        self.assertNotIn("handoff",seen[0])
        self.assertEqual(seen[1].get("handoff"),"IDLE")
        self.assertEqual(self.view.commands.count('DIAL'),1)

    def test_no_display_confirmation_or_remaining_output_waits_full_timeout(self):
        for self.back,self.stuck in ((False,False),(True,True)):
            self.t=0
            self.view=View()
            q=self.dial()
            self.assertGreater(self.t,6)
            self.assertNotIn("RELEASE",self.view.commands)
            self.assertEqual(self.view.eof,1)
            self.assertIsNone(q.take_next())
            q.close()

    def test_trailing_zero_render_requires_returned_button_and_clean_post_release(self):
        self.stuck=True
        original=self.read
        def padded(*args):
            d=json.loads(original(*args))
            if self.ticks>=10:
                d['dock_zero']=True
                if 'RELEASE' in self.view.commands:
                    d.update(dock_render=False,dock_zero=False)
            return json.dumps(d)
        self.meter.receive.side_effect=padded
        q=self.dial()
        self.assertIn('RELEASE',self.view.commands)
        self.assertTrue(3<=self.t<5)
        self.assertIsNotNone(q.take_next())
        self.assertEqual(self.view.commands.count('DIAL'),1)

    def test_do_not_treat_quiet_or_unowned_output_as_released(self):
        original=self.read
        self.stuck=True
        for value,visible,sound in [(False,True,False),(1,True,False),(True,False,False),(True,True,True)]:
            self.view=View()
            self.back=visible
            self.t=0
            def padded(*args):
                d=json.loads(original(*args))
                if self.ticks>=10:d.update(dock_zero=value,dock_audible=sound)
                return json.dumps(d)
            self.meter.receive.side_effect=padded
            q=self.dial()
            self.assertNotIn('RELEASE',self.view.commands)
            self.assertIsNone(q.take_next())
            self.assertGreater(self.t,6)
            q.close()

    def test_never_rearm_if_zero_stream_does_not_close(self):
        self.stuck=True
        original=self.read
        def padded(*args):
            d=json.loads(original(*args))
            if self.ticks>=10:d['dock_zero']=True
            return json.dumps(d)
        self.meter.receive.side_effect=padded
        q=self.dial()
        self.assertIn('RELEASE',self.view.commands)
        self.assertIsNone(q.take_next())
        self.assertEqual(self.view.eof,1)
        self.assertEqual(self.view.commands.count('DIAL'),1)
        q.close()

    def test_first_generation_local_choice_and_new_choice_are_never_confused(self):
        with tempfile.TemporaryDirectory() as name,patch.object(w,"HOME",Path(name)/"OrbitDesk"):
            old=Path(name)/"OrbitMimi"/"mimi.v1"
            old.parent.mkdir()
            old.write_bytes(b'local marker')
            initial=w.BIND.revision()
            self.assertIsNotNone(initial)
            q=self.dial()
            next_call=q.take_next()
            self.assertIsNotNone(next_call)
            target=w.HOME/"Dot"/"choice.v2"
            target.parent.mkdir(parents=True)
            target.write_bytes(b'local marker')
            self.assertNotEqual(initial,w.BIND.revision())
            self.assertEqual(next_call.open(),"STALE")
            self.assertEqual(self.view.commands.count("DIAL"),1)
            next_call.close()

    def test_binding_and_dock_change_discard_idle_view(self):
        for f in (self.marker,self.root/"dock.json"):
            self.view=View()
            q=self.dial()
            f.write_bytes(b'changed marker of different length')
            self.assertIsNone(q.take_next())
            q.close()
            self.assertEqual(self.view.closed,1)

    def test_recheck_prevents_redial_after_binding_change(self):
        q=self.dial()
        newer=q.take_next()
        self.assertEqual(newer.open(),'READY')
        self.marker.write_bytes(b'changed')
        self.assertEqual(w.dial(newer,self.report,lambda:False,"KEYWORD"),"STALE")
        self.assertEqual(self.view.commands.count('DIAL'),1)
        newer.close()

    def test_foreign_capture_aborts_without_rearming(self):
        self.bad=True
        q=w.Session()
        self.assertEqual(q.open(),'READY')
        self.assertEqual(w.dial(q,self.report,lambda:False,'KEYWORD'),'ROUTE_CONFLICT')
        self.assertNotIn('RELEASE',self.view.commands)
        self.assertEqual(self.view.eof,1)
        self.assertIsNone(q.take_next())

    def test_return_breakdown_is_bounded_sequential_and_only_includes_durations(self):
        good=dict(header=600,retire=950,quiet=1180,media=1460,mic=2450,capture=2920)
        data=dict(page=220,ready=2100,resume=3400,handoff="ZERO",steps=good)
        self.assertEqual(st.setup_timing(data),data)
        self.assertNotIn('steps',st.setup_timing(dict(data,resume=None)))
        for key,x in [('quiet',3499),('media',True),('retire',-12),('header','nickname'),('mic',3)]:
            self.assertNotIn('steps',st.setup_timing(dict(data,steps={**good,key:x})))
        self.assertEqual(st.setup_timing(dict(data,steps=dict(good,nickname="name"))),data)
        self.stuck=True
        self.report.web=True
        def read(*args):
            d=json.loads(self.read(*args))
            if self.ticks>=10:
                d["dock_zero"]=True
                if "RELEASE" in self.view.commands:d.update(dock_render=False,dock_zero=False)
            return json.dumps(d)
        self.meter.receive.side_effect=read
        q=self.dial()
        self.report.last_result="ENDED"
        self.report.handoff=q.handoff
        self.report.begin_setup();self.t+=.2;self.report.page_ready()
        self.report.return_mark('media')
        self.report.return_mark('mic')
        self.t+=.6;self.report.return_mark('capture')
        self.t+=.2;self.report.mark("LOCAL_KEYWORD",True)
        result=self.report.setup
        self.assertEqual(result["handoff"],"ZERO")
        self.assertEqual(list(result["steps"]),list(good))
        self.assertEqual(result["steps"]["capture"],result["resume"]-200)
        self.report.trigger('KEYWORD')
        self.assertFalse(self.report.return_steps)
        q.close()

    def test_rearm_latency_uses_first_release_and_only_the_very_next_listen(self):
        q=self.report
        q.web=True
        q.trigger('KEYWORD')
        self.t+=1
        q.mark("RELEASING")
        self.t+=.5
        q.mark("RELEASING")
        self.t+=.2
        q.finish("ENDED")
        q.last_result="ENDED"
        q.mark("ENDED",True)
        q.begin_setup()
        self.t+=.38
        q.page_ready()
        self.t+=.79
        q.mark("LOCAL_KEYWORD")
        self.assertEqual(q.setup,dict(page=380,ready=1170,resume=1870))
        q.trigger("KEYWORD")
        self.t+=.3
        q.mark("RELEASING")
        q.mark("LISTENING")
        self.t+=1
        q.finish("ROUTE_CONFLICT")
        q.last_result="ROUTE_CONFLICT"
        q.begin_setup()
        q.page_ready()
        self.t+=.36
        q.mark("LOCAL_KEYWORD")
        self.assertNotIn("resume",q.setup)

    def test_cooldown_is_only_short_for_an_actual_end(self):
        self.assertLess(st.retry_delay("KEYWORD","ENDED"),.5)
        for outcome in ("NO_CALL","NO_DUPLEX","ROUTE_CONFLICT","STOPPED",None):
            self.assertEqual(st.retry_delay("KEYWORD",outcome),4)
        for bad in (None,True,"300",64,91000,-2):
            self.assertEqual(st.setup_timing({'page':30,'ready':500,'resume':bad}),{'page':30,'ready':500})

    def test_manual_one_shot_and_failed_reset_close(self):
        for panel in (True,False):
            self.view=View()
            self.view.release='RELOAD'
            q=self.dial(panel)
            self.assertEqual('RELEASE' in self.view.commands,not panel)
            self.assertEqual(self.view.eof,1)
            self.assertIsNone(q.take_next())

    @contextmanager
    def keys(self,action):
        self.assertEqual(action,'none')
        yield threading.Event()

    def test_two_natural_ends_then_wait_for_third_fresh_trigger(self):
        def ready(det,report,cancel):
            self.assertFalse(cancel())
            report.mark("LOCAL_KEYWORD")
            if report.hits==2:return 'ROTATE'
            return 'KEYWORD'
        with patch.object(w,'key_listener',self.keys),patch.object(st,"listen",side_effect=ready) as listen:
            self.assertEqual(st.web_round(None,self.report,self.options),'ROTATE')
        self.assertEqual(listen.call_count,3)
        self.assertEqual(self.view.commands.count('DIAL'),2)
        self.assertEqual(self.view.commands.count('RELEASE'),2)
        self.assertEqual(self.view.commands.count('STANDBY'),3)
        self.assertEqual(self.view.closed,1)

    def test_idle_rotation_renews_document_without_arming_media(self):
        q=w.Session()
        self.assertEqual(q.open(),"READY")
        self.assertFalse(q.renew_idle())
        self.t+=1800
        self.assertTrue(q.renew_idle())
        self.assertFalse(q.renew_idle())
        newer=q.take_next()
        self.assertIsNotNone(newer)
        self.assertFalse(newer.verified)
        self.assertEqual(w.dial(newer,self.report,lambda:False,"KEYWORD"),"STALE")
        self.assertEqual(newer.open(),"READY")
        self.assertFalse(newer.renew_idle())
        self.assertEqual(self.view.commands,["STANDBY","RENEW","STANDBY"])
        self.assertEqual(self.report.hits,0)
        self.assertEqual(self.report.prepared,0)
        self.assertIsNone(q.take_next())
        q.close();newer.close()
        self.assertEqual(self.view.closed,1)

    def test_cannot_retain_failed_or_changed_document_or_ui_event_on_rotation(self):
        for mode in ("short","changed","panel","pending","drop","after","end","limit","used"):
            with self.subTest(mode=mode):
                self.view=View()
                q=w.Session(panel=mode=="panel")
                self.assertEqual(q.open(),"READY")
                self.t+=1 if mode=="short" else 1800
                if mode=="changed":self.marker.write_bytes(b"new"+str(self.t).encode())
                if mode=="pending":q.pipe.tray.set()
                if mode=="end":q.pipe.proc.poll.return_value=1
                if mode=="limit":q.repeats=7
                if mode=="used":q.used=True
                if mode=="drop":q.pipe.command=Mock(return_value="RELOAD")
                if mode=="after":
                    def renew(*args,**kwargs):
                        q.pipe.tray.set()
                        return "RENEWED"
                    q.pipe.command=renew
                self.assertFalse(q.renew_idle())
                self.assertIsNone(q.take_next())
                self.assertNotIn("PREPARE",self.view.commands)
                self.assertNotIn("DIAL",self.view.commands)
                q.close()

    def test_rotate_releases_old_listener_and_rechecks_options_and_snapshot(self):
        for cause in ("safe","conflict","settings","stop"):
            self.view=View()
            self.report=st.Report()
            self.options['key']='none'
            st.OFF.unlink(missing_ok=True)
            calls=[]
            def ready(det,report,cancel):
                calls.append(len(self.view.commands))
                report.mark("LOCAL_KEYWORD")
                if len(calls)>1:return "PAUSED"
                self.t+=1800
                if cause=="stop":st.OFF.touch()
                return "ROTATE"
            fresh=dict(self.options)
            def status():
                if cause=="settings":self.options['key']='face'
                return sample(foreign_capture=cause=="conflict")
            with patch.object(w,'key_listener',self.keys),patch.object(st,"listen",side_effect=ready),patch.object(st.call,"snapshot",side_effect=status):
                result=st.web_round(None,self.report,fresh)
            self.assertEqual(result,'MIC_BUSY' if cause=="conflict" else "PAUSED")
            self.assertEqual(len(calls),2 if cause=='safe' else 1)
            self.assertEqual(self.view.commands,["STANDBY","RENEW","STANDBY"] if cause=="safe" else ["STANDBY"])
            self.assertEqual(self.report.hits,0)
            self.assertEqual(self.view.closed,1)

    def test_user_stop_seen_before_reopening(self):
        def stop():
            if "RELEASE" in self.view.commands:return True
            return False
        with patch.object(w,'key_listener',self.keys),patch.object(st,"listen",return_value='KEYWORD') as listen,patch.object(st,'paused',side_effect=stop):
            st.web_round(None,self.report,self.options)
        self.assertEqual(listen.call_count,1)
        self.assertEqual(self.view.commands.count("DIAL"),1)
        self.assertEqual(self.view.closed,1)
