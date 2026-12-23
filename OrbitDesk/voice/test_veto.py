"""Secondary recognition can suppress the selected near phrase, never activate."""
from collections import deque
import unittest
from unittest.mock import patch

import numpy as np
from .kws import Detector


class Input:
    def __init__(self,expected):
        self.expected=expected
        self.samples=None
        self.clock=False

    def accept_waveform(self,rate,values):
        assert rate==16000
        self.samples=values
        self.clock=True


class Recognizer:
    def __init__(self,labels,guards):
        self.rows={True:deque(guards),False:deque(labels)}
        self.streams=[]

    def create_stream(self,kw=""):
        new=Input(":1.4 " in kw or ":0.7 " in kw)
        self.streams.append((kw,new))
        return new

    def reset_stream(self,stream):
        assert not stream.clock

    def is_ready(self,stream):
        return stream.clock

    def decode_stream(self,stream):
        assert stream.clock
        stream.clock=False

    def get_result(self,stream):
        return self.rows[stream.expected].popleft()


class VetoTest(unittest.TestCase):
    def pair(self,labels,guards,near="你好星球"):
        recognizer=Recognizer(labels,guards)
        with patch("sherpa_onnx.KeywordSpotter",return_value=recognizer) as make:
            d=Detector("你好星眸",near_word=near,strict=True)
            self.assertEqual(make.call_count,1)
        return d,recognizer

    def test_no_secondary_stream_without_explicit_phrase(self):
        d,fake=self.pair(["你好星眸"],[],near=None)
        self.assertEqual(len(fake.streams),1)
        self.assertIsNone(d._veto)
        self.assertTrue(d.feed(bytes(3200)))

    def test_both_grammars_share_one_model_and_discard_inputs(self):
        for level in ({'strict':True},{},{'sensitive':True}):
            decoders=[]
            def make(**_):
                rec=Recognizer([""],[""])
                decoders.append(rec)
                return rec
            with patch("sherpa_onnx.KeywordSpotter",side_effect=make):
                d=Detector("你好星眸",near_word="你好星球",**level)
                self.assertFalse(d.feed(b"\x12\x34"*1600))
            for sp in decoders:
                self.assertEqual(len(sp.streams),2)
                first,second=(entry[0] for entry in sp.streams)
                self.assertIn(":0.1 @IGNORE0",first)
                self.assertEqual(first.replace(":0.1",":1.4"),second)
                a,b=(entry[1].samples for entry in sp.streams)
                self.assertIs(a,b)
                self.assertFalse(np.any(a))

    def test_veto_cannot_create_trigger_or_convert_primary_miss(self):
        for wrong in ("","IGNORE0","未识别"):
            d,_=self.pair([wrong],["你好星眸"])
            self.assertFalse(d.feed(bytes(3200)))
        d,_=self.pair(["你好星眸"],["IGNORE0"])
        self.assertFalse(d.feed(bytes(3200)))

    def test_only_report_a_known_competing_hit_to_the_local_test(self):
        notes=[]
        d,_=self.pair(["","IGNORE0","你好星眸","未识别","你好星眸"],["","","IGNORE0","",""])
        self.assertIsNone(d.on_reject)
        d.on_reject=notes.append
        self.assertFalse(d.feed(bytes(3200*4)))
        self.assertEqual(notes,["SIMILAR","SIMILAR"])
        self.assertTrue(d.feed(bytes(3200)))
        self.assertEqual(len(notes),2)

    def test_timing_and_reset(self):
        d,_=self.pair(["","你好星眸","你好星眸"],["IGNORE0","",""])
        self.assertFalse(d.feed(bytes(6400)))
        self.assertTrue(d.feed(bytes(3200)))
        d,_=self.pair(["","","你好星眸"],["IGNORE0","",""])
        self.assertTrue(d.feed(bytes(9600)))
        d,_=self.pair(["","你好星眸"],["IGNORE0",""])
        self.assertFalse(d.feed(bytes(3200)))
        d.reset()
        self.assertTrue(d.feed(bytes(3200)))

    def test_valid_candidate_after_guard_and_unknown_guard(self):
        for prior in ("你好星眸","其他",""):
            d,_=self.pair(["你好星眸"],[prior])
            self.assertTrue(d.feed(bytes(3200)))
        d,_=self.pair(["","你好星眸"],["IGNORE0","你好星眸"])
        self.assertTrue(d.feed(bytes(6400)))

    def test_stream_is_reset_after_blocked_candidate(self):
        d,f=self.pair(["你好星眸","你好星眸"],["IGNORE0",""])
        self.assertFalse(d.feed(bytes(3201)))
        self.assertEqual(d._carry,b"\x00")
        self.assertTrue(d.feed(bytes(3199)))
        self.assertEqual(d._carry,b"")
        self.assertFalse(any(np.any(s.samples) for _,s in f.streams if s.samples is not None))

    def test_a_guard_never_passes_through_partial_pcm_on_cancel(self):
        d,sp=self.pair(["",""],["",""])
        self.assertFalse(d.feed(bytes(3201)))
        self.assertEqual(d._carry,b"\x00")
        d.reset()
        self.assertEqual(d._carry,b"")
        self.assertFalse(d.feed(bytes(3200)))

    def test_same_pronunciation_guard_not_allowed(self):
        with self.assertRaises(ValueError):Detector("你好青禾",near_word="你好清河")


if __name__=="__main__":unittest.main()
