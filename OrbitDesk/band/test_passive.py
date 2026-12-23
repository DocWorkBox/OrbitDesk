"""Passive return on an already authorized session. No radio, device or UI."""
from unittest import TestCase
from .recovery import Recovery


def packet(seq,phase,kind,ms,frames,ok,*,gap=0,reason=None,**more):
    result=dict(seq=seq,phase=phase,event=kind,ms=ms,frames=frames,ok=ok,
                v=8,fail=0,pending=0,light="held" if ok else "pending",gap=gap,
                reason=(int(phase>1 or kind=="hide") if reason is None else reason))
    result.update(more)
    return result


def trace():
    # A system page lasts about a minute. There is a second very brief
    # hide while the app is still waiting for its first keep-screen result.
    return [(0,packet(7,1,"beat",10000,70,3)),
            (5,packet(8,1,"hide",15000,110,5)),
            (68,packet(9,2,"resume",2,0,0,gap=63100)),
            (68.02,packet(10,2,"hide",22,1,0,gap=63100)),
            (68.3,packet(11,3,"resume",2,0,0,gap=280)),
            (68.325,packet(12,3,"light",26,1,1,gap=280)),
            (73.4,packet(13,3,"beat",5101,39,2,gap=280))]


class ObserveOnly(TestCase):
    def start(self,count=2):
        self.log=[]
        self.r=Recovery(lambda what,**kw:self.log.append((what,kw)),observe_only=True)
        for at,row in trace()[:count]:self.assertIsNone(self.r.observe(row,at))

    def test_never_attempt_any_reopen_or_count_as_a_request(self):
        self.start()
        for at in [5,19.99,20,20.2,24,25,40,65,94.99]:
            self.assertFalse(self.r.reserve(at))
            self.assertIsNone(self.r.expired(at))
            self.assertIsNotNone(self.r.pending)
        self.assertEqual(self.r.expired(95),"not_returned")
        self.assertIsNone(self.r.pending)
        self.assertIsNone(self.r.attempt)
        self.assertFalse(self.r.reserve(110))

    def test_double_hide_waits_for_real_animation(self):
        self.start()
        for at,row in trace()[2:]:
            self.assertIsNotNone(self.r.pending)
            self.assertIsNone(self.r.observe(row,at))
            self.assertFalse(self.r.reserve(at))
        self.assertIsNone(self.r.pending)
        self.assertIsNone(self.r.attempt)
        self.assertEqual(self.log,[("recovery_wait",{"seconds":90}),
                                   ("returned",{"screen_verified":False})])

    def test_immediate_keep_callback_does_not_count_a_zero_frame(self):
        self.start(5)
        self.assertIsNone(self.r.observe(packet(12,3,"light",3,0,1,gap=280),68.305))
        self.assertIsNone(self.r.observe(trace()[-1][1],73.4))
        self.assertIsNotNone(self.r.pending)
        self.assertIsNone(self.r.observe(packet(14,3,"beat",10100,70,4,gap=280),78.5))
        self.assertIsNone(self.r.pending)
        self.assertEqual(self.log[-1][0],"returned")

    def test_anchor_is_never_postponed(self):
        self.start(5)
        self.assertEqual(self.r.expired(95.001),"not_returned")
        self.start(6)
        self.assertEqual(self.r.observe(trace()[-1][1],95),"not_returned")
        self.assertFalse(any(k=="returned" for k,_ in self.log))

    def test_exit_disconnect_and_malformed_sequences(self):
        for count in (2,3,4,5,6):
            self.start(count)
            self.assertEqual(self.r.observe(packet(260,3,"exit",123,5,1,reason=3),72),"exit")
            self.assertIsNone(self.r.pending)
            self.assertFalse(self.r.reserve(90))
            self.start(count)
            self.assertEqual(self.r.failed("disconnected"),"disconnected")
            self.assertIsNone(self.r.pending)
        for i,edits in ((2,dict(seq=14)),(2,dict(v=9)),(2,dict(frames=1)),(2,dict(phase=1)),
                        (2,dict(reason=4)),(2,dict(ms=18000)),(3,dict(reason=2)),(3,dict(light="failed")),
                        (4,dict(phase=4)),(4,dict(event="state")),(5,dict(fail=1)),(6,dict(pending=1)),
                        (6,dict(gap=310)),(6,dict(phase=2)),(6,dict(seq=21)),(6,dict(ms=2))):
            with self.subTest(i=i,edits=edits):
                self.start(i)
                at,row=trace()[i]
                self.assertIsNotNone(self.r.observe(dict(row,**edits),at))
                self.assertIsNone(self.r.pending)
                self.assertFalse(any(k=="returned" for k,_ in self.log))

    def test_pause_cannot_begin_without_good_adjacent_hold(self):
        self.start(0)
        self.assertEqual(self.r.observe(trace()[1][1],5),"hide")
        self.assertIsNone(self.r.pending)
        self.start(1)
        self.assertEqual(self.r.observe(trace()[1][1],40),"hide")
        self.assertIsNone(self.r.pending)

    def test_one_new_frame_is_not_enough_and_quiet_period_still_expires(self):
        self.start(6)
        self.assertIsNone(self.r.observe(dict(trace()[-1][1],frames=1),74))
        self.assertIsNotNone(self.r.pending)
        self.assertEqual(self.r.expired(95),"not_returned")
        self.assertFalse(any(k=="returned" for k,_ in self.log))

    def test_invalid_mode_never_falls_back_to_reopen(self):
        for value in (1,None,"true","off",[]):
            with self.assertRaises(ValueError):Recovery(lambda *a,**k:None,observe_only=value)


