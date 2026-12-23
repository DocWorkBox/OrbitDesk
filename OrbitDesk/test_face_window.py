"""Short-lived polling around live Dot changes. No device or profile."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch, Mock

from OrbitDesk import live
from OrbitDesk.band import link
from OrbitDesk.phone import relay

def msg(phase="LISTENING",**kw):
    return dict(dict(state=phase,web=True,at=98,attempt=dict(ui=850,duplex=430)),**kw)

class Timing(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        for p in (patch.multiple(live,STOP=root/"stop",FACE=root/"face",WORK=root/"work"),
                  patch.object(live.station,"STATUS",root/"voice"),
                  patch.object(live.web,"HOME",root)):
            p.start()
            self.addCleanup(p.stop)
        self.f=live.FaceFeed()

    def show(self,voice,wall=100,mono=10):
        self.assertTrue(live.save(live.station.STATUS,voice))
        with patch.object(live,"time",SimpleNamespace(time=lambda:wall,monotonic=lambda:mono)):
            return self.f.current()[0]

    def interval(self,at,fast=True):
        for base in (.14,.20):
            self.assertEqual(link.receive_interval(self.f,at,base),.028 if fast else base)

    def test_waiting_while_dialing_does_not_invite_speech(self):
        for phase in ("KEY","TRAY","KEYWORD","PANEL","DIALING","MIC_ONLY","LISTENING"):
            self.assertEqual(self.show(msg(phase,attempt={"duplex":300})),"waiting")
            self.interval(10)
            self.assertFalse(self.f.allow_waiting())

    def test_listening_needs_both_ui_and_duplex_and_restarts_once(self):
        self.show(msg(at=100,attempt={}))
        self.interval(10.7)
        self.assertEqual(self.show(msg(at=101),101,11.7),"thinking")
        self.interval(12.2)
        self.show(msg(at=102),102,13.3)
        self.interval(13.51,False)
        with patch.object(live.time,"time",return_value=103):
            self.assertFalse(self.f.allow_waiting())

    def test_stale_queued_question_must_not_follow_an_answer(self):
        self.show(msg("DIALING"))
        for row in (msg("SPEAKING",attempt=dict(ui=750,duplex=340,signal=910)),msg("LOCAL_KEYWORD"),
                    msg(at=50),msg("STOPPED"),msg("ENDED"),msg("ROUTE_CONFLICT"),
                    msg(),msg(at=125),msg(at=110,attempt={}),{}):
            self.assertTrue(live.save(live.station.STATUS,row))
            with patch.object(live.time,"time",return_value=101):
                self.assertFalse(self.f.allow_waiting(),row)

    def test_user_preview_and_work_waiting_do_not_poll_or_need_a_call(self):
        self.assertTrue(live.save(live.FACE,dict(state="waiting",at=98)))
        self.assertEqual(self.show(msg("LOCAL_KEYWORD")),"waiting")
        self.interval(10,False)
        self.assertTrue(self.f.allow_waiting())
        self.assertTrue(live.save(live.WORK,dict(state="waiting",at=104)))
        with patch.object(live.web,"settings",return_value=dict(workEvents=True)):
            self.assertEqual(self.show(msg("OFF",at=104),105,15),"waiting")
            self.interval(15,False)
            self.assertTrue(self.f.allow_waiting())

    def test_only_recent_live_web_stages_qualify(self):
        for row in (msg(web=False),msg(at=96),msg(at=101),msg("OFF"),msg("RELEASING"),
                    msg(at=True),msg(at=None),msg("NOT_READY"),msg(web=1),msg("BUTTON_READY"),
                    msg("FACE"),{}):
            self.f=live.FaceFeed()
            self.show(row)
            self.interval(10,False)

    def test_call_published_during_the_read_is_not_a_future_event(self):
        # The publisher stores whole seconds. A read can straddle the boundary.
        for check in (False,True):
            wall=[99.999]
            self.show(msg("DIALING"))
            def read(path):
                if path!=live.station.STATUS:return {}
                wall[0]=100.001
                return msg("DIALING",at=100)
            with patch.object(live,"load",read),patch.object(live,"time",SimpleNamespace(
                    time=lambda:wall[0],monotonic=lambda:22)):
                if check:self.assertTrue(self.f.allow_waiting())
                else:self.assertEqual(self.f.current()[0],"waiting")

    def test_never_extend_on_repeated_capture_or_hold_after_hangup(self):
        self.show(msg(at=100))
        self.interval(10)
        for t in (11,12,15,20):
            self.show(msg(at=90+t),90+t,t)
            self.interval(t,t==11)
        self.show(msg("SPEAKING",at=110,attempt={"duplex":400,"ui":800,"signal":930}),110,20.1)
        self.interval(20.2)
        self.interval(20.6,False)
        self.show(msg("LISTENING",at=111),111,21)
        self.interval(21)
        self.show(msg("ENDED",at=111),111,21.1)
        self.interval(21.1,False)

    def test_file_reader_uses_short_wait_only_during_the_window(self):
        self.assertEqual(self.show(msg("DIALING")),"waiting")
        with patch.object(self.f,"current",return_value=("waiting",0)),patch.object(
                self.f.finished,"wait",side_effect=lambda n:self.f.finished.set()) as w,patch.object(
                live.time,"monotonic",return_value=10.18):
            self.f.last=("waiting",0)
            self.assertEqual(self.f.readline(257),b"")
            w.assert_called_once_with(.028)

    def test_legacy_or_invalid_stream_does_not_change_timeout(self):
        for item in (None,Mock(),object(),SimpleNamespace(voice_until=11.81),
                     SimpleNamespace(voice_until=True),SimpleNamespace(voice_until=float("inf")),
                     SimpleNamespace(voice_until=10),SimpleNamespace(voice_until="11")):
            self.assertEqual(link.receive_interval(item,10,.2),.2)
        self.show(msg())
        self.interval(9,False)

    def test_direct_transport_filters_stale_waiting_only(self):
        for label,allowed,sent in (("waiting",False,False),("waiting",True,True),("thinking",False,True)):
            stream=SimpleNamespace(voice_until=10.5,allow_waiting=Mock(return_value=allowed))
            def consume(source,box,stop):
                box.put_nowait((label,0))
            def inbound(sock,deadline):
                self.assertAlmostEqual(deadline,10.028)
                raise OSError("end of fixture")
            with patch.object(link,"threading",SimpleNamespace(Event=link.threading.Event,Thread=lambda **kw:
                      SimpleNamespace(start=lambda:kw["target"](*kw["args"])))),patch.object(
                      link,"time",SimpleNamespace(monotonic=lambda:10)),patch.object(link,"_consume",consume),patch.object(
                      link,"_inbound",inbound),patch.object(link,"_status"),patch.object(link,"_face") as send:
                with self.assertRaisesRegex(OSError,"end of fixture"):
                    link.make_link("idle",stream,None)(SimpleNamespace(open_pet=lambda:1))
                self.assertEqual(send.called,sent)
                self.assertEqual(stream.allow_waiting.called,label=="waiting")

    def test_relay_keeps_handshake_normal_and_does_not_write_more_faces(self):
        feed=self.f
        self.show(msg())
        waits=[];writes=[]
        class Pipe:
            def sendall(self,data):writes.append(data)
            def settimeout(self,t):waits.append(t)
            def recv(self,size):
                if len(writes)==1:return b"READY "+writes[0].split(b" ")[1]
                raise OSError("end of fixture")
        with patch.object(relay,"time",SimpleNamespace(monotonic=lambda:10.2)),patch.object(
                   feed,"current",return_value=("waiting",0)):
            with self.assertRaisesRegex(OSError,"end of fixture"):
                relay.communicate(Pipe(),feed,lambda e:None,lambda:False)
        self.assertEqual(waits,[2,.14,2,.028])
        self.assertEqual(writes[1:],[b"OPEN\n"])

    def test_phone_gap_starts_after_the_face_file_read(self):
        t=[0.]
        sent=[]
        class Pipe:
            nonce=None
            def settimeout(self,d):pass
            def sendall(self,data):
                if data.startswith(b"ORBIT/1 "):self.nonce=data.split(b" ")[1]
                if data.startswith(b"FACE "):sent.append(t[0])
            def recv(self,n):
                if self.nonce:
                    nonce,self.nonce=self.nonce,None
                    return b"READY "+nonce
                if t[0]>=1.21 and len(sent)!=2:raise AssertionError("missing face")
                t[0]=.75 if not sent else 1.08 if t[0]<1.08 else 1.21
                if len(sent)==2:raise OSError("stop")
                raise TimeoutError()
        def current():
            if t[0]==.75:t[0]+=.12
            return ("done" if sent else "waiting",0)
        with patch.object(relay,"time",SimpleNamespace(monotonic=lambda:t[0])):
            with self.assertRaisesRegex(OSError,"stop"):
                relay.communicate(Pipe(),current,lambda e:None,lambda:False)
        self.assertGreaterEqual(sent[1]-sent[0],.32)

    def test_direct_gap_starts_after_the_question_recheck(self):
        t=[0.]
        sent=[];queue=[]
        def readable():
            t[0]+=.12
            return True
        def start(source,box,stop):
            queue.append(box)
            box.put_nowait(("waiting",0))
        def inbound(sock,deadline):
            if len(sent)==2:raise OSError("stop")
            if t[0]>=.38:raise AssertionError("missing face")
            if t[0]<.26:
                queue[0].put_nowait(("done",0))
                t[0]=.26
            else:t[0]=.38
            raise TimeoutError()
        with patch.object(link,"threading",SimpleNamespace(Event=link.threading.Event,Thread=lambda **kw:
                SimpleNamespace(start=lambda:kw["target"](*kw["args"])))),patch.object(
                link,"time",SimpleNamespace(monotonic=lambda:t[0])),patch.object(link,"_consume",start),patch.object(
                link,"_inbound",inbound),patch.object(link,"_status"),patch.object(link,"_face",lambda *a:sent.append(t[0])):
            with self.assertRaisesRegex(OSError,"stop"):
                peer=SimpleNamespace(open_pet=lambda:1,decoder=SimpleNamespace(buffer=b""))
                link.make_link("idle",SimpleNamespace(allow_waiting=readable),None)(peer)
        self.assertGreaterEqual(sent[1]-sent[0],.25)
