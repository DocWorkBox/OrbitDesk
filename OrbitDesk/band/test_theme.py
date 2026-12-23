"""Real desktop sender to real watch receiver logic, simulated wire and cache."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import unittest
import zlib
from OrbitDesk import worker
from OrbitDesk.faces import facepacks as packs
from OrbitDesk.band import BandError,wire,PACKAGE,CERT_ID,theme


@contextmanager
def device():
    source=Path(__file__).resolve().parent.parent/"watch10"/"test-receiver.cjs"
    with subprocess.Popen([shutil.which("node"),str(source),"bridge"],stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as p:
        def talk(data):
            msg=theme.encode(data) if "test" not in data else json.dumps(data).encode("ascii")
            p.stdin.write(msg+b"\n")
            p.stdin.flush()
            line=p.stdout.readline(1025)
            if not line:raise AssertionError("watch receiver stopped")
            return json.loads(line)
        try:yield talk
        finally:
            p.stdin.close()
            p.wait(5)
            if p.returncode!=0:raise AssertionError("watch receiver error")


def run(talk,pack,lose=0,limit=3000):
    u=theme.Upload(pack)
    seen=[]
    now=1.
    while not u.finished and len(seen)<limit:
        pkt=u.next(now)
        if not pkt:
            now+=.05
            if now>2000:raise AssertionError("sender stalled")
            continue
        seen.append(pkt["op"])
        reply=talk(pkt)
        if lose and len(seen)%lose==0:
            now+=theme.WAIT+.01
            repeated=u.next(now)
            if pkt!=repeated:raise AssertionError("unexpected command after loss")
            if talk(repeated)!=reply:raise AssertionError("missing duplicate acknowledgement")
        u.accept(reply)
        now+=.025
    return u,seen


class ThemeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lib=packs.Library()
        cls.a,cls.b,cls.c=(lib.get(x) for x in ("tidal-byte","orbit-v8","amber-cat"))

    def digest(self,pack):
        return hashlib.sha256(b"".join(pack.images[k] for k in packs.FILES)).hexdigest()

    def test_lossless_transfer_cache_reuse_rollback_and_no_filenames(self):
        with device() as talk:
            for pack in (self.a,self.b,self.c):
                status,seen=run(talk,pack,lose=15)
                self.assertEqual(status.result,"committed")
                self.assertEqual(status.n,48)
                self.assertEqual(seen.count("finish"),1)
                self.assertEqual(seen.count("file"),48)
                res=talk({"test":"inspect"})
                self.assertLessEqual(res["keys"],96)
                self.assertEqual(res["current"],status.token)
                self.assertEqual(res["sha256"],self.digest(pack))
            self.assertEqual(res["writes"],144)
            talk({"test":"image-error"})
            res=talk({"test":"inspect"})
            self.assertEqual(res["sha256"],self.digest(self.b))
            talk({"test":"restart"})
            status,seen=run(talk,self.c)
            self.assertEqual((status.result,status.cached,seen.count("chunk")),("committed",48,0))
            self.assertEqual(talk({"test":"inspect"})["writes"],144)
            talk({"test":"damage"})
            status,seen=run(talk,self.c)
            self.assertEqual((status.result,status.cached),("committed",47))
            self.assertEqual(talk({"test":"inspect"})["writes"],145)

    def test_disconnected_or_partial_pack_never_replaces_good_art(self):
        with device() as talk:
            current,_=run(talk,self.a)
            part,_=run(talk,self.c,limit=65)
            self.assertFalse(part.finished)
            self.assertGreater(part.n,0)
            talk(part.abort())
            self.assertEqual(talk({"test":"inspect"})["current"],current.token)
            talk({"test":"refuse"})
            status,_=run(talk,self.b)
            self.assertEqual(status.result,"io")
            self.assertEqual(talk({"test":"inspect"})["sha256"],self.digest(self.a))

    def test_readback_error_prevents_commit(self):
        with device() as talk:
            current,_=run(talk,self.a)
            talk({"test":"corrupt"})
            status,_=run(talk,self.b)
            self.assertEqual(status.result,"verify")
            self.assertEqual(talk({"test":"inspect"})["current"],current.token)

    def test_missing_ack_times_out_no_premature_commit(self):
        up=theme.Upload(self.a)
        msg=up.next(1)
        self.assertIsNone(up.next(1.5))
        ack=dict(orbit="pack_ack",v=10,id=msg["id"],q=msg["q"],result="ready")
        for unknown in (dict(ack,v=9),dict(ack,q=1),dict(ack,q=False),dict(ack,id="000000000"),
                dict(ack,result="other"),dict(ack,extra="untrusted"),{},None,[]):
            self.assertFalse(up.accept(unknown))
        self.assertEqual(up.n,0)
        for i in (1,2):
            self.assertEqual(up.next(1+theme.WAIT*i),msg)
        self.assertIsNone(up.next(1+theme.WAIT*3))
        self.assertEqual(up.result,"timeout")
        self.assertFalse(up.accept(ack))

    def test_first_no_commit_and_no_oversize(self):
        up=theme.Upload(self.a)
        data=up.next(10)
        self.assertTrue(up.accept(dict(orbit="pack_ack",v=10,id=data["id"],q=data["q"],result="committed")))
        self.assertEqual(up.result,"protocol")
        for images in ({},{**self.a.images,packs.FILES[0]:b'x'*28673},{**self.a.images,packs.FILES[0]:b'not a png'}):
            with self.assertRaises(BandError):theme.Upload(packs.Pack(self.a.meta,images))
        largest=b"X"*(packs.WATCH_TOTAL//len(packs.FILES)+1)
        self.assertLessEqual(len(largest),packs.WATCH_FRAME)
        with self.assertRaisesRegex(BandError,"THEME_SIZE"):
            theme.Upload(packs.Pack(self.c.meta,dict.fromkeys(packs.FILES,largest)))
        with self.assertRaises(BandError):theme.encode({"arbitrary":"a"*951})

    def test_wire_budget_is_bounded_including_envelope_and_no_paths_or_names(self):
        target=wire.message((1,PACKAGE.encode()),(2,CERT_ID))
        total=0
        with device() as talk:
            up=theme.Upload(self.c)
            while not up.finished:
                pkt=up.next(total+1)
                blob=theme.encode(pkt)
                self.assertLessEqual(len(blob),900)
                self.assertNotIn(b'frames/',blob)
                self.assertNotIn(b'amber-cat',blob)
                inner=wire.message((1,target),(2,blob))
                wirefile=wire.encode(wire.DATA,total,wire.CIPHER+wire.message((1,20),(2,8),(22,wire.message((9,inner)))))
                self.assertLessEqual(len(wirefile),963)
                self.assertTrue(up.accept(talk(pkt)))
                total+=1
                self.assertLess(total,2300)
            self.assertEqual(up.result,"committed")

    def test_only_explicit_cancel_finishes_a_live_upload(self):
        up=theme.Upload(self.a)
        pkt=up.next(0)
        abort=up.abort()
        self.assertEqual((abort["op"],abort["id"]),("abort",pkt["id"]))
        self.assertEqual(up.result,"cancelled")
        self.assertTrue(up.finished)
        self.assertIsNone(up.next(1))
        self.assertIsNone(up.abort())
