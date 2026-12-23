"""Windows relay protocol tests use local sockets only. No discovery or pairing."""
import io
import json
import os
from pathlib import Path
import queue
import socket
import struct
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from OrbitDesk import worker as w
from OrbitDesk import live as l
from OrbitDesk.band import BandError
from OrbitDesk.phone import relay as r


def row(**overrides):
    data=dict(orbit="ack",event="state",state="working",light="held",v=8,
        seq=5,frames=50,ms=2400,gap=0,ok=1,fail=0,pending=0,prev=0,phase=1,reason=0)
    data.update(overrides)
    return ("ACK "+json.dumps(data,separators=(",",":"))+"\n").encode("ascii")


def phone(**changes):
    fields=dict(address=0xabcdef101112,authenticated=1,remembered=1,device_class=0x020c,name="My Phone")
    return r.candidate(SimpleNamespace(**dict(fields,**changes)))


class Duplex:
    """Use memory by default. The optional Windows socketpair uses loopback TCP."""
    def __init__(self):
        self.incoming=queue.Queue()
        self.pending=b""
        self.closed=False
        self.wait=3

    @classmethod
    def pair(cls):
        if os.environ.get("ORBIT_TEST_LOOPBACK")=="1":return socket.socketpair()
        a,b=cls(),cls()
        a.outgoing=b.incoming;b.outgoing=a.incoming
        return a,b

    def __enter__(self):return self
    def __exit__(self,*ignored):
        if not self.closed:self.outgoing.put(b"")
        self.closed=True

    def sendall(self,payload):self.outgoing.put(payload)
    def settimeout(self,seconds):self.wait=seconds
    def recv(self,size):
        try:return self.incoming.get(timeout=self.wait)
        except queue.Empty:raise TimeoutError()
    def makefile(self,mode):return self
    def read(self):return self.recv(4096)
    def readline(self):
        while b"\n" not in self.pending:
            data=self.read()
            if not data:break
            self.pending+=data
        head,ending,self.pending=self.pending.partition(b"\n")
        return head+ending


