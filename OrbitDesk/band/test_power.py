"""Battery evidence is separate from app receipts. All links in these tests are simulated."""
import threading
import unittest
from unittest.mock import patch
from . import health, link, transport, wire, __main__ as cli
from .test_band import SimulatedPeer, D, REQ, PACKAGE
from .test_health import ack
from .wire import message as pb


def response(battery, subtype=1, status=0, kind=2):
    payload=pb((2,pb((1,battery)))) if subtype==1 else pb((63,battery))
    return pb((1,kind),(2,subtype),(4,payload),(100,status))


class PowerTests(unittest.TestCase):
    def test_exact_type_level_and_charge_states_with_no_private_fields(self):
        for subtype in (1,97):
            for code,label in enumerate(("unknown","charging","unplugged","full")):
                data=pb((1,100),(2,code),(3,b"not exported"),(4,b"arbitrary data"))
                self.assertEqual(link.power.parse(wire.unpack(response(data,subtype))),
                                 {"percent":100,"charge":label})
        self.assertEqual(link.power.parse(wire.unpack(response(pb((1,0))))),
                         {"percent":0,"charge":"unknown"})
        self.assertEqual(link.power.parse(wire.unpack(response(pb((1,50),(2,99)))))["charge"],"unknown")

    def test_reject_incomplete_ambiguous_or_failed_battery_responses(self):
        ok=pb((1,40),(2,1))
        for msg in (response(ok,kind=20),response(ok,subtype=2),response(ok,status=1),
                    response(ok)+pb((2,1)),response(ok)+pb((100,0)),response(b'\x80'),
                    response(pb((1,b"40"))),response(pb((1,101))),response(b""),
                    response(pb((1,40),(1,41))),response(ok+pb((2,2))),response(ok+pb((2,b"1"))),
                    pb((1,2),(2,1),(4,pb((2,pb((1,ok),(1,ok))))))):
            self.assertIsNone(link.power.parse(wire.unpack(msg)))
        self.assertIsNone(link.power.parse({}))

    def test_only_poll_in_foreground_after_a_healthy_receipt_and_stop_on_no_response(self):
        poll=link.power.Poll()
        for row in (ack(event="hide"),ack(event="gap"),ack(pending=1),ack(light="failed"),ack(frames=0)):
            self.assertFalse(poll.due(row,1))
        self.assertTrue(poll.due(ack(),3))
        self.assertFalse(poll.due(ack(),7))
        self.assertFalse(poll.due(ack(),400))
        poll.observed(401)
        self.assertFalse(poll.due(ack(),580))
        self.assertTrue(poll.due(ack(),581))

    def test_real_packet_parser_with_synthetic_encrypted_peer_and_no_extra_face_receipt(self):
        ready=threading.Event()
        class Input:
            read_power=True
            def readline(self,limit):
                ready.wait(2)
                return b'{"stop":"yes"}\n'
        class PowerPeer(SimulatedPeer):
            receipt_overrides=dict(pending=0,reason=0,gap=0,fail=0)
            def sendall(self,data):
                kind,number,body=wire.Decoder().read(data)
                if (self.authenticated and kind==wire.DATA and body.startswith(wire.CIPHER)
                        and transport._cipher(self.rx,body[2:])==pb((1,2),(2,1))):
                    self.commands.append((2,1))
                    self.respond(response(pb((1,94),(2,1),(3,b"private"))))
                else:super().sendall(data)
        events=[]
        def emit(event):
            events.append(event)
            if event["event"]=="power":ready.set()
        peer=PowerPeer(present=True)
        with patch.object(transport.socket,"socket",return_value=peer),patch.object(cli,"paired_devices",return_value=[D]):
            result=cli.execute("link",dict(REQ,confirm=PACKAGE),stream=Input(),emit=emit)
        self.assertEqual(result["reason"],"input_closed")
        self.assertEqual([x for x in events if x["event"]=="power"],
                         [dict(event="power",percent=94,charge="charging")])
        self.assertEqual(sum(x["event"]=="ack" for x in events),1)
        self.assertNotIn("private",str(events))
        self.assertEqual(peer.commands.count((2,1)),1)
        self.assertGreater(peer.commands.index((2,1)),peer.commands.index((20,8)))
        self.assertTrue(peer.closed)

    def test_latest_sample_and_hide_sample_do_not_extend_animation_liveness(self):
        d={"route":"direct"}
        t=health.Tracker()
        t.note(d,ack(),1);t.note(d,ack(seq=17,ms=6000,frames=102),2)
        t.power(d,dict(percent=100,charge="charging",path="private"),9)
        self.assertFalse(health.view(d,True,22)["fresh"])
        self.assertEqual(health.view(d,True,22)["power_age"],13)
        t.note(d,ack(event="hide",reason=1,seq=18),52)
        t.power(d,dict(percent=96,charge="unplugged"),70)
        v=health.view(d,True,75)
        self.assertEqual(v["before_hide"],dict(percent=100,charge="charging",seconds=43))
        self.assertEqual(v["power"],dict(percent=96,charge="unplugged"))
        self.assertEqual((v["power_age"],v["receipt_age"]),(5,23))
        self.assertNotIn("private",str(d))
        self.assertFalse(v["advancing"])
        self.assertIsNone(health.view(d,False,76)["power_age"])
        self.assertIsNone(health.view(d,True,67)["power_age"])
        t.note(d,ack(event="hide",reason=1),331)
        self.assertIsNone(health.view(d,False,334)["before_hide"])

    def test_corrupt_values_and_phone_relay_cannot_create_power_evidence(self):
        for charge,percent in (("unknown",True),("ok",90),("charging",101),("private",96),([],30)):
            d={"route":"direct","power":{"percent":percent,"charge":charge},
               "power_ms":1000,"before_hide":{"percent":percent,"charge":charge,"seconds":0}}
            out=health.view(d,True,2)
            self.assertIsNone(out["power"]);self.assertIsNone(out["before_hide"])
            self.assertIsNone(out["power_age"])
        d={"route":"phone","power":{"percent":88,"charge":"full"},"power_ms":0,
           "before_hide":{"percent":88,"charge":"full","seconds":10}}
        self.assertIsNone(health.view(d,True,2)["power"])
        self.assertIsNone(health.view(d,True,2)["before_hide"])

if __name__=="__main__":unittest.main()