from collections import deque
from unittest.mock import patch
import json
import threading
from types import SimpleNamespace

from . import link, BandError
from ..phone import relay


class SessionTests(TestCase):
    def walk(self,channel,events,*,passive=True,cancel_at=100,older=False):
        writes=[]
        output=[]
        done=threading.Event()
        q=deque([(int(at*1000)+100,row) for at,row in events])
        now=0

        class Stream:
            observe_only=passive
            read_power=True
            def readline(self,size):
                done.wait(2)
                return b''

        def next_event(*unused):
            nonlocal now
            if not q or q[0][0]>now+100:
                now+=100
                if now>160000:raise AssertionError("not bounded")
                raise TimeoutError()
            now,row=q.popleft()
            if isinstance(row,Exception):raise row
            if row=="connect":return "connect",None
            return "ack",dict(row,state="idle",prev=0)

        class Peer:
            decoder=SimpleNamespace(buffer=b'')
            hello=None
            def settimeout(self,seconds):pass
            def sendall(self,b):
                if self.hello is None:
                    command,nonce=b.split(b" ",1)
                    if not older and command==b'OBSERVE/1':self.hello=b'OBSERVER '+nonce
                    else:self.hello=b'READY '+nonce
                else:writes.append((now,b.split()[0]))
            def recv(self,n):
                if self.hello:
                    b,self.hello=self.hello,b""
                    return b
                _,row=next_event()
                return b'ACK '+json.dumps(dict(row,orbit='ack')).encode()+b'\n'
            def open_pet(self):
                writes.append((now,b'OPEN'))
                return b'fixture'
            def launch_installed(self,app):writes.append((now,b'OPEN'))
            def _send(self,*args):writes.append((now,b'SEND'))

        def emit(e):output.append((now,e['event']))
        clock=SimpleNamespace(monotonic=lambda:now/1000)
        peer=Peer()
        try:
            with patch.object(link,'_inbound',side_effect=next_event),patch.object(
                    link,'time',clock),patch.object(relay,'time',clock):
                if channel=='direct':
                    end=link.make_link("idle",Stream(),emit)(peer)["reason"]
                else:
                    end=relay.communicate(peer,lambda:('idle',None),emit,
                                          lambda:now>=cancel_at*1000,observe_only=passive)
        except (OSError,BandError) as ex:end=str(ex)
        finally:done.set()
        return end,output,writes

    def test_both_routes_survive_quiet_minute_without_reopen(self):
        frames=trace()+[(76,packet(14,3,"exit",7600,50,3,gap=280,reason=3))]
        for channel in ("direct","phone"):
            rows=frames if channel=="phone" else [*frames[:2],(18,"connect"),*frames[2:]]
            end,out,writes=self.walk(channel,rows)
            self.assertEqual(end,"exit")
            self.assertIn((73500,"returned"),out)
            self.assertEqual(sum(item==b'OPEN' for _,item in writes),1)
            self.assertFalse([s for s in writes if 5100<=s[0]<73500])
            self.assertTrue([s for s in writes if 73500<=s[0]<76100])
            self.assertNotIn("recovery_requested",[k for _,k in out])

    def test_absolute_lease_and_normal_loss_are_separate(self):
        for channel in ("direct","phone"):
            for count,reason in ((1,"RECEIPT_LOST"),(2,"not_returned"),(6,"not_returned")):
                end,out,writes=self.walk(channel,trace()[:count])
                self.assertEqual(end,reason)
                self.assertNotIn("returned",[k for _,k in out])
                self.assertEqual(sum(k==b"OPEN" for _,k in writes),1)
            end,out,_=self.walk(channel,trace()[:2]+[(43,OSError("closed"))])
            self.assertEqual(end,"closed")
            self.assertNotIn("returned",[k for _,k in out])

    def test_old_phone_cannot_fall_back_to_a_second_launch(self):
        end,out,writes=self.walk('phone',trace(),older=True)
        self.assertIn(end,("PHONE_HANDSHAKE","PHONE_OBSERVE"))
        self.assertEqual(out,[])
        self.assertEqual(writes,[])

    def test_early_eof_from_a_legacy_phone_reports_the_requested_mode(self):
        for response in (b"",ConnectionResetError(),None):
            for passive in (True,False):
                with self.subTest(kind=type(response).__name__,passive=passive):
                    wrote=[]
                    now=[1]
                    def recv(n):
                        if isinstance(response,OSError):raise response
                        if response is None:
                            now[0]+=1
                            raise TimeoutError()
                        return response
                    peer=SimpleNamespace(sendall=wrote.append,recv=recv,settimeout=lambda _:None)
                    expected="PHONE_OBSERVE" if passive else (
                        "PHONE_HANDSHAKE" if response is None else "PHONE_CLOSED")
                    with patch.object(relay,'time',SimpleNamespace(monotonic=lambda:now[0])):
                        with self.assertRaisesRegex(BandError,expected):
                            relay.communicate(peer,lambda: self.fail("no face"),lambda _:self.fail("no event"),
                                              lambda:False,observe_only=passive)
                    self.assertEqual(len(wrote),1)
                    self.assertEqual(wrote[0].split()[0],b"OBSERVE/1" if passive else b"ORBIT/1")

    def test_phone_local_stop_ends_wait(self):
        end,out,writes=self.walk('phone',trace(),cancel_at=20)
        self.assertEqual(end,'input_closed')
        self.assertNotIn("recovery_requested",[k for _,k in out])
        self.assertEqual(sum(k==b"OPEN" for _,k in writes),1)
