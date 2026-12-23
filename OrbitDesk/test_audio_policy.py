"""No actual capture, playback, WebView or Windows device access."""
from contextlib import ExitStack
import io
import json
import unittest
from unittest.mock import Mock,patch
from OrbitDesk import worker


web=worker.web
s=worker.station
IDLE=dict(dock_mics=1,dock_speakers=1,ok=True,unlocked=True,dock_roles=0,dock_capture=False,
          dock_render=False,dock_audible=False,other_capture=False,other_render=False,
          foreign_capture=False,foreign_render=False)


class Trial(unittest.TestCase):
    def setUp(self):
        self.order=[]
        self.first=dict(IDLE)
        self.test=ExitStack()
        self.addCleanup(self.test.close)
        self.meter=Mock()
        self.meter.receive.side_effect=[json.dumps(IDLE),json.dumps(dict(IDLE,foreign_render=True))]
        self.meter.close.side_effect=lambda:self.order.append('meter released')
        self.service=self.test.enter_context(patch.object(web,"Pipe",return_value=self.meter))
        self.test.enter_context(patch.object(web.call,"snapshot",side_effect=lambda:self.first))
        self.session=Mock(used=False,browser="111")
        self.session.ready.return_value="READY"
        self.session.pipe.command.return_value="DIALING"
        self.session.pipe.end_input.side_effect=lambda:self.order.append('release requested')
        self.report=s.Report()
        self.report.mark=Mock()
        self.stop=Mock(return_value=False)
    def trigger(self):
        code=web.dial(self.session,self.report,self.stop,"KEYWORD")
        self.assertEqual(self.report.attempt["result"],code)
        self.assertEqual(s.call_timing(self.report.attempt)["result"],code)
        return code
    def test_monitor_changes_do_not_stop_the_selected_pair(self):
        # Monitor on, unplugged, no default, Windows fallback, on again.
        meter=worker.live.DockSignal()
        call=web.call.Call(0)
        for n,(mask,missing) in enumerate(((0,0),(4,0),(0,7),(7,0),(2,4),(0,0)),1):
            d=dict(IDLE,dock_roles=mask,unresolved_roles=missing)
            with self.subTest(mask=mask,missing=missing):
                self.assertIsNone(s.reason(d))
                self.assertTrue(web.call.idle(d))
                self.assertIsNone(web.route_problem(d,idle=True))
                meter.record(n,d)
                self.assertFalse(meter.offline(n))
                self.assertEqual(call.tick(d,n),"WAIT_FOR_USER_CALL")
        for n,mask in enumerate((0,7,0),7):
            d=dict(IDLE,dock_roles=mask,dock_capture=True,dock_render=True,dock_audible=mask!=0)
            self.assertIsNone(web.route_problem(d))
            self.assertEqual(call.tick(d,n),"SPEAKING" if mask else "LISTENING")
        self.assertTrue(call.duplex and call.heard)
        self.assertEqual(call.tick(dict(IDLE,dock_roles=7),15),"ENDED")

    def test_monitor_fallback_is_not_a_permit_for_other_sessions(self):
        for extra,why,issue in ((dict(foreign_capture=True),"MIC_BUSY","INPUT_BUSY"),
                                (dict(foreign_render=True),"AUDIO_BUSY","OUTPUT_BUSY"),
                                (dict(other_render=True),"OTHER_OUTPUT","OUTPUT_CHANGED"),
                                (dict(other_capture=True),"OTHER_INPUT","INPUT_CHANGED"),
                                (dict(dock_mics=0),"DOCK_OFFLINE","MIC_LOST"),
                                (dict(dock_speakers=0),"DOCK_OFFLINE","SPEAKER_LOST"),
                                (dict(unlocked=False),"LOCKED","LOCK")):
            d=dict(IDLE,dock_roles=7,**extra)
            self.assertEqual(s.reason(d),why)
            self.assertEqual(web.route_problem(d),issue)
        for extra in (dict(dock_roles=True),dict(dock_roles=8),dict(dock_roles=-1),
                      dict(unresolved_roles="0"),dict(dock_roles=4,unresolved_roles=4)):
            d=dict(IDLE,**extra)
            self.assertEqual(s.reason(d),"NO_METER")
            self.assertEqual(web.route_problem(d),"METER")
            self.assertFalse(web.call.idle(d))

    def test_default_does_not_abort_before_the_first_real_conflict(self):
        self.first=dict(IDLE,dock_roles=7)
        self.meter.receive.side_effect=[json.dumps(dict(IDLE,unresolved_roles=7)),
                                        json.dumps(dict(IDLE,dock_roles=7,foreign_render=True))]
        self.assertEqual(self.trigger(),"ROUTE_CONFLICT")
        self.assertEqual(self.report.attempt["issue"],"OUTPUT_BUSY")
        self.assertEqual(self.meter.receive.call_count,2)
        self.assertTrue(self.session.pipe.command.called)

    def test_default_is_a_notice_not_a_disconnect(self):
        from OrbitDesk import worker as w
        listener=dict(running=True,web=True,state="LOCAL_KEYWORD",key_status="READY",key_action="call",
                      at=1000,dual_ready=True,hit=0)
        with patch.object(w,"band_exec",return_value={"devices":[]}),patch.object(w.time,"time",return_value=1001),\
             patch.object(w.docks,"chosen",return_value="8352"),patch.object(w.docks,"configure",return_value="8352"),\
             patch.object(w.station,"status",return_value=listener),patch.object(w.live,"info",return_value={"running":False}),\
             patch.object(w,"read_settings",return_value={}),patch.object(w.web.BIND,"is_file",return_value=True):
            for roles,unknown,label in ((0,0,"elsewhere"),(7,0,"dock"),(1,0,"dock"),
                                        (4,0,"communications"),(0,7,"unknown"),(0,0,"elsewhere")):
                with patch.object(w.audio,"snapshot",return_value=dict(IDLE,dock_roles=roles,unresolved_roles=unknown)):
                    view=w.status()
                    self.assertTrue(view["dock"]["online"] and view["dock"]["safe"])
                    self.assertTrue(view["voice"]["dual_ready"])
                    self.assertNotIn("expression",view["voice"])
                    self.assertEqual(view["dock"]["default_output"],label)

    def test_abort_is_sent_before_waiting_for_the_meter(self):
        self.assertEqual(self.trigger(),"ROUTE_CONFLICT")
        self.assertEqual(self.order,["release requested","meter released"])
    def test_bad_meter_data_releases_first(self):
        self.meter.receive.side_effect=["bad data"]
        with self.assertRaises(ValueError):self.trigger()
        self.assertEqual(self.order,["release requested","meter released"])
        self.session.pipe.command.assert_not_called()
    def test_cancel_after_preparation_without_meter(self):
        self.stop.side_effect=[False,False,True]
        self.assertEqual(self.trigger(),"CANCELLED")
        self.assertEqual(self.order,["release requested"])
        self.service.assert_not_called()
        self.session.pipe.command.assert_not_called()
    def test_no_activation_after_long_snapshot(self):
        with patch.object(web.time,"monotonic_ns",side_effect=[0,3_100_000_000]):
            self.assertEqual(self.trigger(),"STALE")
        self.session.ready.assert_not_called()
        self.service.assert_not_called()
    def test_invalid_meter_and_competing_sessions_block_before_grant(self):
        for change in [dict(dock_roles=8),dict(another=True,dock_audible=True),dict(unlocked=False),
                       dict(foreign_capture=True),dict(dock_speakers=2)]:
            self.first=dict(IDLE,**change)
            self.session.used=False
            self.assertEqual(self.trigger(),"ROUTE_CONFLICT")
        self.service.assert_not_called()
        self.session.ready.assert_not_called()
    def test_invalid_timing_and_errors_are_not_copied_from_webpage(self):
        for raw in ["DOCK_OK_OK","DOCK_URL_PRIVATE","DOCK_NONE_OK_EXTRA","DOCK_OK","ANYTHING","READY_"]:
            self.session.ready.return_value=raw
            self.session.used=False
            self.assertEqual(self.trigger(),"WEB_NOT_READY")
        self.service.assert_not_called()
    def test_audio_failure_has_specific_fixed_explanation_and_no_retry(self):
        cases={"DOCK_HIDDEN_OK":"WEB_LABELS","DOCK_MANY_OK":"WEB_MULTIPLE",
               "DOCK_ABSENT_ABSENT":"WEB_PAIR","DOCK_NONE_OK":"WEB_INPUT",
               "DOCK_OK_ABSENT":"WEB_OUTPUT","DOCK_FORMAT_NONE":"WEB_LABELS",
               "ERROR":"WEB_ROUTE","DIFFERENT_PAGE":"DIFFERENT_PAGE","IN_USE":"IN_USE",
               "NO_DOT_CALL":"NO_DOT_CALL","AMBIGUOUS":"AMBIGUOUS","HOST_TIMEOUT":"HOST_TIMEOUT"}
        for raw,want in cases.items():
            self.session.ready.return_value=raw
            self.session.used=False
            self.assertEqual(self.trigger(),want)
            self.assertIn(want,worker.live.CALL_FAILURES)
        self.service.assert_not_called()
        self.session.pipe.command.assert_not_called()
    def test_communicated_cancellation_outranks_late_meter_samples(self):
        self.stop.side_effect=[False,False,False,True]
        self.assertEqual(self.trigger(),"CANCELLED")
        self.session.pipe.command.assert_not_called()
        self.assertEqual(self.order,["release requested","meter released"])


