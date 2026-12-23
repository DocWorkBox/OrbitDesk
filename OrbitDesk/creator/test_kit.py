"""Synthetic design only. No installed library, firmware or hardware is touched."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile
from PIL import Image, ImageStat
from OrbitDesk.faces import facepacks as fp
from OrbitDesk.band import theme
from OrbitDesk.creator import sprout, kit


class Starter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pack=sprout.pack()

    def test_all_frames_are_unique_normalized_rgb_and_valid_for_band(self):
        pack=self.pack
        frames=theme.inspect(pack)
        self.assertEqual(len(frames),48)
        self.assertEqual(len(set(frames)),48)
        self.assertTrue(pack.describe()["watch_ready"])
        self.assertLessEqual(max(map(len,frames)),fp.WATCH_FRAME)
        self.assertLessEqual(sum(map(len,frames)),fp.WATCH_TOTAL)
        for name in fp.FILES:
            with Image.open(BytesIO(pack.images[name])) as img:
                self.assertEqual((img.mode,img.size),("RGB",(192,490)))
                self.assertEqual(img.getpixel((0,0)),(0,0,0))
                screen=img.transpose(Image.Transpose.ROTATE_90)
                x,y,r,b=screen.getbbox()
                self.assertGreaterEqual(x,48)
                self.assertGreaterEqual(y,6)
                self.assertLessEqual(r,442);self.assertLessEqual(b,186)
                self.assertLess(max(ImageStat.Stat(img).mean),50)
        self.assertEqual(fp.Pack.parse(fp.encode(pack.meta,pack.images)).describe(),pack.describe())

    def test_designer_orientation_and_state_variants(self):
        seen=set()
        for state in fp.STATES:
            first=sprout.draw(state,0)
            from_zip=Image.open(BytesIO(self.pack.images["frames/"+state+"-0.png"]))
            self.assertEqual(first.tobytes(),from_zip.transpose(Image.Transpose.ROTATE_90).tobytes())
            seen.add(sha256(first.crop((145,62,345,148)).tobytes()).digest())
        self.assertEqual(len(seen),6)
        with self.assertRaises(ValueError):sprout.draw("not-an-expression",0)
        with self.assertRaises(ValueError):sprout.draw("idle",8)

    def test_new_directory_only_deterministic_and_import_round_trip(self):
        with tempfile.TemporaryDirectory() as raw:
            root=Path(raw)
            out=root/"starter"
            kit.create(out,self.pack)
            with self.assertRaises(FileExistsError):kit.create(out,self.pack)
            pack_file=out/"peach-pulse.orbitface"
            decoded=fp.bundle(out/"sample")
            self.assertEqual(decoded.describe(),self.pack.describe())
            self.assertEqual(fp.encode(decoded.meta,decoded.images),pack_file.read_bytes())
            lib=fp.Library(root/"demo")
            self.assertEqual(lib.install(pack_file)["id"],"peach-pulse")
            self.assertEqual(lib.get("peach-pulse").images,self.pack.images)
            self.assertFalse(lib.choose("peach-pulse")["applied_to_device"])
            with self.assertRaises(fp.Invalid):lib.install(pack_file)
            self.assertEqual(lib.get("peach-pulse").images,self.pack.images)
            for f in ("PROMPT.md","facepacks.py","preview.html","sprout.py","example.cjs","eye-motion.cjs","README.md","preview-peach.html"):
                self.assertTrue((out/f).is_file())
            expected=kit.archive(out)
            self.assertEqual(kit.archive(out),expected)
            with ZipFile(BytesIO(expected)) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(z.read("peach-pulse.orbitface"),pack_file.read_bytes())
                self.assertFalse(any(".." in n or ":" in n for n in z.namelist()))
            (out/"private.txt").write_text("not for export")
            with self.assertRaises(ValueError):kit.archive(out)


if __name__=="__main__":unittest.main()
