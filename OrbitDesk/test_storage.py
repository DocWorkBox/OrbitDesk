"""Private app state must not follow the console or executable directory."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class LocalStorage(unittest.TestCase):
    def test_worker_rejects_invalid_storage_before_loading_settings(self):
        worker=Path(__file__).parent.joinpath("worker.py").resolve()
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for invalid in ("", "OrbitDesk", ".", "..", "Z:relative", str(root / "absent")):
                values=dict(os.environ,LOCALAPPDATA=invalid,APPDATA=folder)
                if not invalid:values.pop("LOCALAPPDATA",None)
                reply=subprocess.run([sys.executable,"-B",str(worker),"--request"],cwd=root,
                    input=b'{"action":"verifyPackage"}\n',capture_output=True,env=values,timeout=15,
                    creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                self.assertEqual(reply.stdout.strip(),b'{"ok":false,"error":"LOCAL_STORAGE"}')
                self.assertEqual(reply.stderr,b'')
                self.assertEqual(list(root.iterdir()),[])

    def test_exact_known_fields_in_render_sandbox(self):
        code=Path(__file__).with_name("Desk.cs").read_text("utf8")
        self.assertIn("OrbitFolders.PrepareRender(",code)
        self.assertNotIn("Path.Combine(Environment.GetFolderPath(",code)