class GenericDevices(unittest.TestCase):
    def test_recorder_on_a_different_microphone_does_not_reserve_the_dock(self):
        # The source meters own endpoint identity. Python receives booleans only.
        for src in (web.HOST.parent/"DotCallMeter.cs",web.HOST/"WebMeter.cs"):
            with self.subTest(meter=src.name):
                body=src.read_text("utf-8-sig")
                self.assertNotIn("if(capture && foreign)foreignCapture=true;",body)
                self.assertIn("if(dock && capture && foreign)foreignCapture=true;",[row.strip() for row in body.splitlines()])
                self.assertIn("if(capture) { if(dock)mic=true; else elseMic=true; }",body)

    def test_dock_busy_and_wrong_endpoint_are_still_guarded(self):
        self.assertIsNone(s.reason(IDLE))
        self.assertTrue(web.call.idle(IDLE))
        self.assertIsNone(web.route_problem(dict(IDLE,dock_capture=True,dock_render=True)))
        for key,standby,issue in [('foreign_capture','MIC_BUSY','INPUT_BUSY'),
                                   ('foreign_render','AUDIO_BUSY','OUTPUT_BUSY'),
                                   ('other_capture','OTHER_INPUT','INPUT_CHANGED'),
                                   ('other_render','OTHER_OUTPUT','OUTPUT_CHANGED')]:
            with self.subTest(key=key):
                row=dict(IDLE,**{key:True})
                self.assertEqual(s.reason(row),standby)
                self.assertFalse(web.call.idle(row))
                self.assertEqual(web.route_problem(dict(row,dock_capture=True,dock_render=True)),issue)

    def test_diagnostics_never_require_a_particular_monitor_or_export_process_names(self):
        for src in (web.HOST.parent/"DotCallMeter.cs",web.HOST/"WebMeter.cs"):
            body=src.read_text("utf-8-sig")
            for token in ("displayDefaults","display_roles",'args[0]=="--routes"', "process.ProcessName,pid"):
                self.assertEqual(body.find(token),-1,token)
            self.assertIn("dockDefaults",body)
            self.assertIn("Match(label,false)",body)


