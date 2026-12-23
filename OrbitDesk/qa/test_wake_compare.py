"""Local detector construction only, no microphone or user data."""
import unittest
from OrbitDesk.qa import wake_compare as wc


class Compare(unittest.TestCase):
    def test_independent_voices_and_fixed_controls(self):
        self.assertFalse(set(wc.VOICES).intersection(wc.CHECK_VOICES))
        self.assertEqual(len(set(wc.CHECK_VOICES)),24)
        for key,value in (("count",25),("count",0),("count",True),("strict","yes"),("close",False)):
            with self.assertRaises(ValueError):wc.compare(**{key:value})

    def test_near_evaluation_has_an_explicit_competitor(self):
        from OrbitDesk.qa import tail_compare as tc
        with self.assertRaises(ValueError):tc.compare(guard="true")
        with self.assertRaises(ValueError):tc.compare(guard=True,controls=(*tc.NEIGHBOURS[:3],tc.BASE,tc.NEIGHBOURS[4]))
        with self.assertRaises(ValueError):tc.compare(guard=True,controls=(*tc.NEIGHBOURS[:3],"别",tc.NEIGHBOURS[4]))
        engines,columns=tc.comparison(tc.BASE,tc.NEIGHBOURS[3],True)
        self.assertEqual(columns,["clips","normal","normal_guard","strict","strict_guard"])
        for i,engine in enumerate(engines):
            paths=list(tc.decoder_paths(engine))
            self.assertEqual([p._tail.sensitive for p in paths],[True,False] if i<2 else [False])
            for path in paths:
                self.assertEqual(path._veto is not None,i%2==1)
                self.assertFalse(path._tail.strict)
                self.assertFalse(path._relaxed)

    def test_normal_and_strict_repeated_endings_get_separate_baselines(self):
        from OrbitDesk.qa import tail_compare as tc
        engines,labels=tc.comparison(tc.BASE,tc.NEIGHBOURS[3],False)
        self.assertEqual(labels,["clips","normal_score","normal_tail","strict_score","strict_tail"])
        for i,engine in enumerate(engines):
            paths=list(tc.decoder_paths(engine))
            self.assertEqual(len(paths),2 if i<2 else 1)
            if i%2:
                self.assertEqual([p._tail.sensitive for p in paths],[True,False] if i<2 else [False])
                self.assertTrue(all(not p._tail.strict for p in paths))
            else:
                self.assertTrue(all(p._tail is None for p in paths))

    def test_repeated_word_benchmark_is_fixed_and_reports_counts_only(self):
        from OrbitDesk.qa import repeat_compare as rc
        from OrbitDesk.voice.kws import supported
        self.assertEqual((len(rc.WORDS),len(rc.VOICES)),(8,26))
        self.assertTrue(all(supported(w) and w[-1]==w[-2] for w in rc.WORDS))
        total=0
        for word in rc.WORDS:
            cases=dict(rc.phrases(word))
            self.assertEqual(cases["wake"].replace("，",""),word)
            self.assertEqual(cases["partial"],cases["wake"][:-1])
            self.assertEqual(cases["continuation"],cases["partial"]+"你好")
            total+=len(cases)*len(rc.VOICES)*2
        self.assertEqual(total,2080)
        stats={}
        rc.add(stats,"wake",[0,0,0])
        rc.add(stats,"wake",[1600,1600,3200])
        rc.add(stats,"wake",[3200,0,0])
        self.assertEqual(stats,{"wake":[3,2,1,1]})
        for bad in ([0,1600,0],[3200,1600,0],[3200,4800,0]):
            with self.assertRaises(AssertionError):rc.add(stats,"wake",bad)
        for args in ({"quick":1},{"strict":None}):
            with self.assertRaises(ValueError):rc.compare(**args)

    def test_tail_inputs_are_fixed_and_reproducible(self):
        from OrbitDesk.qa import tail_compare as tc
        groups=tc.voice_groups()
        self.assertEqual(list(map(len,groups)),[20,24,20])
        self.assertEqual(len(set().union(*groups)),64)
        self.assertEqual(sum(len(g)*len(tc.phrases(i))*2 for i,g in enumerate(groups)),1248)
        self.assertEqual(tc.phrases(2)["partial"],"你好，宝")
        for key,value in (("count",0),("count",True),("count",25),("word","测试测试"),
                          ("word","你好A A"),("hold",None),("word",False)):
            with self.assertRaises(ValueError):tc.compare(**{key:value})
        self.assertEqual(tc.phrases(1)["wake"],"你好，宝宝")
        self.assertEqual(len(tc.phrases(1)),6)
        self.assertNotIn("宝宝",tc.phrases(0)["near"])

if __name__=="__main__":unittest.main()
