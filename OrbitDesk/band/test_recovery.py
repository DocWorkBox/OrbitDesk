"""No OS or device calls. Simulated clock, input pipe and authenticated session."""
from __future__ import annotations
from collections import deque
import threading
import unittest
from unittest.mock import Mock, patch

from . import BandError
from . import link
from .recovery import Recovery


def sample(event="beat", seq=50, phase=1, frames=400, ms=100000, **other):
    return dict(event=event, seq=seq, phase=phase, frames=frames, ms=ms,
                **dict({"ok": 19, "light": "held", "pending": 0, "reason": 0}, **other))


def hide(**opts):
    return sample(**dict({"event": "hide", "seq": 51, "reason": 1, "ms": 100210}, **opts))


class RecoveryPolicy(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.r = Recovery(lambda role, **other: self.events.append((role, other)))

    def prime(self):
        self.assertIsNone(self.r.observe(sample(), 0))
        self.assertIsNone(self.r.observe(hide(), 1))
        self.assertEqual(self.events[-1][0], "recovery_wait")

    def symptom(self, change=None, gap=0.015):
        seq = [
            dict(seq=2798,ms=11047825,event="beat",light="held",fail=0,reason=0),
            dict(seq=2799,ms=11047910,event="light",light="failed",fail=1,reason=0),
            dict(seq=2800,ms=11047925,event="hide",light="failed",fail=1,reason=1)]
        if change:
            seq[change[0]].update(change[1])
        for i,t in enumerate([0,0.085,0.085+gap]):
            opts=dict(v=8,ok=4382,phase=1,frames=60227,pending=0,gap=0)
            opts.update(seq[i])
            self.r.observe(sample(**opts), t)

    def test_lamp_failed_immediately_before_hide(self):
        self.symptom()
        self.assertFalse(self.r.reserve(15.09))
        self.assertTrue(self.r.reserve(15.11))
        self.assertFalse(self.r.reserve(15.15))

    def test_failed_light_is_not_a_healthy_foreground_or_standalone_trigger(self):
        for index,field,value in [
            (0,"light","failed"),(0,"reason",3),(0,"pending",1),(0,"seq",2796),
            (1,"event","state"),(1,"light","unsupported"),(1,"ms",11046110),
            (1,"fail",2),(1,"frames",60500),(1,"ok",4383),(1,"v",9),
            (2,"event","exit"),(2,"reason",3),(2,"seq",2801),(2,"light","held"),
            (2,"phase",2),(2,"ms",11050225),(2,"frames",60228),(2,"pending",1),
            (2,"gap",1),(2,"fail",0)]:
            with self.subTest(index=index,field=field):
                self.setUp()
                self.symptom((index,{field:value}))
                self.assertFalse(self.r.reserve(15.15))
        self.setUp()
        self.symptom(gap=1.1)
        self.assertFalse(self.r.reserve(16.5))
        self.setUp()
        self.symptom()
        self.r.observe(sample("exit",seq=2801,reason=3),2)
        self.assertFalse(self.r.reserve(15.5))

    def test_wait_then_only_one_attempt(self):
        self.prime()
        self.assertFalse(self.r.reserve(15.99))
        self.assertTrue(self.r.reserve(16))
        self.assertFalse(self.r.reserve(16.01))
        self.assertFalse(self.r.reserve(16 + 900))
        self.assertEqual(self.r.expired(76), "no_new_frames")
        self.assertEqual(self.events[-1][0], "recovery_failed")

    def test_automatic_resume_or_user_exit_before_deadline(self):
        for row in (sample("resume", 52, 2), sample("light", 52), sample("exit", 52, reason=3)):
            self.prime()
            self.r.observe(row, 15.99)
            self.assertFalse(self.r.reserve(16))
            self.assertEqual(self.events[-1][0], "recovery_cancelled")

    def test_no_prior_no_bad_hide_no_stale(self):
        self.assertEqual(self.r.observe(hide(), 1), "hide")
        for row in (hide(seq=55), hide(phase=2), hide(reason=2), hide(ms=70), hide(frames=11)):
            self.r.observe(sample(), 11)
            self.assertEqual(self.r.observe(row, 12), "hide")
            self.assertFalse(self.r.reserve(28))
        self.r.observe(sample(), 50)
        self.assertEqual(self.r.observe(hide(), 71), "hide")
        self.assertFalse(self.r.reserve(87))

    def test_unlock_after_long_sleep_does_not_reopen(self):
        self.prime()
        self.assertEqual(self.r.expired(25), "stale")
        self.assertFalse(self.r.reserve(25))

    def test_only_healthy_timely_restarted_frames_are_proof(self):
        self.prime()
        self.r.reserve(16)
        self.r.observe(sample(seq=52, ms=101000, frames=410), 17)
        self.r.observe(sample(seq=53, ms=102000, frames=420), 18)
        self.r.observe(sample(seq=1, ms=100, frames=1), 19)
        self.r.observe(sample(seq=2, ms=200, frames=1), 20)
        self.assertNotIn("recovered", [event for event, _ in self.events])
        self.r.observe(sample(seq=3, ms=300, frames=3), 21)
        self.assertEqual(self.events[-1], ("recovered", {"screen_verified": False}))
        self.assertEqual(self.r.observe(hide(seq=4, ms=350, frames=4), 22), "cooldown")
        self.assertFalse(self.r.reserve(40))

    def test_busy_or_disconnect_cancels(self):
        self.prime()
        self.r.failed("disconnected")
        self.assertFalse(self.r.reserve(17))
        self.assertEqual(self.events[-1][0], "recovery_cancelled")

    def test_recovery_needs_a_timely_pair_without_skips_on_both_clocks(self):
        for when,seq,ms in [(20,4,2100),(38,3,2100),(20,3,26000),(20,3,950),(16,3,2100)]:
            self.setUp()
            self.prime()
            self.r.reserve(16)
            self.r.observe(sample(seq=2,frames=5,ms=1000),17)
            self.r.observe(sample(seq=seq,frames=9,ms=ms),when)
            self.assertNotIn("recovered",[e for e,_ in self.events])


class LinkRecovery(unittest.TestCase):
    def simulate(self, events, *, fail=False):
        ready = threading.Event()
        class Input:
            def readline(self, limit):
                ready.wait(1)
                return b""
        s = Mock()
        s.decoder.buffer = bytearray()
        s.open_pet.return_value = b"test"
        if fail:
            s.launch_installed.side_effect = OSError("offline")
        output = []
        clock = Mock()
        now = [0]
        clock.monotonic.side_effect = lambda: now[0]
        queue = deque(events)

        def poll(*args):
            now[0], record = queue.popleft()
            if isinstance(record, Exception):
                raise record
            return "ack", record

        try:
            with patch.object(link, "time", clock), patch.object(link, "_inbound", side_effect=poll):
                callback = link.make_link("working", Input(), output.append)
                try:
                    result = callback(s)
                except (OSError, BandError):
                    result = {"reason": "exception"}
        finally:
            ready.set()
        return result["reason"], [e["event"] for e in output], s.launch_installed.call_count

    def test_only_one_then_real_receipts(self):
        reason, events, count = self.simulate([
            (.05, sample()), (.40, hide()), (15, TimeoutError()), (15.5, TimeoutError()),
            (17, sample(seq=2, frames=6, ms=1050)), (22, sample(seq=3, frames=24, ms=6000)),
            (26, sample("exit", 4, reason=3))])
        self.assertEqual(reason, "exit")
        self.assertEqual(count, 1)
        self.assertIn("recovered", events)

    def test_no_blind_reopen(self):
        for signal in (OSError("lost"), sample("exit", seq=52, reason=3),
                       sample("resume", seq=52, phase=2)):
            _, events, count = self.simulate([
                (.05, sample()), (.40, hide()), (15.4, signal),
                (17, TimeoutError()), (23, sample("exit", seq=53, reason=3))])
            self.assertEqual(count, 0)
            self.assertIn("recovery_cancelled", events)

    def test_failure_disarms_link(self):
        reason, events, count = self.simulate([
            (.05, sample()), (.40, hide()), (15.5, TimeoutError())], fail=True)
        self.assertEqual(reason, "exception")
        self.assertEqual(count, 1)
        self.assertIn("recovery_failed", events)

    def test_missing_receipt_disarms_link(self):
        reason, events, count = self.simulate([
            (.05, sample()), (.4, hide()), (15.5, TimeoutError()), (37, TimeoutError())])
        self.assertEqual(reason, "exception")
        self.assertEqual(count, 1)
        self.assertIn("recovery_failed", events)


if __name__ == "__main__":
    unittest.main()
