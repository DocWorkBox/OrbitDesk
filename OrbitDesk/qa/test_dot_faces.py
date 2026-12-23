"""The three offline call fixtures must agree with the deployed face mapping."""
from unittest import TestCase
from unittest.mock import Mock,patch
from . import session
from OrbitDesk.band import VERSION as BUNDLED_BUILD


CALL=["waiting","thinking","working","thinking","done"]
STOP=["waiting","thinking","working","done"]


class FaceTraceTest(TestCase):
    def test_answer_and_normal_finish(self):
        trace=['idle',*CALL,'idle']
        feed=Mock()
        session.verify_turns(feed,trace,1)
        feed.current.assert_not_called()

    def test_standby_can_resume_before_smile_expires(self):
        feed=Mock()
        feed.current.side_effect=[("done",0),("idle",0)]
        trace=['idle',*CALL]
        with patch.object(session.time,"sleep") as pause:
            session.verify_turns(feed,trace,1)
        pause.assert_called_once()
        self.assertEqual(trace[-2:],['done','idle'])

    def test_first_sample_is_not_a_transition(self):
        self.assertEqual(session.watch_updates(('idle',*CALL,'idle')),(*CALL,'idle'))
        with self.assertRaises(AssertionError):
            session.watch_updates(('waiting',*CALL,'idle'))

    def test_three_wakes_both_sides_of_expiry(self):
        trace=['idle',*CALL,*CALL,'idle',*CALL,'idle']
        session.verify_turns(Mock(),trace,3)

    def test_button_hangup_while_speaking(self):
        session.verify_turns(Mock(),['idle',*STOP,*STOP,'idle'],2,stopped=True)

    def test_reject_obsolete_or_out_of_order_trace(self):
        for invalid in [
                ['working','idle','thinking','waiting','done','idle'],
                ['idle','waiting','working','done','idle'],
                ['idle','waiting','thinking','done','working','idle'],
                ['idle',*CALL,'interrupted','idle'],
                ['idle',*CALL,'idle','idle'],
                ['idle','waiting','waiting','thinking','working','thinking','done','idle']]:
            with self.subTest(invalid=invalid),self.assertRaises(AssertionError):
                session.verify_turns(Mock(),invalid,1)

    def test_normal_stop_cannot_be_used_as_key_stop(self):
        with self.assertRaises(AssertionError):
            session.verify_turns(Mock(),['idle',*CALL,'idle'],1,stopped=True)

    def test_smile_does_not_cover_a_fault(self):
        feed=Mock()
        feed.current.return_value=('interrupted',0)
        with self.assertRaises(AssertionError):
            session.verify_turns(feed,['idle',*CALL],1)

    def test_direct_windows_receipts_without_the_phone_toolchain(self):
        for trace in (['idle',*CALL,'idle'],
                      ['idle','waiting','thinking','working','interrupted'],
                      ['idle','interrupted']):
            with self.subTest(trace=trace):
                receipts=session.replay_v1(trace)
                self.assertEqual([r["state"] for r in receipts],trace)
                self.assertEqual({r['build'] for r in receipts},{BUNDLED_BUILD})
                self.assertEqual({r['light'] for r in receipts},{'held'})
                steps=[r['frames'] for r in receipts]
                self.assertEqual(steps,sorted(set(steps)))
