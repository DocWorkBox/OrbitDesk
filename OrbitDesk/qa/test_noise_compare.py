"""Paired repeated-ending checks. No speech generator or hardware in this suite."""
import unittest

import numpy as np

from OrbitDesk.qa import noise_compare as nc
from OrbitDesk.qa import repeat_compare as rc
from OrbitDesk.qa import wake_compare as wc


class NoiseCheck(unittest.TestCase):
    def test_new_voices_and_validated_inputs(self):
        self.assertEqual(len(nc.VOICES),len(set(nc.VOICES)))
        self.assertFalse(set(nc.VOICES).intersection(wc.VOICES+wc.CHECK_VOICES+rc.VOICES))
        for opt in (dict(words=()),dict(count=True),dict(count=0),dict(count=43),
                    dict(words=("你好星眸",)),dict(words=["你好宝宝"]),
                    dict(words=("你好宝宝","你好宝宝"))):
            with self.assertRaises(ValueError):
                nc.compare(**opt)
        for w in nc.WORDS:
            self.assertEqual(w[-1],w[-2])
            p=nc.utterances(w)
            self.assertEqual(p["short"],p["wake"][:-1])
            self.assertEqual(p["connected"],w+"今天星期几")
            self.assertEqual(p["cut"],w[:-1])

    def test_matched_channel_inputs_rerun(self):
        clip=np.sin(np.arange(16000)*.1)*.2
        original=clip.copy()
        rounds=[list(nc.signals(clip,7,lambda x:x.copy())) for _ in range(2)]
        self.assertEqual(len(rounds[0]),3)
        for a,b in zip(*rounds):
            self.assertEqual(a.dtype,np.dtype("<i2"))
            self.assertTrue(np.array_equal(a,b))
            self.assertTrue(np.any(a))
            self.assertGreater(len(a),len(clip)+16000)
        self.assertFalse(np.array_equal(rounds[0][0],rounds[0][1]))
        self.assertFalse(np.array_equal(rounds[0][1],rounds[0][2]))
        self.assertTrue(np.array_equal(clip,original))

    def test_counter_keeps_timing_and_exposes_losses(self):
        row=[0]*5
        nc.add(row,[0,0,0,0])
        nc.add(row,[100,100,200,0])
        nc.add(row,[200,0,0,0])
        self.assertEqual(row,[3,2,1,1,0])
        for bad in ([0,300,0,0],[100,200,0,0],[0,0,0,300],[0,0,300,400]):
            with self.assertRaises(AssertionError):nc.add(row,bad)

    def test_comparison_toggles_only_the_new_veto(self):
        models=nc.detectors("你好宝宝")
        signal=np.full(16000,.05,dtype=np.float32)
        signal[3500:10000]=.12
        # Standard accepts both the original decoder and a wider beam.
        # Strict is the original decoder alone. Exercise the veto in each.
        for m,ok,expected in zip(models,[True,False,True,False],
                                 [[True,False],[True,False],[False],[False]]):
            paths=list(nc.decoder_paths(m))
            self.assertEqual([p._tail.sensitive for p in paths],expected)
            for path in paths:
                self.assertFalse(path._tail.strict)
                self.assertFalse(path._relaxed)
                path._tail.add(signal)
                self.assertIs(path._tail.evidence(.8),ok)
            m.reset()
            self.assertFalse(m.feed(bytes(6400)))


if __name__=="__main__":unittest.main()
