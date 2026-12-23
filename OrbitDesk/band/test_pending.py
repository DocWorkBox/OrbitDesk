"""A delayed Vela brightness callback is a phase counter, not a permanent lock."""
from unittest import TestCase
from OrbitDesk.band import health, link, power, recovery
from OrbitDesk.band.test_health import ack
from OrbitDesk.checkfaces import Cycle


def items():
    return [
        ack(seq=10,ms=0,frames=1,ok=1),
        ack(seq=11,ms=3000,frames=4,ok=2),
        ack(seq=12,ms=5000,frames=8,ok=2,pending=1,light="pending",event="light"),
        ack(seq=13,ms=5150,frames=9,ok=3,pending=1,event="light"),
        ack(seq=14,ms=6050,frames=15,ok=3,pending=1),
        ack(seq=15,ms=8160,frames=16,ok=4,pending=1),
        ack(seq=16,ms=11000,frames=22,ok=5,pending=1),
        ack(seq=17,ms=11500,frames=23,ok=5,pending=1,event="hide",reason=1)]


class MissedTests(TestCase):
    def test_cut_the_old_run_and_require_positive_counters_before_new_run(self):
        t=health.Tracker()
        d={}
        for i,row in enumerate(items()):
            t.note_ms(d,row,row["ms"]+500)
            status=health.view(d,True,row["ms"]/1000+.5)
            self.assertEqual(status["advancing"],i in (1,6),i)
            self.assertEqual(status["frame_run_sec"],{1:3,6:2}.get(i))
        self.assertEqual(status["longest_run_sec"],3)
        self.assertEqual(status["hides"],1)

    def test_without_a_new_success_and_new_frames_only_the_confirmed_phase_is_trusted(self):
        for wrong in ({"seq":18},{"ok":3},{"frames":15,"ms":27000},{"pending":2},{"ok":2},
                      {"fail":1},{"light":"failed"},{"frames":8},{"phase":3},{"gap":100},{"v":9},
                      {"v":8,"build":11},{"ms":6000},{"ok":5,"event":"exit","reason":3}):
            trail=items()
            trail[5].update(wrong)
            cases=[]
            p=recovery.Recovery(lambda e,**kw:cases.append(e))
            for row in trail[:6]:
                p.observe(row,row["ms"]/1000)
            # A hide with a stale or altered history may not schedule anything.
            hidden=dict(trail[5],event="hide",seq=trail[5]["seq"]+1,reason=1)
            p.observe(hidden,trail[5]["ms"]/1000+.1)
            self.assertNotIn("recovery_wait",cases,wrong)

    def test_only_fresh_positive_growth_can_restore_the_existing_hide_policy(self):
        for steps in (False,True):
            updates=[]
            policy=recovery.Recovery(lambda tag,**_:updates.append(tag))
            trail=items()
            if steps:
                trail[-1:]=[dict(trail[-2],event="light",light="failed",ms=11032,fail=1,seq=17),
                            dict(trail[-2],event="hide",reason=1,light="failed",ms=11079,fail=1,seq=18)]
            for row in trail:
                self.assertIsNone(policy.observe(row,10+row["ms"]/1000))
            self.assertEqual(updates,["recovery_wait"])
            last=10+trail[-1]["ms"]/1000
            self.assertFalse(policy.reserve(last+14))
            self.assertTrue(policy.reserve(last+15.1))
            self.assertFalse(policy.reserve(last+15.2))

    def test_later_proof_expires_on_stagnant_positive_counters(self):
        queued=[]
        p=recovery.Recovery(lambda e,**kw:queued.append(e))
        for row in items()[:6]:p.observe(row,row["ms"]/1000)
        last=items()[5]
        for i in range(1,4):
            p.observe(dict(last,seq=last["seq"]+i,ms=last["ms"]+8000*i),8.16+8*i)
        p.observe(dict(last,seq=last["seq"]+4,ms=last["ms"]+24100,event="hide",reason=1),32.26)
        self.assertNotIn("recovery_wait",queued)

    def test_missed_counter_cannot_be_overlooked_on_a_hide(self):
        for diff in (dict(pending=1),dict(ok=0),dict(light="failed"),dict(v=9),
                     dict(gap=5000),dict(light="pending"),dict(fail=1),dict(event="exit",reason=3)):
            queued=[]
            policy=recovery.Recovery(lambda tag,**_:queued.append(tag))
            prev=items()[1]
            hidden=dict(prev,event="hide",reason=1,seq=prev["seq"]+1)
            hidden.update(diff)
            policy.observe(prev,5)
            policy.observe(hidden,5.1)
            self.assertNotIn("recovery_wait",queued,diff)
            self.assertFalse(policy.reserve(20.2))

    def test_power_poll_and_the_six_faces_accept_later_proof_but_not_a_changed_counter(self):
        cycle=Cycle(lambda row:None)
        p=power.Poll()
        policy=recovery.Recovery(lambda name,**_:None)
        trail=items()
        for i,row in enumerate(trail[:6]):
            t=100+row["ms"]/1000
            cycle.observe(row,t)
            policy.observe(row,t)
            if i>=2:self.assertEqual(p.due(row,t,guard=policy),i==5)
        cmd={"check":"start","at":t}
        name=cycle.select("idle",cmd,t)
        self.assertNotEqual(name,"idle")
        cycle.sent(name,t)
        cycle.observe(dict(trail[6],state=name),111)
        self.assertEqual(cycle.count,1)
        cycle.observe(dict(trail[6],seq=17,pending=2,frames=23),111.5)
        self.assertFalse(cycle.active)
