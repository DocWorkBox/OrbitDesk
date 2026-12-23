"""Local release integrity. No operations on installed applications."""
from pathlib import Path
import tempfile
import hashlib
import unittest
from unittest.mock import patch
from OrbitDesk import worker as w

class Release(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)
        self.rows=["OrbitDesk-Windows-x64"]
        for file in ("OrbitDesk.exe","engine/OrbitWorker.exe","ui/index.html"):
            destination=self.path/file
            destination.parent.mkdir(exist_ok=True)
            data=file.encode("utf8")
            destination.write_bytes(data)
            self.rows.append(hashlib.sha256(data).hexdigest()+"  "+file)
        self.marker=self.path/"OrbitDesk.package"
        self.write(self.rows)

    def write(self,rows):
        self.marker.write_text("\n".join(rows)+"\n",encoding="utf8")

    def check(self,**args):
        with patch.object(w,"APP_DIR",self.path,create=True):
            return w.handle({"action":"verifyDesktop","args":args})

    def test_verifies_exact_set_without_allowing_external_paths(self):
        result=self.check()
        self.assertTrue(result["ok"])
        self.assertEqual(result["files"],3)
        self.assertFalse(self.check(path="elsewhere")["ok"])
        for line in ("..\\secret","/other","D:\\test","file:stream","ui/../OrbitDesk.exe","\\\\remote\\share"):
            self.write(self.rows[:-1]+["0"*64+"  "+line])
            self.assertEqual(self.check()["error"],"DESKTOP_INTEGRITY")

    def test_detect_untracked_corrupt_or_unrelated_installation(self):
        self.assertTrue(self.check()["ok"])
        for broken in [self.rows+self.rows[1:],self.rows[1:],self.rows[:1]]:
            self.write(broken)
            self.assertFalse(self.check()["ok"])
        self.write(self.rows)
        extra=self.path/"other.dll";extra.touch()
        self.assertFalse(self.check()["ok"]);extra.unlink()
        (self.path/"OrbitDesk.exe").write_bytes(b"changed")
        self.assertEqual(self.check()["error"],"DESKTOP_INTEGRITY")

    def test_update_requires_known_installation_and_rollback_path(self):
        script=(Path(__file__).parent/"Setup.cs").read_text("utf8")
        self.assertTrue("--update-current-user" in script and "--verify-update" in script)
        self.assertTrue("CheckDeployment" in script)

if __name__=="__main__":unittest.main()
