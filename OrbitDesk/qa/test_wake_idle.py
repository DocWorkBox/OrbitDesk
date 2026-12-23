import unittest
import numpy as np
from OrbitDesk.qa import wake_idle as lab


class Dummy:
    def __init__(self):
        self.flags=iter([True,False,True,False])
        self.blocks=[]
        self.resets=0
    def reset(self):self.resets+=1
    def feed(self,buf):self.blocks.append(buf);return next(self.flags)


class SyntheticIdle(unittest.TestCase):
    def test_signal_only_has_a_bounded_plan(self):
        cfg=list(lab.plan())
        self.assertEqual(len(cfg),12)
        self.assertEqual(len(set((p['word'],p['strict'],p['noise']) for p in cfg)),12)
        self.assertEqual(len(list(lab.plan(True))),2)
        self.assertEqual(set(j['word'] for j in cfg),{0,1})
        self.assertTrue(all(set(c)=={'word','strict','noise','sid','seed'} for c in cfg))
        self.assertEqual((lab.IDLE-lab.WARM)%32,0)

    def test_idle_mistake_and_speech_hits_are_distinct(self):
        detector=Dummy()
        with self.assertRaises(ValueError):lab.trial(detector,np.zeros(3),1,0,3)
        wave=np.ones(lab.B*2)*.2
        ans=lab.trial(detector,wave,2,0,3)
        self.assertEqual(ans,dict(false=1,marks=[100],blocks=4))
        self.assertEqual(detector.resets,2)
        self.assertEqual(detector.blocks[:2],[bytes(3200)]*2)
        self.assertNotEqual(detector.blocks[2],bytes(3200))

    def test_reproducible_channel_and_block_size(self):
        for profile in (0,1,2):
            a=lab.block(None,-1000,profile,926)
            b=lab.block(None,-1000,profile,926)
            self.assertEqual(a,b)
            self.assertEqual(len(a),3200)
            self.assertEqual(a==bytes(3200),profile==0)
        self.assertNotEqual(lab.block(None,-1,1,99),lab.block(None,-1,2,99))

    def test_no_audio_after_the_boundary(self):
        for before in (None,True,-1,17999,18001):
            with self.subTest(before=before),self.assertRaises(ValueError):
                lab.trial(Dummy(),np.zeros(lab.B),before,1,71)
        d=Dummy()
        with self.assertRaises(StopIteration):lab.trial(d,np.zeros(5*lab.B),1,1,3)
        self.assertEqual(d.resets,2)

    def test_model_not_started_for_unknown_invocation(self):
        with self.assertRaises(ValueError):list(lab.plan('yes'))
        for kind in (-1,False,'speech',3):
            with self.assertRaises(ValueError):lab.trial(Dummy(),np.zeros(lab.B),1,kind,71)