class Diagnostic(unittest.TestCase):
    def test_standby_inspection_only_requests_non_media_stage(self):
        child=Mock()
        child.receive.return_value="VIEW 1"
        child.command.side_effect=["CHECKING","READY"]
        with patch.object(web,"Pipe",return_value=child) as launch,patch.object(web.BIND,"is_file",return_value=True),\
                patch.object(web.time,"sleep"):
            self.assertEqual(web.probe(),{"state":"READY"})
        launch.assert_called_once_with(web.HOST/"DotVoice.exe","--verify-standby")
        self.assertEqual([m.args[0] for m in child.command.call_args_list],["STANDBY","STANDBY"])
        child.close.assert_called_once()

    def test_missing_user_binding_does_not_start_a_renderer(self):
        with patch.object(web,"Pipe") as launch,patch.object(web.BIND,"is_file",return_value=False):
            self.assertEqual(web.probe(),{"state":"NOT_BOUND"})
        launch.assert_not_called()

    def test_unauthorized_or_unexpected_results_are_not_forwarded(self):
        child=Mock()
        child.receive.return_value="VIEW 2"
        child.command.side_effect=["SOME_NAME"]
        with patch.object(web,"Pipe",return_value=child),patch.object(web.BIND,"is_file",return_value=True):
            self.assertEqual(web.probe(),{"state":"UNAVAILABLE"})


class ParentPipe(unittest.TestCase):
    def test_eof_can_precede_child_exit_and_is_idempotent(self):
        fake=Mock(stdin=io.BytesIO(),stdout=io.BytesIO(b"VIEW 1\n"))
        with patch.object(web.subprocess,"Popen",return_value=fake):
            pipe=web.Pipe(web.HOST/"DotVoice.exe","--station")
            pipe.reader.join(.25)
            pipe.end_input()
            self.assertTrue(fake.stdin.closed)
            fake.wait.assert_not_called()
            pipe.end_input()
            pipe.close()
            fake.wait.assert_called_once()
            self.assertTrue(fake.stdout.closed)


if __name__=="__main__":
    unittest.main()
