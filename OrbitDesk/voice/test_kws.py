"""Offline checks using fake labels and silence. No audio devices or services."""

import unittest
from unittest.mock import Mock, patch

import numpy as np

from .kws import Detector, TailEnergy


class KeywordTests(unittest.TestCase):
    def test_tail_detector_is_specific_to_repeated_endings(self):
        self.assertIsNone(Detector("你好星眸",strict=True)._tail)
        self.assertIsNone(Detector("你好星眸")._tail)
        normal=Detector("你好宝宝")
        self.assertIsInstance(normal._tail,TailEnergy)
        self.assertFalse(normal._tail.strict)
        d=Detector("你好宝宝",strict=True)
        self.assertIsInstance(d._tail,TailEnergy)
        self.assertFalse(d._tail.strict)
        self.assertFalse(d._tail.sensitive)
        self.assertTrue(normal._tail.sensitive)
        self.assertFalse(d.feed(bytes(6400)))
        self.assertEqual(len(d._tail.power),20)
        d.reset()
        self.assertEqual(len(d._tail.power),0)

    def test_tail_window_uses_levels_only_and_rejects_silence_after_a_single_syllable(self):
        probe=TailEnergy()
        word=np.ones(16000,dtype=np.float32)
        for cut in (9000,14000):
            probe.clear()
            word[:cut]=.12;word[cut:]=0
            for i in range(0,len(word),91):
                probe.add(word[i:i+91])
            self.assertEqual(probe.evidence(.8),cut>12800)
            for bad in (0,-1,1.,True,None,float("nan"),float("inf"),.01,"0.8"):
                self.assertFalse(probe.evidence(bad))
            self.assertTrue(all(type(v) is float for v in probe.power))
        probe.add(np.zeros(16000*3,dtype=np.float32))
        self.assertFalse(probe.evidence(.8))
        self.assertFalse(probe.evidence(3.5))
        self.assertLessEqual(len(probe.power),140)

    def test_default_only_vetoes_a_clear_drop_in_peak_power(self):
        regular=TailEnergy(strict=False)
        strict=TailEnergy(strict=True)
        for peak,ok in ((0,False),(.05,False),(.10,True),(.30,True)):
            word=np.full(16000,.50,dtype=np.float32)
            word[10720:]=0
            word[12480:12640]=peak
            for level in (regular,strict):
                level.clear()
                for i in range(0,len(word),257):
                    level.add(word[i:i+257])
            self.assertEqual(regular.evidence(.8),ok)
            self.assertFalse(strict.evidence(.8))
            self.assertEqual(len(regular.power),100)
            self.assertTrue(all(type(v) is float for v in regular.power))
        for bad in (0,-1,1.,True,None,float('inf'),float('nan'),.01,"0.8"):
            self.assertTrue(regular.evidence(bad))
            self.assertFalse(strict.evidence(bad))
        for level in (regular,strict):
            level.clear()
            level.add(np.zeros(16000,dtype=np.float32))
        self.assertTrue(regular.evidence(.8))
        self.assertFalse(strict.evidence(.8))

    def test_regular_requires_both_peak_and_average_to_drop(self):
        # A single sharp reference peak can make a soft but sustained
        # second syllable look silent when looking at the maximum alone.
        p=TailEnergy(strict=False)
        soft=np.full(16000,.1,dtype=np.float32)
        soft[8800:8960]=.95
        p.add(soft)
        self.assertTrue(p.evidence(.8))
        soft[11000:]=.005
        p.clear();p.add(soft)
        self.assertFalse(p.evidence(.8))
        soft[12160:12320]=.2
        p.clear();p.add(soft)
        self.assertTrue(p.evidence(.8))

    def test_repeated_ending_returns_to_noise_only_after_earlier_speech(self):
        # Weak but persistent hiss after a single syllable can exceed the
        # old relative cutoff. It cannot supply the missing repeated ending.
        for strict in (False,True):
            for gain in (.1,.5,1.):
                tail=TailEnergy(strict=strict)
                bins=np.full(120,.05)
                bins[32:67]=.15
                bins[74:82]=[.049,.052,.05,.053,.048,.05,.049,.051]
                signal=np.repeat(bins*gain,160).astype(np.float32)
                for start in range(0,len(signal),719):
                    tail.add(signal[start:start+719])
                self.assertFalse(tail.evidence(.80))
                # A soft second syllable still present at the same time.
                signal[74*160:82*160]=.08*gain
                tail.clear()
                tail.add(signal)
                self.assertTrue(tail.evidence(.80))

    def test_repeated_ending_noise_check_requires_contrast(self):
        # Do not use a lone spike or flat gain as a reference for speech.
        for strict in (False,True):
            tail=TailEnergy(strict=strict)
            signal=np.full(16000,.04,dtype=np.float32)
            signal[2600:2760]=.7
            tail.add(signal)
            self.assertTrue(tail.evidence(.8))
            # A zero-power tail after real energy is not missing timing.
            tail.clear()
            signal[:5000]=.2
            signal[5000:]=0.
            tail.add(signal)
            self.assertFalse(tail.evidence(.8))
            # Missing or corrupt timing keeps each mode's prior policy.
            self.assertIs(tail.evidence(None),not strict)

    def test_rebased_repeated_tail_at_background_after_long_quiet(self):
        for strict in (False,True):
            tail=TailEnergy(strict=strict)
            levels=np.full(432,.04,dtype=np.float32)
            levels[355:388]=.12
            tail.add(np.repeat(levels,160))
            tail.decoded=416
            # The last rebased token resolves to tick 396 after two resets.
            self.assertEqual(tail._offset(.76),104)
            self.assertFalse(tail.evidence(.76))
            tail.clear()
            self.assertEqual((len(tail.power),tail.partial,tail.count,tail.decoded),(0,0.,0,0))

    def test_default_tail_consumes_competitors_and_preserves_lookahead(self):
        d=self.fake_detector()
        d.words={"你好宝宝"}
        d._tail=TailEnergy(strict=False)
        raw=d._spotter.keyword_spotter.get_result
        for word,stamp,silent,ok in (("无关短语",.8,False,False),("你好宝宝",.8,True,False),
                ("你好宝宝",.8,False,True),("你好宝宝",None,False,True)):
            d.reset()
            d._spotter.is_ready.return_value=False
            samples=np.full(16000,750,dtype="<i2")
            if silent:samples[10880:]=0
            tone=samples.tobytes()
            d.feed(tone[:311]);d.feed(tone[311:-640])
            d._spotter.is_ready.return_value=True
            raw.return_value=Mock(keyword=word,timestamps=[] if stamp is None else [stamp])
            self.assertIs(d.feed(tone[-640:]),ok)
            self.assertEqual(len(d._tail.power),0 if ok else 100)
            self.assertEqual(d._tail.decoded,0 if ok else 32)
            self.assertEqual(d._tail.base,d._tail.decoded)
        d._spotter.get_result.assert_not_called()

    def test_only_a_rejected_target_can_report_a_weak_ending(self):
        d=self.fake_detector()
        d.words={"你好宝宝"}
        d._tail=TailEnergy(strict=False)
        notes=[]
        d.on_reject=notes.append
        for word in ("陌生短语","你好宝宝"):
            signal=np.full(16000,600,dtype="<i2")
            signal[3400:10600]=1700
            d.reset()
            d._spotter.is_ready.return_value=False
            d.feed(signal[:14400].tobytes())
            d._spotter.is_ready.return_value=True
            d._spotter.keyword_spotter.get_result.return_value=Mock(keyword=word,timestamps=[.8])
            self.assertFalse(d.feed(signal[14400:].tobytes()))
        self.assertEqual(notes,["ENDING"])

    def test_adaptive_tail_alignment_and_segmentation_on_competitor(self):
        d=self.fake_detector()
        d._tail=TailEnergy()
        d.words={"你好宝宝"}
        d._spotter.is_ready.return_value=False
        tone=(np.ones(16000,dtype="<i2")*700).tobytes()
        raw=d._spotter.keyword_spotter.get_result
        for word,stamp,ok in (("无关短语",.8,False),("你好宝宝",None,False),
                              ("你好宝宝",.8,True),("你好宝宝",.3,False)):
            d.reset()
            d._spotter.is_ready.return_value=False
            d.feed(tone[:311]);d.feed(tone[311:-640])
            d._spotter.is_ready.return_value=True
            raw.return_value=Mock(keyword=word,timestamps=[] if stamp is None else [stamp])
            self.assertIs(d.feed(tone[-640:]),ok)
            self.assertEqual(len(d._tail.power),0 if ok else 100)
        d._spotter.get_result.assert_not_called()

    def test_tail_rebases_segment_stamps_after_long_silence(self):
        # The pinned detector rebases the token clock every 5 chunks of silence.
        # Our audio stream stays continuous, including odd input boundaries.
        d=self.fake_detector()
        d._tail=TailEnergy()
        d.words={"你好宝宝"}
        tone=(np.ones(16000,dtype="<i2")*700).tobytes()
        native=d._spotter.keyword_spotter.get_result
        for lead,local,ok in ((2,1.48,True),(4,1.84,True),(10,1.48,True),(10,1.48,False)):
            d.reset()
            raw=bytes(lead*32000)+tone+tone[:4800]+bytes(14400 if lead==4 else 8000)
            if not ok:raw=raw[:(lead*32000)+28672]+bytes(len(raw)-(lead*32000)-28672)
            # Feed exactly one decoder chunk when the required frames are present.
            chunks=(len(raw)//320-16)//32
            pos=0
            for frame in range(1,chunks+1):
                end=320*(frame*32+16)
                native.return_value=Mock(keyword="你好宝宝" if frame==chunks else "",
                                         timestamps=[local] if frame==chunks else [])
                # The fake decoder only becomes ready on the final input slice.
                d._spotter.is_ready.return_value=False
                d.feed(raw[pos:end-511])
                d._spotter.is_ready.side_effect=[True,False]
                self.assertIs(d.feed(raw[end-511:end]),frame==chunks and ok)
                d._spotter.is_ready.side_effect=None
                pos=end
            if ok:self.assertEqual(len(d._tail.power),0)
            else:self.assertEqual(d._tail.base,d._tail.decoded)

    def fake_detector(self, *labels):
        d = Detector.__new__(Detector)
        d.words=frozenset(('你好咪咪','你好米米'))
        d._np = np
        d._spotter = Mock()
        d._spotter.create_stream.side_effect = Mock
        d._spotter.is_ready.return_value = True
        d._spotter.get_result.side_effect = labels
        d.reset()
        return d

    def test_competing_and_unknown_words_do_not_wake(self):
        d = self.fake_detector("你好明明", "你好秘密", "你好咪咪")
        previous = d._stream
        self.assertFalse(d.feed(bytes(640)))
        self.assertIs(previous, d._stream)
        d._spotter.reset_stream.assert_called_once_with(previous)
        self.assertFalse(d.feed(bytes(640)))
        self.assertTrue(d.feed(bytes(640)))

    def test_competitor_does_not_swallow_later_blocks(self):
        d = self.fake_detector("你好明明", "你好米米")
        self.assertTrue(d.feed(bytes(6400)))
        self.assertEqual(d._spotter.decode_stream.call_count, 2)

    def test_partial_sample_is_kept_until_reset(self):
        d = self.fake_detector("你好明明", "你好咪咪")
        self.assertFalse(d.feed(bytes(641)))
        self.assertEqual(d._carry, bytes(1))
        self.assertTrue(d.feed(bytes(1)))
        self.assertEqual(d._carry, b"")
        self.assertFalse(d.feed(bytes(1)))
        d.reset()
        self.assertEqual(d._carry, b"")

    def test_default_engine_uses_product_phrase_and_keeps_explicit_personal_aliases(self):
        with patch("sherpa_onnx.KeywordSpotter"):
            self.assertEqual(Detector().words,{"你好星眸"})
            self.assertEqual(Detector("你好咪咪").words,{"你好咪咪","你好米米"})
            self.assertEqual(Detector("你好青禾").words,{"你好青禾"})

    def test_model_silence(self):
        d = Detector()
        self.assertFalse(d.feed(b""))
        for _ in range(200):
            self.assertFalse(d.feed(bytes(640)))

    def test_sensitive_wider_beam_checks_the_vowel_rather_than_the_preceding_peak(self):
        for amplitude in (.2,.015):
            for ratio,accept in ((1.,True),(.65,True),(.3,True),(.2,False),(0,False)):
                power=TailEnergy(strict=False,sensitive=True)
                phrase=np.full(16000,amplitude,dtype=np.float32)
                phrase[12480:]*=ratio
                power.add(phrase)
                self.assertEqual(power.evidence(.8),accept)
                self.assertFalse(power.evidence(None))
                power.clear()
                self.assertEqual(len(power.power),0)

    def test_sensitive_retains_standard_hits_and_never_replays_the_companion(self):
        with patch("sherpa_onnx.KeywordSpotter"):
            trial=Detector("你好星眸",near_word="你好星空")
            base=trial._standard
            self.assertIsNone(base._standard)
            self.assertEqual(trial.words,base.words)
            self.assertIsNotNone(base._veto)
            self.assertIsNotNone(trial._veto)
            block=bytes(3200)
            trial._feed=Mock(side_effect=[True,False])
            base.feed=Mock(side_effect=[True,False,False])
            base.reset=Mock()
            self.assertTrue(trial.feed(block))
            trial._feed.assert_not_called()
            self.assertTrue(trial.feed(block))
            self.assertFalse(trial.feed(block))
            self.assertEqual(base.feed.call_count,3)
            self.assertEqual(trial._feed.call_count,2)
            self.assertGreaterEqual(base.reset.call_count,1)

    def test_sensitive_reset_drops_both_partial_samples_and_ending_histories(self):
        d=Detector("你好星星",sensitive=True)
        self.assertFalse(d.feed(bytes(1611)))
        for stream in (d,d._standard,d._standard._standard):
            self.assertTrue(stream._tail.power)
            self.assertEqual(stream._carry,bytes(1))
        d.reset()
        for stream in (d,d._standard,d._standard._standard):
            self.assertFalse(stream._tail.power)
            self.assertFalse(stream._carry)

    def test_sensitive_keeps_full_words_silent_tail_and_competitor_checks(self):
        with patch("sherpa_onnx.KeywordSpotter") as factory:
            normal=Detector("你好咪咪",strict=True)
            base=factory.call_args.kwargs
            trial=Detector("你好咪咪",near_word="你好小米")
            params=factory.call_args.kwargs
            self.assertEqual(trial.words,normal.words)
            self.assertGreater(params["max_active_paths"],base["max_active_paths"])
            self.assertEqual(params["keywords_score"],base["keywords_score"])
            self.assertEqual(params["num_trailing_blanks"],base["num_trailing_blanks"])
            self.assertLess(params["keywords_threshold"],base["keywords_threshold"])
            self.assertGreaterEqual(params["keywords_threshold"],.20)
            self.assertIsNotNone(trial._tail)
            self.assertIsNotNone(trial._veto)
            self.assertNotIn("你好咪",trial.words)
            with self.assertRaises(ValueError):Detector(sensitive=True,strict=True)
            with self.assertRaises(ValueError):Detector(sensitive="true")
        sample=Detector("你好星星",sensitive=True)
        for _ in range(8):self.assertFalse(sample.feed(bytes(16000)))

    def test_three_nested_levels_share_the_previous_two_operating_points(self):
        with patch("sherpa_onnx.KeywordSpotter") as factory:
            d=Detector("你好星眸",sensitive=True)
            self.assertEqual(factory.call_count,3)
            base,wide,loose=[c.kwargs for c in factory.call_args_list]
            self.assertEqual((base["keywords_score"],base["keywords_threshold"],base["max_active_paths"]),(1.6,.25,8))
            self.assertEqual(wide,dict(base,keywords_threshold=.215,max_active_paths=16))
            self.assertLess(loose["keywords_threshold"],wide["keywords_threshold"])
            self.assertIsNone(d._standard._standard._standard)
            with self.assertRaises(ValueError):Detector("你好星眸",strict="true")
        detector=Detector("你好星眸",near_word="你好星球",strict=True)
        self.assertFalse(detector.feed(bytes(32000)))

    def test_short_call_sign_is_limited_to_sensitive_and_has_no_one_syllable_or_manual_veto_bypass(self):
        from .kws import _phones
        with patch("sherpa_onnx.KeywordSpotter"):
            for greeting,name in (("你好","咪咪"),("你好","星眸"),("你好","小星星"),("小爱","同学"),("大","西瓜"),("小","星星")):
                d=Detector(greeting+name,sensitive=True)
                self.assertTrue(any(item.startswith(_phones(name)+" ") and item.endswith("@CALLSIGN")
                                    for item in d.extra.split("/")))
                for x in (d._standard,d._standard._standard):
                    self.assertNotIn("@CALLSIGN",x.extra or "")
            for word,near in (("你好咪咪","你好小米"),("大西瓜","大西北"),("你好明",None),("咪咪",None),("Hey Dot",None)):
                d=Detector(word,near_word=near,sensitive=True)
                self.assertNotIn("@CALLSIGN",d.extra or "")
            self.assertNotIn("@CALLSIGN",Detector("你好咪咪",strict=True).extra or "")

    def test_rejected_candidate_preserves_buffered_frames_and_segment_timing(self):
        d=self.fake_detector()
        d.words={"你好咪咪"}
        d._tail=TailEnergy(strict=False,sensitive=True)
        d._tail.add(np.ones(16000,dtype=np.float32))
        d._tail.decoded=64
        d._spotter.keyword_spotter.get_result.side_effect=[
            Mock(keyword="IGNORE1",timestamps=[.8]),
            Mock(keyword="你好咪咪",timestamps=[.16])]
        d.on_activity=Mock(side_effect=RuntimeError("unavailable display"))
        d.on_reject=Mock(side_effect=RuntimeError("unavailable note"))
        # Two already available native chunks. A failed hint must never
        # suspend the next decode or reconstruct the microphone stream.
        d._spotter.is_ready.side_effect=[True,True,False]
        self.assertTrue(d.feed(np.full(4800,30000,dtype="<i2").tobytes()))
        self.assertEqual(d._spotter.decode_stream.call_count,2)
        self.assertEqual(d._spotter.reset_stream.call_count,1)
        self.assertEqual(len(d._tail.power),0)

    def test_short_name_rejects_isolated_noise_or_missing_ticks(self):
        energy=TailEnergy(strict=False,sensitive=True)
        energy.add(np.zeros(16000,dtype=np.float32))
        self.assertFalse(energy.call_sign([.48,.6,.68,.76]))
        self.assertFalse(energy.call_sign([]))
        energy.clear()
        q=np.zeros(16000,dtype=np.float32)
        q[7200:12800]=.1
        energy.add(q)
        self.assertTrue(energy.call_sign([.48,.6,.68,.76]))
        self.assertFalse(energy.call_sign([.76]))
        self.assertFalse(energy.call_sign([.64,.68,.70,.72]))
        self.assertFalse(energy.call_sign([.48,.6,.68,float("nan")]))
        # A name can be in a sentence even without an intervening pause.
        energy.clear()
        energy.add(np.full(32000,.09,dtype=np.float32))
        self.assertTrue(energy.call_sign([1.48,1.60,1.68,1.76]))
        for word in ("咪咪","大西瓜"):
            d=Detector(word,sensitive=True)
            self.assertFalse(d.feed(bytes(32000)))


if __name__ == "__main__":
    unittest.main()
