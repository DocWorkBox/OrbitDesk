"""Exercise the foreground v10 transfer bridge without a radio or any device secrets."""
import json
import threading
import time
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from OrbitDesk import worker as w
from OrbitDesk.band import link, BandError, PACKAGE, CERT_ID, wire
from OrbitDesk.faces import facepacks as packs
from OrbitDesk.band.test_theme import device


class PushTest(unittest.TestCase):
    def setUp(self):
        self.home=tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.tmp=Path(self.home.name)
        self.library=packs.Library(self.tmp/"faces")
        sample=self.library.get("tidal-byte")
        attrs=dict(sample.meta,id="ocean-test",name="新表情")
        f=self.tmp/"pack.zip"
        f.write_bytes(packs.encode(attrs,sample.images))
        saved=self.library.install(f)
        self.qty={"id":saved["id"],"sha256":saved["sha256"],"confirmed":True}
        self.status={"state":"ACK","version":10,"ack":1,"assets":True,"sync":"idle","running":True,
                     "route":"direct","fresh":True}
        self.notes=[]
        self.api=getattr(w.live,"ThemeFlow",None)
        self.assertIsNotNone(self.api)
        for item in (patch.object(w.live,"HOME",self.tmp),patch.object(w.live,"ORDER",self.tmp/"order.json"),
                patch.object(w.live,"CANCEL",self.tmp/"cancel"),patch.object(w.live,"info",return_value=self.status),
                patch.object(w.live,"running",return_value=True),patch.object(w.web,"HOME",self.tmp),
                patch.object(w.live,"STOP",self.tmp/"stop"),patch.object(w.live,"FACE",self.tmp/"preview"),
                patch.object(w.station,"STATUS",self.tmp/"status"),patch.object(w.live,"WORK",self.tmp/"work"),
                patch.object(packs,"Library",return_value=self.library)):
            item.start();self.addCleanup(item.stop)
        self.flow=self.api(self.notes.append)
        self.clock=100
        self.initial={"v":10,"assets":1,"event":"state","skin":0,"state":"idle","light":"held","seq":1,"frames":100,
                      "ms":30000,"phase":1,"ok":10,"pending":0,"fail":0,"gap":0,"reason":0,"prev":0}

    def push(self,args=None):
        return w.handle({"action":"syncPack","args":self.qty if args is None else args})

    def mocked_transfer(self,drop=False):
        self.assertTrue(self.push()["ok"])
        self.flow.observe(self.initial,self.clock)
        with device() as talk:
            for _ in range(300):
                self.clock+=.04
                packet=self.flow.next(self.clock)
                if packet is None:break
                data=talk(packet)
                if packet["op"]=="finish" and drop:break
                self.flow.reply(data,self.clock)
                if packet["op"]=="finish":break
        self.assertEqual(packet["op"],"finish")
        return dict(self.initial,skin=3,pack=packet["id"],frames=200,seq=2)

    def test_preview_is_explicit_and_bounded(self):
        for args in ({},dict(self.qty,confirmed=False),dict(self.qty,confirmed=1),dict(self.qty,path="x"),
                     dict(self.qty,id="../x"),dict(self.qty,id="tidal-byte"),dict(self.qty,sha256="0"*64)):
            self.assertFalse(self.push(args)["ok"])
        self.assertFalse(w.live.ORDER.exists())
        for update in ({"running":False},{"ack":0},{"assets":False},{"version":9},{"state":"RECOVERING"},{"sync":"syncing"},
                       {"route":"phone"},{"fresh":False},{"route":None},{"fresh":None}):
            with patch.dict(self.status,update):self.assertFalse(self.push()["ok"])
        self.assertFalse(w.live.ORDER.exists())
        self.assertTrue(self.push()["ok"])
        self.assertFalse(self.push()["ok"])
        self.assertTrue(w.live.ORDER.exists())
        self.assertIsNone(self.flow.next(self.clock))
        self.flow.observe(self.initial,self.clock)
        self.assertEqual(self.flow.next(self.clock+.2)["op"],"begin")
        self.assertEqual(self.notes[-1]["sync"],"syncing")

    def test_only_the_matching_new_frame_can_confirm(self):
        ack=self.mocked_transfer()
        self.assertEqual(self.notes[-1]["sync"],"confirming")
        self.assertFalse(self.library.selected.exists())
        self.flow.observe(dict(ack,pack="abcd1234"),self.clock+.2)
        self.assertNotEqual(self.notes[-1]["sync"],"applied")
        self.flow.observe(ack,self.clock+.4)
        self.assertNotEqual(self.notes[-1]["sync"],"applied")
        self.flow.observe(dict(ack,seq=3,frames=204,ok=11,ms=31000),self.clock+1.4)
        self.assertEqual(self.notes[-1]["sync"],"applied")
        self.assertEqual(self.notes[-1]["completed"],48)
        self.assertEqual(self.library.selected.read_text("ascii"),"ocean-test")
        self.assertFalse(self.notes[-1].get("screen_verified"))
        self.flow.observe(dict(ack,seq=4,skin=0,frames=205),self.clock+1.5)
        self.assertEqual(self.notes[-1]["sync_error"],"display")
        self.assertNotIn(self.qty["sha256"],str(self.notes))

    def test_cache_commit_requires_uninterrupted_proof(self):
        ack=self.mocked_transfer()
        at=self.clock
        for desc,changes,advance,initial in [
            ("phase",dict(phase=2),2,{}),("skipped",dict(seq=7),2,{}),
            ("gap",dict(event="gap",gap=1),2,{}),
            ("hold failed",dict(fail=2),2,{}),("timeout",dict(pending=1),2,{}),
            ("device clock",dict(ms=12),2,{}),("device age",dict(ms=52000),2,{}),
            ("host age",{},20.1,{}),("older callback",dict(ok=4),2,{}),
            ("stuck hold",dict(ok=10),2,{}),("no lamp",{},2,dict(light="failed")),
            ("restart",dict(event="resume",phase=2),2,{}),
            ("changed build",dict(build=15),2,{}),("replayed counter",dict(seq=2),2,{}),
            ("frozen device clock",dict(ms=30000),2,{}),("host clock",{},-.1,{}),("stalled frame",dict(frames=200),2,{})]:
            with self.subTest(desc),patch.object(self.library,"choose") as choose:
                flow=self.api(self.notes.append)
                flow.name=self.flow.name
                flow.check=self.flow.check
                flow.upload=self.flow.upload
                flow.hold_skin=True
                flow.deadline=at+23
                start=dict(ack,**initial)
                end=dict(ack,seq=3,ok=11,ms=32000,frames=208)
                end.update(changes)
                flow.observe(start,at)
                flow.observe(end,at+advance)
                self.assertIsNone(flow.applied)
                self.assertFalse(self.library.selected.exists())
                choose.assert_not_called()

    def test_delayed_ack_cannot_beat_confirmation_deadline(self):
        ack=self.mocked_transfer()
        self.flow.observe(ack,self.clock+20)
        self.flow.observe(dict(ack,seq=3,frames=240,ms=33000,ok=11),self.clock+23)
        self.assertEqual(self.notes[-1].get("sync_error"),"unknown")
        self.assertIsNone(self.flow.applied)
        self.assertFalse(self.library.selected.exists())

    def test_cache_confirmation_can_recover_without_resending(self):
        ack=self.mocked_transfer()
        self.flow.observe(ack,self.clock+.1)
        # Missed a message, but this new held receipt can start a new window.
        restarted=dict(ack,seq=5,frames=204,ms=30500,ok=11,pending=1)
        self.flow.observe(restarted,self.clock+.6)
        self.assertFalse(self.library.selected.exists())
        self.flow.observe(dict(restarted,seq=6,frames=208,ms=31200),self.clock+1.3)
        self.assertFalse(self.library.selected.exists())
        self.flow.observe(dict(restarted,seq=7,frames=212,ms=31700,ok=12),self.clock+1.8)
        self.assertEqual(self.notes[-1]["sync"],"applied")
        self.assertEqual(self.library.selected.read_text("ascii"),"ocean-test")

    def test_final_packet_loss_no_false_success(self):
        ack=self.mocked_transfer(drop=True)
        for _ in range(3):
            self.clock+=4.1
            self.flow.next(self.clock)
        self.assertEqual(self.notes[-1]["sync_error"],"unknown")
        self.assertFalse(self.library.selected.exists())
        self.flow.observe(ack,self.clock+1)
        self.assertNotEqual(self.notes[-1]["sync"],"applied")

    def test_cancel_hide_and_replaced_archive(self):
        self.assertTrue(self.push()["ok"])
        self.flow.observe(self.initial,self.clock)
        self.assertEqual(self.flow.next(self.clock)["op"],"begin")
        self.assertTrue(w.handle({"action":"cancelSync"})["ok"])
        self.assertEqual(self.flow.next(self.clock+.3)["op"],"abort")
        self.assertEqual(self.notes[-1]["sync"],"cancelled")
        self.assertTrue(self.push()["ok"])
        self.flow.next(self.clock+1)
        self.flow.observe(dict(self.initial,event="hide"),self.clock+2)
        self.assertEqual(self.notes[-1]["sync_error"],"hidden")
        self.assertFalse(self.library.selected.exists())
        self.flow.observe(self.initial,self.clock+3)
        self.assertTrue(self.push()["ok"])
        (self.library.custom/"ocean-test.orbitface").write_bytes(b"no longer a pack")
        self.assertIsNone(self.flow.next(self.clock+4))
        self.assertEqual(self.notes[-1]["sync_error"],"changed")

    def test_confirmation_times_out_if_the_band_sends_no_new_frames(self):
        ack=self.mocked_transfer()
        self.flow.observe(ack,self.clock+1)
        self.flow.observe(dict(ack,seq=3),self.clock+5)
        self.assertIsNone(self.flow.next(self.clock+25))
        self.assertEqual(self.notes[-1]["sync_error"],"unknown")
        self.assertFalse(self.library.selected.exists())

    def test_shortcut_receipt_requires_current_signature_and_package(self):
        good={"orbit":"pack_ack","id":"ab4321df","v":10,"q":1,"result":"saved"}
        class Session:
            rx=bytes(16)
            def _next(self,deadline):
                from OrbitDesk.band.transport import _cipher
                app=wire.message((1,PACKAGE.encode()),(2,self.cert))
                body=wire.message((1,app),(2,json.dumps(self.payload).encode()))
                incoming=wire.message((1,20),(2,9),(22,wire.message((9,body))))
                return wire.DATA,wire.CIPHER+_cipher(self.rx,incoming)
        s=Session()
        s.cert=bytes(20);s.payload=good
        self.assertEqual(link._inbound(s,1),(None,None))
        s.cert=CERT_ID
        self.assertEqual(link._inbound(s,1),("pack",good))
        s.payload=dict(good,meta="ignored")
        self.assertEqual(link._inbound(s,1),(None,None))

    def test_real_link_loop_with_simulated_socket_and_javascript_device(self):
        from OrbitDesk.band import __main__ as cli,transport
        from OrbitDesk.band.test_band import SimulatedPeer,REQ,D
        done=threading.Event()
        initial=dict(self.initial,orbit="ack")
        history=[]
        owner=self
        class Input:
            themes=owner.flow
            def readline(self,size):
                if not done.wait(10):return b""
                return b""
        class Peer(SimulatedPeer):
            def sendall(self,data):
                kind,_,body=wire.Decoder().read(data)
                if kind!=wire.DATA or not body.startswith(wire.CIPHER):
                    return super().sendall(data)
                parsed=wire.unpack(transport._cipher(self.rx,body[2:]))
                if parsed.get(1)!=[20] or parsed.get(2)!=[8]:
                    return super().sendall(data)
                entry=wire.nested(parsed,22,9)
                assert wire.one(entry,1)==self.target
                msg=json.loads(wire.one(entry,2))
                history.append(msg.get("op","face"))
                if msg.get("orbit")=="pack":
                    self.reply_js(talk(msg))
                    if msg["op"]=="finish":
                        self.reply_js(dict(initial,pack=msg["id"],skin=3,seq=4,frames=310))
                        self.next_receipt=dict(initial,pack=msg["id"],skin=3,seq=5,frames=315,ms=30500,ok=11)
                else:
                    self.reply_js(initial)
            def recv(self,n):
                if not self.out:
                    if getattr(self,"next_receipt",None):
                        time.sleep(.44)
                        self.reply_js(self.next_receipt)
                        self.next_receipt=None
                    elif owner.notes and owner.notes[-1]["sync"]=="applied":
                        done.set()
                    else:time.sleep(.002)
                return super().recv(n)
            def reply_js(self,doc):
                if doc["orbit"]=="ack":
                    doc={**{k:1 for k in link.COUNTS},**doc}
                response=wire.message((1,self.target),(2,json.dumps(doc).encode()))
                self.respond(wire.message((1,20),(2,9),(22,wire.message((9,response)))))
        p=Peer(present=True,version=10)
        self.assertTrue(self.push()["ok"])
        with device() as talk, patch.object(cli,"paired_devices",return_value=[D]),patch.object(transport.socket,"socket",return_value=p):
            result=cli.execute("link",dict(REQ,confirm=PACKAGE),stream=Input())
        self.assertTrue(done.is_set())
        self.assertEqual(history[:2],["face","begin"])
        self.assertEqual(history.count("finish"),1)
        self.assertEqual(self.notes[-1]["sync"],"applied")
        self.assertEqual(result["reason"],"input_closed")
        self.assertNotIn((20,1),p.commands)
        self.assertFalse(p.parts)
