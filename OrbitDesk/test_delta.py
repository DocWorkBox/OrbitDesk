"""Offline protocol tests. No network, actual installations or account access."""
import hashlib, importlib.util, io, tempfile, unittest, zlib
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from OrbitDesk.repro import write_member

def digest(data):
    return hashlib.sha256(data).hexdigest()

def fixture(files):
    buf = io.BytesIO()
    marker = "OrbitDesk-Windows-x64\n" + "".join(
        f"{digest(data)}  {name}\n" for name, data in files.items())
    with ZipFile(buf, "w", compression=ZIP_DEFLATED) as z:
        for name, data in files.items():
            write_member(z, name, data)
        write_member(z, "OrbitDesk.package", marker.encode())
    return buf.getvalue()

class Packages(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name).resolve()
        self.home = self.base / 'portable'
        self.home.mkdir()
        self.a = {'OrbitDesk.exe': b'MZ' + bytes(range(256))*1000,
                  'engine/OrbitWorker.exe': b'module'*10000, 'ui/index.html': b'v1',
                  'old.txt': b'remove', 'sub/zero': b''}
        self.b = dict(self.a)
        self.b['OrbitDesk.exe'] = self.a['OrbitDesk.exe'][:35000]+b'new'+self.a['OrbitDesk.exe'][35000:]
        self.b['engine/OrbitWorker.exe'] = self.a['engine/OrbitWorker.exe'][:17000]
        del self.b['old.txt']
        self.b['sub/zero'] = b'present'
        self.b['新版/说明.md'] = '你好'.encode()
        self.b['empty'] = b''
        self.old, self.new = fixture(self.a), fixture(self.b)
        with ZipFile(io.BytesIO(self.old)) as z:
            z.extractall(self.home)
            self.origin = digest(z.read("OrbitDesk.package"))
        with ZipFile(io.BytesIO(self.new)) as z:
            self.target = digest(z.read("OrbitDesk.package"))

    def need(self, name):
        import importlib
        module = "OrbitDesk." + name
        self.assertIsNotNone(importlib.util.find_spec(module), "Missing "+name)
        return importlib.import_module(module)

class DeltaTests(Packages):
    def test_deterministic_delta_handles_additions_removals_growth_truncation_and_utf8(self):
        d = self.need("delta")
        patch = d.make(self.old, self.new)
        self.assertEqual(patch, d.make(self.old, self.new))
        self.assertEqual(d.rebuild(self.home, patch, self.origin, self.target), self.new)
        out = self.base/'stage'
        d.extract(self.new,out,self.target)
        self.assertFalse((out/'old.txt').exists())
        for n,b in self.b.items():
            self.assertEqual((out/n).read_bytes(),b)
        for n,b in self.a.items():
            self.assertEqual((self.home/n).read_bytes(),b)

    def test_wrong_base_truncated_or_tampered_patch_never_writes_source(self):
        d = self.need("delta")
        blob = d.make(self.old,self.new)
        for bad in (b'',blob[:-1],blob+b'bad',bytes([blob[0]^1])+blob[1:]):
            with self.assertRaises(d.Invalid): d.rebuild(self.home,bad,self.origin,self.target)
        for a,b in ((self.target,self.target),(self.origin,self.origin)):
            with self.assertRaises(d.Invalid): d.rebuild(self.home,blob,a,b)
        (self.home/'ui/index.html').write_bytes(b'other')
        with self.assertRaises(d.Invalid): d.rebuild(self.home,blob,self.origin,self.target)
        self.assertEqual((self.home/'ui/index.html').read_bytes(),b'other')

    def test_refuse_path_escape_duplicates_bad_hash_and_reserved_filenames(self):
        d = self.need("delta")
        for name in ('../other','/evil','UI/INDEX.HTML','d/../a','C:/a','x:y','a\\b','NUL.dat',
                     'bar.','x/COM1','x/../OrbitDesk.exe','foo//bar','x\nz','LPT3','x/'):
            with self.subTest(name=name),self.assertRaises(d.Invalid): d.path(name,{"ui/index.html"})
        for z, pin in ((self.new,self.origin),(self.new[6:],self.target),
                       (self.new[:-15],self.target),(b'bad',self.target)):
            with self.assertRaises(d.Invalid): d.extract(z,self.base/'staged',pin)
            self.assertFalse((self.base/'staged').exists())
        outside=self.base/'other'
        outside.write_bytes(b'mine')
        out=self.base/'full'
        out.mkdir()
        with self.assertRaises(d.Invalid): d.extract(self.new,out,self.target)
        self.assertEqual(outside.read_bytes(),b'mine')
        self.assertTrue(out.is_dir())

    def test_shifted_packed_assets_are_reused_when_executable_headers_grow(self):
        import random, struct
        d=self.need("delta")
        # Similar to embedded fonts/models in a Windows image. Insertions at
        # different locations are deliberately larger than a deflate window.
        rand=random.Random(92603)
        resources=rand.randbytes(3*1024*1024)
        for gap,cut in ((30932,0),(48090,88002),(110001,37000)):
            old=resources[:99991]+rand.randbytes(cut)+resources[99991:]
            new=rand.randbytes(gap)+resources[:99991]+resources[99991:]
            diff=d.difference(old,new)
            self.assertLess(len(diff),gap+4*d.BLOCK)
            self.assertEqual(d.apply_blocks(old,io.BytesIO(diff),len(new)),new)
        for bad in (struct.pack(">IIHI",48,0,0,len(old)-47),
                    struct.pack(">IIHI",48,0,0,0xffffffff),
                    struct.pack(">IIH",48,0,0)):
            with self.assertRaises(d.Invalid):
                d.apply_blocks(old,io.BytesIO(bad),48)

    def test_strict_bounds_and_deflate_trailing_input(self):
        d=self.need("delta")
        for raw in (zlib.compress(b'x'*2000),zlib.compress(b'OK')+b'\0',
                    zlib.compress(b'OK')[:-1],b''):
            with self.assertRaises(d.Invalid): d.inflate(raw,100)
        self.assertEqual(d.inflate(zlib.compress(b'x'*100),100),b'x'*100)

if __name__ == '__main__':
    unittest.main()
