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
    def test_default_and_competing_sessions_block_before_grant(self):
        for change in [dict(dock_roles=1),dict(another=True,dock_audible=True),dict(unlocked=False),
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
