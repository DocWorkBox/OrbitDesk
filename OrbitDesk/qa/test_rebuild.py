"""A build must start without cached binaries or untrusted downloads."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from OrbitDesk import rebuild as b


class RebuildTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def test_locked_deps_declared(self):
        locks = b.pins(b.LOCKS)
        self.assertEqual(len(locks), 18)
        self.assertIn("requests", locks)
        self.assertEqual(set(b.pins([b.PROVIDER])), {"mifit"})
        self.assertIn("sherpa-onnx-core", locks)
        self.assertIn("cryptography", locks)

    def test_creator_tests_pin_their_extra_wheel_outside_the_desktop_runtime(self):
        runtime = b.pins(b.LOCKS)
        self.assertNotIn("pillow", runtime)
        extras = b.pins([b.HERE / "windows-tests.lock"])
        self.assertEqual(set(extras), {"pillow"})
        self.assertEqual(len(b.pins([*b.LOCKS, b.HERE / "windows-tests.lock"])), len(runtime) + 1)

    def test_no_direct_urls_arguments_or_repeat_in_lock(self):
        path = self.root / "requirements.lock"
        ok = "abc==1 --hash=sha256:" + "0" * 64 + "\n"
        for bad in ("--find-links http://localhost", "abc @ file:///f", "abc==2",
                    ok, "abc==1 --hash=sha256:"+"f"*64, "x==2 --hash=sha256:1234"):
            with self.subTest(bad=bad):
                path.write_text(ok+bad, "utf8")
                with self.assertRaises(ValueError):b.pins([path])

    def test_all_and_only_verified_wheels_go_to_stage(self):
        cache = self.root / "wheelhouse"
        cache.mkdir()
        good = cache / "test_pkg-1-py3-none-any.whl"
        good.write_bytes(b"abc")
        (cache / "test_pkg-2-py3-none-any.whl").write_bytes(b"xyz")
        required = {"test-pkg": ("1", sha256(b"abc").hexdigest())}
        stage = self.root / "stage"
        b.stage_wheels(cache, stage, required)
        self.assertEqual([p.name for p in stage.iterdir()], [good.name])
        good.write_bytes(b"stale")
        with self.assertRaises(ValueError):
            b.stage_wheels(cache, self.root / "other", required)
        self.assertFalse((self.root / "other" / good.name).exists())

    def test_missing_or_renamed_dependency(self):
        cache = self.root / "cache"
        cache.mkdir()
        required = {"test": ("1", sha256(b"x").hexdigest())}
        for name in ("bogus-1-py3-none-any.whl", "test-2-py3-none-any.whl"):
            (cache / name).write_bytes(b"x")
            with self.assertRaises(ValueError):
                b.stage_wheels(cache, self.root / name, required)

    def test_webview_unpacks_exactly_the_allowlist(self):
        data = BytesIO()
        with ZipFile(data, "w") as z:
            for rel in b.NUGET_CONTENTS:z.writestr(rel, rel)
            z.writestr("../bad", b"x")
            z.writestr("discard.txt", b"x")
        dst = self.root / "u"
        blob = data.getvalue()
        with self.assertRaises(ValueError):
            b.stage_sdk(blob + b"x", dst, sha256(blob).hexdigest())
        self.assertFalse(dst.exists())
        b.stage_sdk(blob, dst, sha256(blob).hexdigest())
        names = {f.relative_to(dst).as_posix() for f in dst.rglob("*") if f.is_file()}
        self.assertEqual(names, set(b.NUGET_CONTENTS))
        self.assertFalse((self.root / "bad").exists())

    def test_sources_reject_unlisted_or_unsafe_paths(self):
        source = self.root / "repo"
        source.mkdir()
        page = source / "notice.md"
        page.write_text("ok", "utf8")
        self.assertEqual(b.relative_file(source, page), "notice.md")
        for path in (source / ".." / "far", source / "missing", self.root / "far", source):
            with self.assertRaises(ValueError):b.relative_file(source,path)

    def test_child_env_is_narrow_and_has_no_parent_profile(self):
        sample = dict(WINDIR=r"C:\Windows",SystemRoot=r"C:\Windows",
                      USERPROFILE=r"C:\Outside", PYTHONPATH="malicious", API_KEY="private",
                      PATH="malicious", PSModulePath="malicious", PIP_INDEX_URL="external",
                      PIP_CONFIG_FILE="external")
        env = b.make_env(self.root, sample)
        flat = repr(env)
        for token in ("malicious", "Outside", "external", "private"):
            self.assertNotIn(token,flat)
        self.assertEqual(env["PIP_CONFIG_FILE"],"nul")
        for key in ("USERPROFILE","LOCALAPPDATA","TEMP","APPDATA"):
            self.assertTrue(Path(env[key]).is_relative_to(self.root))
        self.assertIn("WindowsPowerShell",env["PSModulePath"])

    def test_deep_build_uses_shorter_temp_path_inside_this_checkout(self):
        short=Path("project")
        long=Path("x"*80)
        self.assertEqual(b.stage_parent(short),short/"OrbitDesk"/".build")
        self.assertEqual(b.stage_parent(long),long)
        self.assertEqual(b.stage_parent(Path("星"*80)),Path("星"*80))

    def test_manifest_detects_drift(self):
        name = "OrbitDesk/readme.md"
        checks = {name:sha256(b"ok").hexdigest()}
        manifest = self.root / "SHA256SUMS.txt"
        b.check_manifest(manifest,checks)  # live checkout
        manifest.write_text("0"*64+"  "+name+"\n","utf8")
        with self.assertRaises(ValueError):b.check_manifest(manifest,checks)
        manifest.write_text(checks[name]+"  "+name+"\n","utf8")
        b.check_manifest(manifest,checks)
        with self.assertRaises(ValueError):b.check_manifest(manifest,{})
        manifest.write_text(manifest.read_text("utf8")*2,"utf8")
        with self.assertRaises(ValueError):b.check_manifest(manifest,checks)


if __name__ == "__main__":unittest.main()
