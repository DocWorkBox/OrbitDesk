"""No microphone, network or service. Exercise the shipped bilingual model."""
import unittest
import json
from types import SimpleNamespace
from unittest.mock import patch, Mock
from . import kws,station as s,web


class Phrases(unittest.TestCase):
    def test_english_and_mixed_words_keep_boundaries(self):
        for value in ("Hey Mimi","hello DOT","你好 Dot","你好Dot","Hello 星眸","Hey GPT","Hey Codex","Mimi","Hello Alice","小星小星","咪咪","大西瓜"):
            self.assertTrue(kws.supported(value),value)
        self.assertEqual(kws._phones("Hi Mimi"),"HH AY1 M IY1 M IY0")
        self.assertEqual(kws._phones("Hello Dot"),"HH AH0 L OW1 D AA1 T")
        self.assertEqual(kws._phones("你好Dot"),kws._phones("你好 Dot"))
        self.assertFalse(kws.supported_near("Hey Mimi","HEY MIMI"))
        self.assertTrue(kws.supported_near("Hello Dot","Hello Duck"))
        self.assertFalse(kws.supported_near("Hey Dot","Hay Dot"))

    def test_never_accept_model_syntax_or_broken_phrases(self):
        for value in (None,1,True,"","I","A","Dot","Hi","短","AAAAQQZZYY","Hello @Mimi","hey/Mimi",
                      "Hey:3 Mimi","Hello\nMimi","Hey Mimi "," Hey Mimi","Hello  Mimi","hello\tDot","🙂Mimi",
                      "Hey "+("Dot "*9).strip(),"Hey0000","Hello 天上的星星亮晶晶你好","hello\x00Mimi"):
            self.assertFalse(kws.supported(value),value)

    def test_english_lookalikes_never_enter_the_trigger_set(self):
        for phrase,similar in (("Hey Mimi","Hey Minnie"),("Hello Dot","Hello Duck")):
            d=kws.Detector(phrase,sensitive=True)
            self.assertIn(kws._phones(similar)+" :0.1 @IGNORE1",d.extra)
            self.assertEqual(d.words,frozenset(("WAKE",)))
            d=kws.Detector(phrase,near_word=similar)
            self.assertEqual(d.extra.count(kws._phones(similar)),1)

    def test_real_models_and_labels(self):
        for value,near in [("Hello Dot",None),("Hey Mimi","Hey Minnie"),("你好 Dot","你好猫猫"),("你好星眸",None)]:
            d=kws.Detector(value,near)
            if value!="你好星眸":
                self.assertIn("@WAKE",d.extra)
                self.assertNotIn(value,d.extra)
                self.assertEqual(d.words,frozenset(("WAKE",)))
            self.assertFalse(d.feed(bytes(64000)))
            d.reset()

    def test_atomic_swap_at_an_audio_boundary(self):
        class Fake:
            def __init__(self,word,**kw):
                self.word=word
                self.on_activity=None
                self.count=0
            def feed(self,block):
                self.count+=1
                return True
            def reset(self):
                self.count=0
        opts=dict(keyword="你好星眸",key="call",autostart=False)
        with patch.object(kws,"Detector",Fake):
            slot=s.WakeSlot(opts)
            old=slot.generation()
            marker=Mock()
            slot.on_activity=marker
            self.assertTrue(slot.accept(b"one",old))
            new=dict(opts,keyword="Hey Mimi")
            self.assertTrue(s.refresh_wake(slot,opts,new))
            self.assertEqual(opts,new)
            live=slot.generation()
            self.assertIsNot(old,live)
            self.assertIsNone(old.on_activity)
            self.assertIs(live.on_activity,marker)
            self.assertFalse(slot.accept(b"stale",old))
            self.assertEqual(live.count,0)
            self.assertTrue(slot.accept(b"new",live))
            for changes in (dict(quietStandby=True),dict(_invalid=True),dict(key="hangup"),dict(keyword="invalid@@")):
                self.assertFalse(s.refresh_wake(slot,opts,dict(opts,**changes)))
                self.assertIs(slot.generation(),live)
            self.assertTrue(s.refresh_wake(slot,opts,dict(opts,muteKeyTone=True)))
            self.assertIs(slot.generation(),live)

    def test_idle_replacement_reuses_opened_page_and_key(self):
        from contextlib import ExitStack
        opts=dict(keyword="你好星眸",key="call",autostart=False)
        selected=dict(opts)
        session=Mock(refreshing=False,repeats=0)
        session.pipe.proc.poll.return_value=None
        session.pipe.tray.is_set.return_value=False
        session.open.return_value="READY"
        session.unchanged.return_value=True
        key=Mock(state="READY",action="call",ready_at=0)
        key.is_set.return_value=False
        def wait(slot,report,current,cancel):
            self.assertIs(current,key)
            before=slot.generation()
            selected.update(keyword="Hello Dot")
            clock[0]+=2.5
            self.assertFalse(cancel())
            self.assertEqual(opts,selected)
            self.assertIsNot(before,slot.generation())
            self.assertEqual(before.feed.call_count,0)
            self.assertEqual(report.wake_updates,1)
            selected.update(key="none")
            clock[0]+=2.5
            self.assertTrue(cancel())
            return "PAUSED"
        clock=[1.0]
        with ExitStack() as stack:
            for name,func in (("paused",lambda:False),("key_testing",lambda:False),("NOW",lambda:clock[0]),("dual_wait",wait)):
                stack.enter_context(patch.object(s,name,side_effect=func))
            stack.enter_context(patch.object(kws,"Detector",side_effect=lambda *a,**kw:Mock()))
            stack.enter_context(patch.object(web,"settings",side_effect=lambda:dict(selected)))
            lease=stack.enter_context(patch.object(web,"key_listener"))
            lease.return_value.__enter__.return_value=key
            report=s.Report()
            report.mark=Mock()
            self.assertEqual(s._one_round(s.WakeSlot(opts),report,opts,session),"PAUSED")
            session.open.assert_called_once()
            lease.assert_called_once_with("call")
            session.pipe.command.assert_not_called()
