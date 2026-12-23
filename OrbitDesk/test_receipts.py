import unittest
from OrbitDesk import receipts as r


class Receipts(unittest.TestCase):
    def setUp(self):
        self.now=1735689600.
        self.j=r.Journal(now=lambda:self.now)

    def test_exact_id_and_face_required(self):
        j=self.j
        a=j.received("thinking","preview")
        b=j.received("thinking","preview")
        self.assertNotEqual(a,b)
        self.assertTrue(r.valid(a))
        self.assertFalse(j.confirm(a,"thinking"))
        self.assertTrue(j.served(a))
        self.assertIsNone(j.command(a)["sent_at"])
        self.assertTrue(j.sent(b,"thinking"))
        self.assertFalse(j.confirm(a,"thinking"))
        self.assertFalse(j.confirm(b,"done"))
        self.assertTrue(j.confirm(b,"thinking"))
        old=j.command(b)
        self.now+=2
        self.assertFalse(j.confirm(b,"thinking"))
        self.assertFalse(j.sent(b,"thinking"))
        self.assertEqual(j.command(b),old)
        self.assertEqual(j.command(a)["stage"],"bridge_received")
        self.assertEqual(j.command()["stage"],"device_confirmed")
        self.assertIsNone(j.command()["displayed_face"])
        self.assertFalse(j.command()["screen_verified"])

    def test_bounded_and_invalid(self):
        j=self.j
        a=j.received("done","work")
        self.assertIsNone(j.received("private","work"))
        self.assertIsNone(j.received("working","private"))
        self.assertIsNone(j.received("working","work","PRIVATE"))
        self.assertIsNone(j.received("working","work",a))
        self.assertFalse(j.sent(a,"working"))
        self.assertTrue(j.sent(a,"done"))
        self.assertFalse(j.confirm("unknown","done"))
        self.assertEqual(j.command()["stage"],"sent_to_band")
        for i in range(100):j.received("working","work")
        self.assertIsNone(j.command(a))
        self.assertLessEqual(len(j.recent()),64)
        last=j.command()
        last["face"]="private"
        self.assertEqual(j.command()["face"],"working")
        self.assertEqual(j.route("/commands/latest")[1]["command"],j.command())
        self.assertEqual(j.route("/commands/"+a)[0],404)
        self.assertFalse(j.route("/commands?extra=1"))
        self.assertIsNone(j.route("/events/latest")[1]["event"])

    def test_gesture(self):
        j=self.j
        at=int(self.now*1000)-520
        self.assertIsNone(j.gesture("carry",at,"done",1))
        self.assertIsNone(j.gesture("tap",at,"PRIVATE",2))
        self.assertIsNone(j.gesture("shake",None,"done",2))
        ev=j.gesture("shake",at,"done",1)
        self.assertTrue(r.valid(ev))
        self.assertIsNone(j.gesture("shake",at,"done",1))
        row=j.route("/events/latest")[1]["event"]
        self.assertEqual((row["id"],row["action"],row["occurred_at"]),(ev,"shake","2024-12-31T23:59:59.480Z"))
        self.now+=2
        tap=j.gesture("tap",at+2200,"waiting",2)
        self.assertNotEqual(tap,ev)
        self.assertEqual(j.route("/events/latest")[1]["event"]["action"],"tap")
        self.assertIsNone(j.command())
