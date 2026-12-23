"""No subprocess access here. Verify the offline test launcher's bounds."""
from pathlib import Path
import tempfile
import unittest

from OrbitDesk.qa import offline


class OfflineChecks(unittest.TestCase):
    def test_includes_the_desktop_phone_watch_and_voice_without_private_folders(self):
        mods=offline.modules()
        for suffix in ("test_worker","test_live","voice.test_kws","band.test_health",
                       "creator.test_kit","phone.test_android","qa.test_soak","qa.test_offline"):
            self.assertIn("OrbitDesk."+suffix,mods)
        self.assertEqual(len(mods),len(set(mods)))
        self.assertTrue(all(m.startswith("OrbitDesk.") and ".__" not in m for m in mods))
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder)
            for subtree in (".build","other/saved","qa/.private","voice/child"):
                d=base/subtree;d.mkdir(parents=True)
                (d/"test_decoy.py").touch()
            with self.assertRaises(ValueError):offline.modules(base)

    def test_summary_does_not_count_a_skipped_or_incomplete_run(self):
        self.assertEqual(offline.count_python("Ran 125 tests in 0.35s\n\nOK\n"),125)
        clean="# tests 42\n# suites 0\n# pass 42\n# fail 0\n# cancelled 0\n# skipped 0\n# todo 0\n"
        self.assertEqual(offline.count_node(clean),42)
        for text in ("", "Ran 0 tests in 2.3s\n\nOK", "Ran 31 tests in 1s\nOK (skipped=1)",
                     "Ran 1 test in 0.1s\n\nFAILED", "OK"):
            with self.assertRaises(ValueError):offline.count_python(text)
        for text in ("",clean+clean,clean.replace("pass 42","pass 40"),clean.replace("todo 0","todo 1"),
                     clean.replace("skipped 0","skipped 1"),clean.replace("cancelled 0","cancelled 1"),
                     clean.replace("fail 0","fail 1"),clean.replace("# pass 42\n","")):
            with self.assertRaises(ValueError):offline.count_node(text)

    def test_rebuilding_bandlab_never_replaces_a_previous_capture_dependency(self):
        from unittest.mock import patch
        from OrbitDesk.qa import bandlab as b
        from hashlib import sha256
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve()
            out=root/"outputs"
            target=out/"OrbitDesk-BandLab-1.4.zip"
            with patch.object(b,"ROOT",root),patch.object(b,"TARGET",target):
                self.assertEqual(b.publish(b"old"),target)
                self.assertEqual(b.publish(b"old"),target)
                hashed=target.with_name(target.stem+"-"+sha256(b"new").hexdigest()[:12]+".zip")
                self.assertEqual(b.publish(b"new"),hashed)
                self.assertEqual(b.publish(b"new"),hashed)
                self.assertEqual(target.read_bytes(),b"old")
                self.assertEqual(hashed.read_bytes(),b"new")
                hashed.write_bytes(b"other")
                with self.assertRaises(ValueError):b.publish(b"new")
                self.assertEqual(hashed.read_bytes(),b"other")

    def test_native_suites_are_explicit_and_exclude_live_helpers(self):
        self.assertNotIn("test_voice_view",str(offline.NATIVE))
        self.assertIn("test_voice_pulse",str(offline.NATIVE))
        for script in (*offline.NATIVE,*offline.VIEWS):
            self.assertTrue(script[0].startswith("OrbitDesk/"))
            self.assertTrue(Path(script[0]).name.startswith("test_"))
            self.assertTrue((offline.ROOT/script[0]).is_file())
            self.assertFalse(any(x in str(script) for x in ("--login","--standby","--panel","--mcp","--link")))
