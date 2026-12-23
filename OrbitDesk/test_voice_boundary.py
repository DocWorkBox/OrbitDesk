"""The independent build runs without importing the original PTT/desktop prototype."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import os
import subprocess
import sys
from unittest.mock import patch

from OrbitDesk import worker as w


class Independent(TestCase):
    def test_native_helpers_share_selector_and_do_not_probe_other_players(self):
        host=Path(w.__file__).resolve().parent.parent/"work"/"ptt"
        for name in ("DockInput.cs","DotCallMeter.cs","DockKeys.cs","webdot/WebMeter.cs","DockReconnect.cs"):
            source=(host/name).read_text("utf-8-sig")
            self.assertIn("DockTarget.Matches(",source,name)
            self.assertIn("DockTarget.Valid",source,name)
        keys=(host/"DockKeys.cs").read_text("utf-8-sig")
        for gone in ("TryPlayAsync","TryPauseAsync","--status","--arm","--check-toggle",
                     "--check-pair","--toggle","--standby","8352","临时对讲"):
            self.assertNotIn(gone,keys)
        self.assertIn("--desk-key",keys)
        self.assertIn("--desk-return",keys)
        self.assertIn("DockTarget.Same(id)",keys)

    def test_wake_worker_only_compiles_selected_input(self):
        host=Path(w.__file__).resolve().parent.parent/"work"/"ptt"
        build=(host/"build_wake.ps1").read_text("utf-8-sig")
        for gone in ("System.Speech","DockCapture.cs","DotVoice.cs","dotvoice"):
            self.assertNotIn(gone,build)
        for name in ("DockTarget.cs","DockInput.cs","DockWakeInput.cs"):
            self.assertIn(name,build)
            source=(host/name).read_text("utf-8-sig")
            for old in ("IAudioRenderClient","System.Speech","HttpClient","WebClient",
                        "CaptureRequest","RecordBound","GetDefaultAudioEndpoint"):
                self.assertNotIn(old,source)
        source=(host/"DockInput.cs").read_text("utf-8-sig")
        self.assertIn("DockTarget.Check(",source)
        self.assertIn("EnumAudioEndpoints(1,1u,",source)
        self.assertNotIn("Console.",source)
        self.assertNotIn("inventory",source)
        self.assertIn("if(!DockTarget.Valid)",source)

    def test_new_engine_never_imports_prototype_helpers(self):
        base=Path(w.__file__).resolve().parent.parent
        program="""import sys
class Deny:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0]=='ptt' or fullname.startswith('mimi_'):
            raise AssertionError('old bridge required')
sys.meta_path.insert(0,Deny())
from OrbitDesk import worker as w
assert all(x.__name__.startswith('OrbitDesk.voice.') for x in (w.station,w.audio,w.web,w.station.local))
assert not hasattr(w.audio,'route')
assert not hasattr(w.audio,'CallFaces')
assert not hasattr(w.station,'prepare')
assert not hasattr(w.station.local,'voice_intent')
assert w.web.settings()['keyword']=='你好星眸'
assert not w.web.BIND.is_file()
assert not any(p.endswith(('work/ptt','work'+chr(92)+'ptt')) for p in sys.path)
"""
        with TemporaryDirectory() as folder:
            env=dict(os.environ,LOCALAPPDATA=folder,PYTHONDONTWRITEBYTECODE="1")
            proc=subprocess.run([sys.executable,"-B","-c",program],cwd=base,env=env,stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,timeout=20)
            self.assertEqual(proc.returncode,0,proc.stderr.decode(errors="replace")[-310:])

    def test_missing_dot_binding_stops_source_and_frozen_modes_before_device_access(self):
        s=w.station
        for frozen in (False,True):
            with patch.object(w.web.BIND,"is_file",return_value=False),patch.object(sys,"frozen",frozen,create=True),\
                    patch.object(s,"OFF") as off,patch.object(s.call,"snapshot") as audio,\
                    patch.object(w.docks,"configure") as configure,patch.object(s,"listen") as listen,\
                    patch.object(s.Report,"mark",autospec=True) as mark,patch.object(s,"delay"):
                off.exists.side_effect=[False,True]
                audio.return_value={}
                s.standby(s.Report())
                self.assertIn("NOT_BOUND",[c.args[1] for c in mark.call_args_list])
                audio.assert_not_called()
                configure.assert_not_called()
                listen.assert_not_called()

    def test_only_selected_hardware_can_start_source_voice_helpers(self):
        for action in ("reconnect","start","setupDot","inspectDot"):
            with patch.object(w,"FROZEN",False),patch.object(w.docks,"chosen",return_value=None),\
                    patch.object(w.subprocess,"run",side_effect=AssertionError("no renderer")),\
                    patch.object(w.subprocess,"Popen",side_effect=AssertionError("no child")):
                self.assertEqual(w.handle({"action":action})["error"],"CHOOSE_DOCK")

    def test_only_direct_or_phone_link_receives_key_preview(self):
        s=w.station
        source=Path(s.__file__).read_text("utf8")
        self.assertNotIn("call.ptt",source)
        self.assertNotIn("call.route()",source)
        self.assertIn('live.preview("done")',source)
        self.assertNotIn("call.CallFaces",Path(w.web.__file__).read_text("utf8"))
        self.assertNotIn("gettempdir",Path(s.local.__file__).read_text("utf8"))
        self.assertTrue(w.audio.LOCK.is_relative_to(w.web.HOME))
        self.assertTrue(s.ROOT.is_relative_to(w.web.HOME))
