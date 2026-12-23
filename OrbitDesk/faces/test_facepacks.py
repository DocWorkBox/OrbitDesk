"""Pure offline tests. Do not write in the current user's live face library."""
import ast
from io import BytesIO
import json
from pathlib import Path
import re
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
import warnings
import zipfile
import zlib

if __package__:
    from . import facepacks as f
else:
    import facepacks as f


def chunk(name, data):
    return struct.pack(">I",len(data)) + name + data + struct.pack(">I",zlib.crc32(name+data))


def png(header=f.HEADER, raw=b'\x00'*f.RAW_SIZE, other=b'', tail=b''):
    return (f.PNG + chunk(b'IHDR',header) + other + chunk(b'IDAT',zlib.compress(raw)+tail)
            + chunk(b'IEND',b''))


def archive(meta=None, name=None, mode=0, flags=0, extras=b'', image=None,
            skip=False, comment=b"", compression=zipfile.ZIP_STORED):
    data=BytesIO()
    default = {"id":"test-pack","schema":f.SCHEMA,"name":"海星","author":"测试作者"}
    with zipfile.ZipFile(data, "w") as z:
        z.comment=comment
        z.writestr('pack.json',meta if type(meta) is bytes else json.dumps({**default,**(meta or {})}))
        original=png()
        for i,key in enumerate(f.FILES):
            if i==0 and skip:
                continue
            file=zipfile.ZipInfo((name or key) if i==0 else key)
            file.compress_type=compression
            if i==0:
                file.external_attr=(mode<<16) | flags
                file.extra=extras
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore",category=UserWarning)
                z.writestr(file,image if i==0 and image is not None else original)
    return data.getvalue()


class FacePackTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.lib=f.Library(self.root/"lib")

    def test_default_gallery_shows_all_eight_builtin_packs(self):
        out=self.root/"gallery.html"
        options=["--library",str(self.lib.root),"gallery",str(out)]
        answer=f.run(options)
        self.assertEqual([p["id"] for p in answer["packs"]],list(f.STOCK_SLOTS))
        self.assertEqual(len(answer["packs"]),8)
        self.assertEqual(out.read_bytes().count(b"data:image/png;base64,"),384)
        with self.assertRaises(f.Invalid):f.run(options+["amber-cat","amber-cat"])

    def test_show_eligibility_before_requesting_a_send(self):
        art=self.lib.get("tidal-byte")
        stats=art.describe()
        self.assertTrue(stats["watch_ready"])
        self.assertEqual(stats["image_bytes"],sum(len(x) for x in art.images.values()))
        self.assertEqual(stats["largest"],max(map(len,art.images.values())))
        art.images[f.FILES[2]]=bytes(28673)
        self.assertFalse(art.describe()["watch_ready"])
        prompt=(f.HERE/"PROMPT.md").read_text("utf8")
        self.assertIn("28 KiB",prompt)
        self.assertIn("1 MiB",prompt)
        self.assertIn("只画眼睛和嘴",prompt)
        self.assertIn("外框",prompt)

    def test_all_builtin_cycles(self):
        catalog=self.lib.catalog()
        self.assertEqual("orbit-v8",catalog["selected"])
        self.assertEqual({"orbit-v8","amber-cat","tidal-byte","sprout-glow","neon-fault","code-rain","luma-pupil","prompt-cursor"}, {p["id"] for p in catalog["packs"]})
        for row in catalog["packs"]:
            loaded=self.lib.get(row["id"])
            self.assertTrue(row["builtin"])
            self.assertEqual(row,loaded.describe())
            self.assertEqual(len(loaded.images),48)
            for s in f.STATES:
                self.assertGreater(len({loaded.images[f"frames/{s}-{i}.png"] for i in range(8)}),1)

    def test_compatibility_with_v8(self):
        source=f.HERE.parents[1]/"work"/"vela-diag"/"src"/"common"
        if not source.exists():
            self.skipTest("需要源码树中的 v8 参考素材")
        text=(source/"sequence.js").read_text("utf8")
        states=ast.literal_eval(re.search(r"const states = (\[.*?\])",text).group(1))
        delays=ast.literal_eval(re.search(r"const delays = (\[.*?\n\])",text,re.S).group(1))
        self.assertEqual(tuple(states),f.STATES)
        self.assertEqual(tuple(map(tuple,delays)),f.DELAYS)
        original=self.lib.get("orbit-v8")
        for name in f.FILES:
            self.assertEqual((source/name).read_bytes(),original.images[name])

    def test_verify_and_import_isolation(self):
        src=self.root/'pack.orbitface'; src.write_bytes(archive(compression=zipfile.ZIP_DEFLATED))
        row=self.lib.install(src)
        self.assertEqual(row,self.lib.get("test-pack").describe())
        self.assertEqual("orbit-v8",self.lib.catalog()["selected"])
        self.assertFalse(self.lib.choose("test-pack")["applied_to_device"])
        self.assertEqual("test-pack",self.lib.catalog()["selected"])
        with self.assertRaises(f.Invalid):
            self.lib.install(src)
        src.write_bytes(archive(meta={"id":"orbit-v8"}))
        with self.assertRaises(f.Invalid):
            self.lib.install(src)

    def test_export_rebundle_round_trip(self):
        stage=self.root/"stage"; stage.mkdir()
        self.assertFalse(self.lib.export("amber-cat",stage/"frames")["signed"])
        self.assertEqual(48,len(list((stage/"frames").iterdir())))
        p=self.lib.get("amber-cat")
        (stage/"pack.json").write_text(json.dumps(p.meta))
        self.assertEqual(f.bundle(stage).images,p.images)
        with self.assertRaises(FileExistsError):
            self.lib.export("tidal-byte",stage/"frames")
        (stage/"run.js").write_text("BAD")
        with self.assertRaises(f.Invalid):
            f.bundle(stage)

    def test_corrupt_library_falls_back(self):
        self.lib.custom.mkdir(parents=True)
        self.lib.selected.write_text("../../bad")
        (self.lib.custom/"fake.orbitface").write_bytes(archive())
        (self.lib.custom/"more.orbitface").write_bytes(b"broken")
        catalog=self.lib.catalog()
        self.assertEqual(catalog["selected"],"orbit-v8")
        self.assertEqual(catalog["skipped"],2)

    def test_invalid_inputs_cannot_write(self):
        src=self.root/"bad.orbitface"
        for name in ("../x.png","frames/../z.png","C:\\test","/evil","pack.json",
                     "frames\\idle-0.png","frames/idle-0.png:payload","frames/Idle-0.png"):
            with self.subTest(name=name):
                # ZipInfo writes slash separators on Windows, so craft that case at byte level.
                blob = (archive().replace(b"frames/idle-0.png", name.encode("ascii"))
                        if name == "frames\\idle-0.png" else archive(name=name))
                src.write_bytes(blob)
                with self.assertRaises(f.Invalid):
                    self.lib.install(src)
                self.assertFalse(self.lib.root.exists())

    def test_file_type_restrictions(self):
        for opts in (dict(mode=stat.S_IFLNK),dict(mode=stat.S_IFDIR),dict(flags=0x400),
                     dict(mode=stat.S_IFIFO),dict(extras=b"\xaa\xaa\x00\x00"),
                     dict(skip=True),dict(comment=b"signature"),dict(image=b""),
                     dict(compression=zipfile.ZIP_BZIP2)):
            with self.subTest(opts=opts), self.assertRaises(f.Invalid):
                f.Pack.parse(archive(**opts))

    def test_archive_bounds_and_local_headers(self):
        src=archive()
        for corrupt in (b"xx"+src,src+b"x",src[:-10],src.replace(b"pack.json",b"fake.json",1),
                        src.replace(b"frames/idle-0.png",b"frames/idle-0.p\0g"),
                        src[:6]+b"\x01\x00"+src[8:],src[:30]+b'X'+src[31:],
                        src[:-10]+b"\xff"*4+src[-6:],b"0"*(f.MAX_PACK+1)):
            with self.assertRaises(f.Invalid):
                f.Pack.parse(corrupt)

    def test_crc_limits_and_compression_bombs(self):
        src=archive()
        idx=src.find(f.PNG)+1
        for corrupt in (src[:idx]+b'X'+src[idx+1:],archive(image=b"0"*(f.MAX_PNG+1)),
                        archive(image=png(raw=b'\x00'*(f.RAW_SIZE*5))),
                        archive(image=png(raw=b'\x00'*(f.RAW_SIZE-1))),
                        archive(image=png(tail=zlib.compress(b"hidden")))):
            with self.assertRaises(f.Invalid):
                f.Pack.parse(corrupt)

    def test_png_types_and_private_chunks(self):
        valid=png(); f.check_png(valid)
        for p in (valid+b"bad",valid[:-1],valid[:-8]+b"defect!!",
                  png(header=struct.pack(">IIBBBBB",490,192,8,2,0,0,0)),
                  png(header=struct.pack(">IIBBBBB",192,490,8,6,0,0,0)),
                  png(other=chunk(b"tEXt",b"hidden")),png(other=chunk(b"acTL",b"bad")),
                  png(raw=b"\x05"+b"\x00"*(f.RAW_SIZE-1))):
            with self.assertRaises(f.Invalid):
                f.check_png(p)

    def test_hostile_manifest(self):
        for meta in ({"id":"../foo"},{"id":"con"},{"id":"aAA"},{"name":"\u202eevil"},
                     {"name":"</script>"},{"author":"a\nb"},{"code":"script"},{"id":3},
                     {"name":" "},{"author":"t"*33},{"schema":"v0"},b'{ "id":0,"id":1 }',
                     b"{\x80}",b"null"):
            with self.subTest(meta=meta), self.assertRaises(f.Invalid):
                f.Pack.parse(archive(meta=meta))

    def test_path_restrictions(self):
        for path in ("../file","a.txt:bad","x. ","folder/../app","//invalid/printer"):
            with self.assertRaises(f.Invalid):
                f.local(path)
        for key in ("COM1","lpt2","a/..","../../xxx","C:/","a.b","a"*100):
            with self.assertRaises(f.Invalid):
                self.lib.get(key)

    def test_reparse_rejection(self):
        from unittest.mock import patch
        original=Path.lstat
        class FakeLink:
            st_mode=stat.S_IFDIR
            st_file_attributes=0x400
        def altered(p):
            return FakeLink() if p==self.root else original(p)
        with patch.object(Path,"lstat",altered), self.assertRaises(f.Invalid):
            f.local(self.root/"frames"/"file.png")

    def test_animation_preview(self):
        raw=f.preview(self.lib.get("tidal-byte"),self.lib.get("amber-cat")).decode("utf8")
        self.assertNotIn("__FACEPACK__",raw)
        self.assertIn("rotate(-90deg)",raw)
        self.assertIn("default-src 'none'",raw)
        self.assertEqual(96,raw.count("data:image/png;base64,"))
        self.assertEqual(1,raw.count("<script>"))
        self.assertNotIn("https:",raw)
        prompt=f.run(["prompt"])["prompt"]
        for state,delays in zip(f.STATES,f.DELAYS):
            row=next(line for line in prompt.splitlines() if line.startswith("| "+state+" |"))
            self.assertIn(", ".join(map(str,delays)),row)

    def test_cli_json(self):
        cli=[sys.executable,"-I","-B",str(f.HERE/"facepacks.py"),"--library",str(self.lib.root)]
        for args,expected in [(["catalog"],True),(["frames","orbit-v8","--state","idle"],True),
                              (["choose","../bad"],False),(["verify",str(self.root/"none")],False),
                              (["frames","orbit-v8","--state","bogus"],False)]:
            p=subprocess.run(cli+args,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            result=json.loads(p.stdout.decode("utf-8"))
            self.assertEqual(expected,result["ok"])
            self.assertEqual(0 if expected else 1,p.returncode)
            if args[0]=="frames" and expected:
                self.assertEqual({"idle"},set(result["frames"]))
                self.assertEqual(8,len(result["frames"]["idle"]))


if __name__ == "__main__":
    unittest.main()