class Framing(unittest.TestCase):
    def test_no_nearby_scan_no_raw_address_no_same_name_confusion(self):
        p=phone()
        self.assertRegex(p.identifier,"^[a-f0-9]{16}$")
        for bad in ({"device_class":0x0404},{"device_class":0x010c},{"remembered":0},{"address":0},
                    {"authenticated":False},{"name":"\u200f\u0000"},{"name":""}):
            self.assertIsNone(phone(**bad))
        self.assertNotIn("abcdef",repr(p).lower())
        self.assertNotIn(str(p.address),repr(p))
        self.assertNotIn("\u202e",phone(name="A\u202eBCD").name)
        other=phone(address=111)
        with patch.object(r,"paired",return_value=[p,other]):
            self.assertEqual(r.listing(),[])
            with self.assertRaisesRegex(BandError,"PHONE_UNKNOWN"):r.selected(p.identifier)
        with patch.object(r,"paired",return_value=[p]):
            view=r.listing()
            self.assertEqual(view,[dict(phone_id=p.identifier,name=p.name)])
            self.assertEqual(r.selected(p.identifier),p)

    def test_service_class_not_an_arbitrary_rfcomm_port(self):
        family,addr,uuid,port=struct.unpack("<HQ16sI",r.address(0xabc123))
        self.assertEqual((family,addr,port),(32,0xabc123,0))
        self.assertEqual(uuid,r.SERVICE.bytes_le)
        source=(Path(__file__).parent/"phone"/"src"/"Wire.java").read_text("utf8")
        self.assertIn(str(r.SERVICE),source)
        with self.assertRaises(BandError):r.address(2**48)
        fake=Mock()
        r.secure(fake)
        self.assertEqual([item.args for item in fake.setsockopt.call_args_list],[(3,-2147483647,1),(3,2,1)])

    def test_read_chopped_frames_and_reject_unbounded_or_non_ascii_lines(self):
        first,second=row(),row(seq=6)
        reader=r.Lines()
        for b in first[:20]:reader.add(bytes([b]))
        self.assertIsNone(reader.take())
        reader.add(first[20:]+second)
        self.assertEqual(reader.take(),first[:-1])
        self.assertEqual(reader.take(),second[:-1])
        self.assertIsNone(reader.take())
        for buf in (b"\n",b"ACK \x80\n",b"a"*1100,b"foo\r\n",b"bar\x00\n",b"a\n"*5000):
            with self.assertRaises(BandError):
                bad=r.Lines();bad.add(buf);bad.take()

    def test_output_only_face_and_known_slots(self):
        self.assertEqual(r.face(("waiting",None)),b"FACE waiting -\n")
        self.assertEqual(r.face(("idle",2)),b"FACE idle 2\n")
        for mode,skin in (("idle",True),("idle",3),("CALL",None),("done\nOPEN",None),("idle","-")):
            with self.assertRaises(BandError):r.face((mode,skin))

    def test_auth_hint_or_third_party_data_never_allowed(self):
        p=phone()
        with patch.object(w.live,"running",return_value=False),patch.object(w.subprocess,"Popen") as child:
            for bad in ({},{"phone_id":p.identifier},{"phone_id":p.identifier,"confirmed":1},
                        {"phone_id":"bad","confirmed":True},{"phone_id":p.identifier,"auth_key":"x","confirmed":True}):
                self.assertFalse(w.handle(dict(action="linkPhone",args=bad))["ok"])
            child.assert_not_called()
        with patch.object(r,"paired",return_value=[p]) as scan:
            self.assertFalse(w.handle(dict(action="listPhones",args={"address":1}))["ok"])
            scan.assert_not_called()
            result=w.handle(dict(action="listPhones"))
            self.assertEqual(result["phones"],r.listing())

    def play(self,responder,cancel=lambda:False):
        events=[]
        client,peer=Duplex.pair()
        errors=[]
        def serve():
            with peer:
                try:
                    peer.settimeout(3)
                    with peer.makefile("rb") as pipe:responder(pipe,peer)
                except Exception as ex:errors.append(ex)
        t=threading.Thread(target=serve,daemon=True);t.start()
        try:
            with client:
                why=r.communicate(client,lambda:("working",1),events.append,cancel)
        finally:
            t.join(4)
            if errors:raise errors[0]
            self.assertFalse(t.is_alive())
        return why,events

    def test_live_roundtrip_removes_extra_data_preserves_exit(self):
        def server(inp,peer):
            hello=inp.readline()
            self.assertRegex(hello,rb"^ORBIT/1 [0-9a-f]{16}\n$")
            peer.sendall(b"READY "+hello.split(b" ")[1])
            self.assertEqual(inp.readline(),b"OPEN\n")
            self.assertEqual(inp.readline(),b"FACE working 1\n")
            peer.sendall(row(private="not visible",call="DIAL")+row())
            peer.sendall(row(seq=6,event="exit",reason=3,light="released"))
        end,out=self.play(server)
        self.assertEqual(end,"exit")
        self.assertEqual([d["event"] for d in out],["requested","sent","ack","ack"])
        self.assertNotIn("auth_key",str(out));self.assertNotIn("DIAL",str(out));self.assertNotIn("not visible",str(out))
        self.assertFalse(out[0]["authenticated"])
        self.assertFalse(out[0]["screen_verified"])

    def test_refuse_wrong_service_and_untyped_payload(self):
        def wrong(inp,peer):
            inp.readline()
            peer.sendall(b"READY abcdef\n")
            self.assertEqual(inp.read(),b"")
        with self.assertRaisesRegex(BandError,"PHONE_HANDSHAKE"):self.play(wrong)
        for data in (b"DIAL\n",row(event="secret"),b"ACK {}\n",b"OPEN\n"):
            def other(inp,peer):
                peer.sendall(b"READY "+inp.readline().split(b" ")[1])
                self.assertEqual(inp.readline(),b"OPEN\n")
                peer.sendall(data)
            with self.assertRaisesRegex(BandError,"PHONE_FRAME"):self.play(other)

    def test_no_spurious_direct_installation_or_authorization(self):
        event=json.loads(row(v=10,assets=1,skin=1)[4:].decode())
        event.pop("orbit")
        with tempfile.TemporaryDirectory() as path,patch.multiple(l,HOME=Path(path),**{n:Path(path)/n for n in
            ("LOCK","STOP","WORK","ORDER","FACE","CANCEL","STATUS","MOTION")}),patch.object(l,"execute") as direct:
            def relay(ident,read,emit,cancel):
                self.assertEqual(ident,phone().identifier)
                emit({"event":"requested"})
                emit({"event":"ack","receipt":event})
                view=l.info()
                self.assertEqual(view["route"],"phone")
                self.assertTrue(view["running"])
                self.assertTrue(view["fresh"])
                self.assertFalse(view["advancing"])
                emit({"event":"ack","receipt":dict(event,seq=6,frames=51,ms=2450)})
                self.assertTrue(l.info()["advancing"])
                self.assertFalse(view["assets"])
                with patch.object(w.audio,"snapshot",return_value={}),patch.object(w,"band_exec",return_value={"devices":[]}):
                    result=w.status()
                    self.assertFalse(result["band"]["authenticated"] or result["band"]["installed"])
                    report=w.handle(dict(action="exportDiagnostics"))["report"]
                    self.assertNotIn(ident,str(report))
                return "exit"
            with patch.object(r,"run",side_effect=relay) as use:
                l.serve(io.BytesIO(json.dumps({"phone_id":phone().identifier}).encode()))
                use.assert_called_once()
            direct.assert_not_called()
            self.assertFalse(l.running())
            self.assertEqual(l.load(l.STATUS)["state"],"OFF")
            last=l.info()
            self.assertFalse(last["running"] or last["fresh"] or last["advancing"])
            self.assertEqual((last["route"],last["end"],last["ack"]),("phone","exit",2))
            self.assertNotIn(phone().identifier,l.STATUS.read_text())


if __name__=="__main__":unittest.main()
