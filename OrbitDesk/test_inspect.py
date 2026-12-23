"""The login preflight cannot initiate a call, open a mic, or return page content."""
from pathlib import Path
import subprocess
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from OrbitDesk import worker as w


class CheckBinding(TestCase):
    def setUp(self):
        self.launch=patch.object(w.subprocess,"run")
        self.proc=self.launch.start()
        self.addCleanup(self.launch.stop)
        self.fake={"running":True,"state":"DOCK_OFFLINE"}
        for m in (patch.object(w.docks,"chosen",return_value="01AF"),
                  patch.object(w.docks,"configure",return_value="01AF"),
                  patch.object(w.web,"BIND",SimpleNamespace(is_file=lambda: True)),
                  patch.object(w,"HANDSET",Path(__file__).resolve()),
                  patch.object(w.station,"status",return_value=self.fake)):
            m.start();self.addCleanup(m.stop)

    def test_only_native_probe_and_finite_aggregate_outcomes(self):
        for rc,label in [(0,"verified"),(4,"busy"),(5,"invalid"),(6,"unavailable"),
                         (7,"login"),(8,"mismatch"),(9,"missing"),(10,"uncertain"),(11,"permission"),(-2,"unavailable")]:
            self.proc.return_value=SimpleNamespace(returncode=rc,stdout=b"NEVER",stderr=b"NEVER")
            self.assertEqual(w.dispatch("inspectDot",{}),dict(check=label))
            (argv,),kw=self.proc.call_args
            self.assertEqual(argv,[str(w.HANDSET),"--check-binding"])
            self.assertTrue(all(kw.get(h)==subprocess.DEVNULL for h in ["stdin","stdout","stderr"]))
            self.assertLessEqual(kw["timeout"],35)
        self.proc.side_effect=subprocess.TimeoutExpired("private",31)
        self.assertEqual(w.dispatch("inspectDot",{}),dict(check="unavailable"))

    def test_argument_injection_and_active_session_refused(self):
        for wrong in ({"url":"test"},{"command":"DIAL"},{"name":"fake"},{"launch":True}):
            with self.assertRaisesRegex(w.Refused,"INVALID_ARGUMENTS"):w.dispatch("inspectDot",wrong)
        for state in ("LOCAL_KEYWORD","MIC_ONLY","SPEAKING","BUTTON_READY","PANEL_READY","CONNECTING_DOT","DIALING"):
            self.fake["state"]=state
            with self.assertRaisesRegex(w.Refused,"STOP_FIRST"):w.dispatch("inspectDot",{})
        self.fake.update(running=False)
        with patch.object(w.web,"BIND",SimpleNamespace(is_file=lambda:False)):
            with self.assertRaisesRegex(w.Refused,"NOT_BOUND"):w.dispatch("inspectDot",{})
        self.proc.assert_not_called()

    def test_native_probe_has_no_audio_grant_route_input_automation_or_binding_write(self):
        root=Path(w.__file__).resolve().parents[1]/"work"/"ptt"/"webdot"
        text=(root/"BindingCheck.cs").read_text(encoding="utf-8")
        for forbidden in ("DIAL","getUserMedia","DotProfile.Save(",".click(","dock.js","dot-session.js",
                          "SetPermissionStateAsync","IsMuted=false","WriteAll","Console.","SendKeys","Process.Start(","BringToFront"):
            self.assertNotIn(forbidden,text)
        for expected in ('GetNonDefaultPermissionSettingsAsync','CoreWebView2PermissionState.Deny','ShowWithoutActivation',
                         'IsMuted=true','identity.js','DotProfile.Load','NavigationStarting','DotProfile.SignIn'):
            self.assertIn(expected,text)
