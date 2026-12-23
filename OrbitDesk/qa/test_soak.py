"""Deterministic checks of the soak driver. No real radio, microphone or account."""
import unittest
from unittest.mock import patch
from . import soak


class SoakContract(unittest.TestCase):
    def test_bad_archive_is_never_evaluated(self):
        with patch.object(soak.subprocess,"run") as node:
            for version in (8,11,12,13,14,15,16,17,18,19,False,None,335):
                with self.assertRaises(ValueError):soak.evaluate(version,b'invalid')
            node.assert_not_called()

    def test_replay_is_not_a_remote_control(self):
        bad=[{},{"v":8,"event":"hide","reason":1},{"v":8,"event":"light","state":"name"}]
        for r in bad:
            with self.assertRaises(ValueError):soak.parse(r)

    def test_explicit_exit_or_missing_clock_never_proves_a_restart(self):
        with self.assertRaises(ValueError):soak.join(None,[])
        with self.assertRaises(ValueError):soak.join([{}],[])
        with self.assertRaises(ValueError):soak.join([{"event":"exit"}]*3,[{}])

    def test_duration_and_evidence(self):
        # One full run goes through the source release and packaged scripts.
        for build in (13,14,15,16,17,18,19):
            data=soak.current(build)
            result=soak.evaluate(build,data)
            self.assertEqual(result['elapsed_ms'],86400000)
            self.assertEqual(result['interruption_ms'],15)
            self.assertEqual(result['status'],'verified_replay')
            self.assertTrue(result['back_exit'])
            self.assertTrue(result['app_exit'])
            self.assertEqual(result['face_count'],6)
            self.assertEqual(result['timer_leak'],0)
            self.assertEqual(result['lamp_failures_observed'],1)
            self.assertFalse(result['screen_observed'])
            self.assertTrue(result['timed_release'] and result['app_exit'])
            self.assertTrue(result['recovered_after_timeout'])
            self.assertEqual(result['timeout_count'],1)
            self.assertGreaterEqual(result['holds_after_timeout'],3)
            self.assertTrue(0<result['new_run_sec']<6)
            self.assertEqual(result["refresh_waits"]["settle_ms"],24)
            self.assertEqual(result["refresh_waits"]["count"],1)
            self.assertTrue(0<result["refresh_waits"]["next_ms"]<2000)
            self.assertEqual(result["wait_reopens"],0)
            self.assertEqual(result["wait_timeouts"],0)


if __name__=="__main__":unittest.main()
