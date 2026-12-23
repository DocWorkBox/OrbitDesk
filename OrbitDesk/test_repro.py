"""Regression checks for reproducible, user-independent release packaging."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from OrbitDesk.repro import write_member, prepare_payload


class PortablePackages(unittest.TestCase):
    def test_same_data_no_clock_or_source_paths(self):
        one, two = BytesIO(), BytesIO()
        for target in (one, two):
            with ZipFile(target, "w") as z:
                write_member(z, "目录/a.txt", b"hello")
        self.assertEqual(one.getvalue(), two.getvalue())
        with ZipFile(one) as z:
            self.assertEqual(z.getinfo("目录/a.txt").date_time, (1980, 1, 1, 0, 0, 0))
            self.assertEqual(z.read("目录/a.txt"), b"hello")

    def test_only_excluded_external_launchers_removed(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / "engine/_internal/numpy-2.4.2.dist-info"
            folder.mkdir(parents=True)
            f = folder / "RECORD"
            f.write_bytes(b"../../Scripts/f2py.exe,sha256=aaa,100\r\n"
                          b"../../Scripts/numpy-config.exe,sha256=bbb,101\r\n"
                          b"numpy/core.py,sha256=ccc,102\r\n")
            archive = folder.parent / "base_library.zip"
            with ZipFile(archive, "w") as z:
                z.writestr("z.pyc", b"z")
                z.writestr("a.pyc", b"a")
            prepare_payload(root)
            self.assertEqual(f.read_bytes(), b"numpy/core.py,sha256=ccc,102\r\n")
            with ZipFile(archive) as z:
                self.assertEqual(z.namelist(), ["a.pyc", "z.pyc"])
                self.assertEqual(z.read("z.pyc"), b"z")
            before = archive.read_bytes(), f.read_bytes()
            prepare_payload(root)
            self.assertEqual(before, (archive.read_bytes(), f.read_bytes()))

    def test_cannot_write_absolute_or_indirect_names(self):
        with ZipFile(BytesIO(), "w") as z:
            for item in ("../a", "b/C:/d", "/windows", "a\\b", "a/./b", "a//b"):
                with self.assertRaises(ValueError):
                    write_member(z, item, b"")


if __name__ == "__main__":
    unittest.main()
