"""Never use a real microphone or call in this suite."""
import json
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from OrbitDesk import worker as w


class WordCheckTests(TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        temp=Path(folder.name)
        self.home=temp
        self.s=w.station
        self.msg={"keyword":"你好星眸","confirmed":True}
        self.notices=[]
        self.clock=20
        self.cancelled=False
        self.api=getattr(w,"wordcheck",None)
        self.assertIsNotNone(self.api,"the desktop worker needs a local-only one-shot check")
        def mock(obj,attribute,*a,**kw):
            p=patch.object(obj,attribute,*a,**kw)
            result=p.start()
            self.addCleanup(p.stop)
            return result
        for field,name in (("ROOT","state"),("LOCK","station.lock"),("OFF","off"),("STATUS","report.json")):
            mock(self.s,field,temp/name)
        mock(w.audio,"LOCK",temp/"native.lock")
        mock(w.web,"HOME",temp)
        self.mic=mock(self.s,"listen")
        self.ready=mock(self.s,"reason",return_value=None)
        self.snap=mock(w.audio,"snapshot",return_value={})
        self.dial=mock(w.web,"dial",side_effect=AssertionError("must not dial"))
        self.start=mock(w.web,"Session",side_effect=AssertionError("no web window"))
        mock(self.api,"Detector",side_effect=lambda *args,**kwargs:SimpleNamespace(on_reject=None))

    def probe(self,msg=None):
        result=self.api.run(self.msg if msg is None else msg,
            lambda:self.notices.append(self.clock),lambda:self.cancelled,lambda:self.clock)
        self.assertNotIn("你好星眸",json.dumps(result,ensure_ascii=False))
        self.assertFalse(self.s.running())
        return result

    def test_paired_probe_uses_one_lease_and_the_selection_alone_ends_it(self):
        from unittest.mock import Mock,call
        for selected in (False,True):
            for primary_hit in (False,True):
                for other_hit in (False,True):
                    self.clock=20
                    self.notices.clear()
                    primary=Mock(feed=Mock(side_effect=[False,primary_hit]))
                    shadow=Mock(feed=Mock(return_value=other_hit))
                    self.api.Detector.reset_mock()
                    self.api.Detector.side_effect=[primary,shadow]
                    args=dict(self.msg,strictWake=selected,nearWord="你好星空")
                    def acquire(det,report,cancel):
                        det.reset()
                        # Neither detector may see frames before readiness.
                        self.assertFalse(det.feed(b'before'))
                        report.mark("LOCAL_KEYWORD")
                        self.assertFalse(det.feed(b'x'))
                        self.assertFalse(cancel())
                        hit=det.feed(b'y')
                        self.assertEqual(hit,primary_hit)
                        if not hit:self.clock+=10
                        det.reset()
                        return "KEYWORD" if hit else "PAUSED"
                    self.mic.reset_mock()
                    self.mic.side_effect=acquire
                    result=self.api.run(args,lambda:self.notices.append(self.clock),
                        lambda:self.cancelled,lambda:self.clock,compare=True)
                    self.assertEqual(result,{"ok":True,"detected":primary_hit,"alternate":other_hit})
                    self.assertEqual(self.notices,[20])
                    self.mic.assert_called_once()
                    first={"near_word":"你好星空"}
                    if selected:first["strict"]=True
                    other={"near_word":"你好星空"}
                    if not selected:other["strict"]=True
                    self.assertEqual(self.api.Detector.call_args_list,[call("你好星眸",**first),call("你好星眸",**other)])
                    self.assertEqual(primary.feed.call_args_list,[call(b'x'),call(b'y')])
                    self.assertEqual(shadow.feed.call_args_list,[call(b'x')] if other_hit else [call(b'x'),call(b'y')])
                    self.assertEqual((primary.reset.call_count,shadow.reset.call_count),(2,2))
                    self.assertIsNone(primary.on_reject)
                    self.assertFalse(self.s.STATUS.exists())
                    self.assertFalse((self.home/"settings.json").exists())
        self.dial.assert_not_called()
        self.start.assert_not_called()

    def test_paired_comparison_revocation_late_signals_and_conflict(self):
        from unittest.mock import Mock
        for mode in ("expired","cancelled","busy"):
            self.clock=20
            self.cancelled=False
            a=Mock(feed=Mock(return_value=False))
            b=Mock(feed=Mock(return_value=True))
            self.api.Detector.side_effect=[a,b]
            def acquire(det,report,cancel):
                report.mark("LOCAL_KEYWORD")
                if mode=="expired":
                    self.clock=30
                    self.assertFalse(det.feed(b'late'))
                    return "PAUSED"
                self.assertFalse(det.feed(b'one'))
                if mode=="busy":return "MIC_BUSY"
                self.cancelled=True
                self.assertFalse(det.feed(b'two'))
                return "PAUSED"
            self.mic.side_effect=acquire
            result=self.api.run(self.msg,lambda:None,lambda:self.cancelled,lambda:self.clock,compare=True)
            if mode=="expired":
                self.assertEqual(result,{"ok":True,"detected":False,"alternate":False})
                b.feed.assert_not_called()
            else:
                self.assertEqual(result,{"ok":False,"error":"CANCELLED" if mode=="cancelled" else "MIC_BUSY"})
                a.feed.assert_called_once_with(b"one")
            self.assertIsNone(a.on_reject)
        self.dial.assert_not_called()

    def test_explicit_request_only(self):
        for bad in ({},{"keyword":"你好星眸"},dict(self.msg,confirmed=1),dict(self.msg,keyword="xx"),dict(self.msg,save=True)):
            self.assertFalse(self.probe(bad)["ok"])
        self.assertFalse(w.handle(dict(action="testWord",args=self.msg))["ok"])
        self.snap.assert_not_called()
        self.mic.assert_not_called()

    def test_unsaved_competitor_checked_before_mic(self):
        for x in (None,False,"","你","你好星眸","x@Z"):
            self.assertFalse(self.probe(dict(self.msg,nearWord=x))["ok"])
        self.snap.assert_not_called();self.mic.assert_not_called()
        def listen(detector,report,cancel):
            report.mark("LOCAL_KEYWORD")
            return "KEYWORD"
        self.mic.side_effect=listen
        self.assertEqual(self.probe(dict(self.msg,nearWord="你好星球")),{"ok":True,"detected":True})
        self.api.Detector.assert_called_once_with("你好星眸",near_word="你好星球")
        self.dial.assert_not_called()

    def test_sensitive_local_trial_compares_with_normal_never_dials(self):
        for mode in ("true",0,1,[]):
            self.assertFalse(self.probe(dict(self.msg,sensitiveWake=mode))["ok"])
        self.assertFalse(self.probe(dict(self.msg,strictWake=True,sensitiveWake=True))["ok"])
        self.mic.assert_not_called()
        def check(engine,report,cancel):
            report.mark("LOCAL_KEYWORD")
            return "KEYWORD"
        self.mic.side_effect=check
        result=self.api.run(dict(self.msg,sensitiveWake=True),lambda:None,lambda:False,lambda:self.clock,compare=True)
        self.assertEqual(result,{"ok":True,"detected":True,"alternate":False})
        self.assertEqual([c.kwargs for c in self.api.Detector.call_args_list],[{"sensitive":True},{}])
        self.dial.assert_not_called()

    def test_strict_wake_exercises_unsaved_choice_without_dialing(self):
        for bad in ("false",0,1,None,[]):
            self.assertFalse(self.probe(dict(self.msg,strictWake=bad))["ok"])
        self.mic.assert_not_called()
        def check(engine,report,cancel):
            report.mark("LOCAL_KEYWORD")
            return "KEYWORD"
        self.mic.side_effect=check
        self.assertTrue(self.probe(dict(self.msg,strictWake=True,nearWord="你好星球"))["detected"])
        self.api.Detector.assert_called_once_with("你好星眸",near_word="你好星球",strict=True)
        self.dial.assert_not_called()

    def test_no_change_to_standby_or_storage_no_dial(self):
        self.s.OFF.touch()
        def listen(detector,report,cancel):
            self.assertFalse(cancel())
            report.mark("LOCAL_KEYWORD")
            report.mark("LOCAL_KEYWORD")
            return "KEYWORD"
        self.mic.side_effect=listen
        self.assertEqual(self.probe(),{"ok":True,"detected":True})
        self.assertEqual(self.notices,[20])
        self.assertTrue(self.s.OFF.exists())
        self.assertFalse(self.s.STATUS.exists())
        self.assertFalse((self.home/"settings.json").exists())
        self.dial.assert_not_called()
        self.start.assert_not_called()

    def test_timeout_starts_on_readiness_and_cannot_be_extended(self):
        def listen(detector,report,cancel):
            self.clock=22
            report.mark("LOCAL_KEYWORD")
            self.clock=31.99
            report.mark("LOCAL_KEYWORD")
            self.assertFalse(cancel())
            self.clock=32
            self.assertTrue(cancel())
            return "PAUSED"
        self.mic.side_effect=listen
        self.assertEqual(self.probe(),{"ok":True,"detected":False})
        self.assertEqual(self.notices,[22])

    def test_only_fixed_refusals_during_the_ten_second_window(self):
        for kind,want in (("ENDING","ENDING"),("SIMILAR","SIMILAR"),("random",None),("你好星眸",None)):
            self.clock=20
            engine=[]
            def listen(detector,report,cancel):
                engine.append(detector)
                detector.on_reject("ENDING")  # before readiness
                report.mark("LOCAL_KEYWORD")
                self.clock=29.9
                detector.on_reject(kind)
                self.clock=30
                detector.on_reject("SIMILAR")  # out of time
                return "PAUSED"
            self.mic.side_effect=listen
            result=self.probe(dict(self.msg,keyword="你好星星",nearWord="你好星球"))
            expected={"ok":True,"detected":False}
            if want:expected["hint"]=want
            self.assertEqual(result,expected)
            self.assertIsNone(engine[0].on_reject)
            self.assertFalse(self.s.STATUS.exists())
        self.dial.assert_not_called()
        self.start.assert_not_called()

    def test_no_hint_after_a_retry_that_passes_or_is_cancelled(self):
        for stop in (False,True):
            def listen(detector,report,cancel):
                report.mark("LOCAL_KEYWORD")
                detector.on_reject("ENDING")
                self.cancelled=stop
                return "KEYWORD"
            self.mic.side_effect=listen
            result=self.probe(dict(self.msg,keyword="你好星星"))
            self.assertEqual(result,{"ok":False,"error":"CANCELLED"} if stop else {"ok":True,"detected":True})

    def test_no_post_cancel_or_unready_success(self):
        self.mic.return_value="KEYWORD"
        self.assertFalse(self.probe()["ok"])
        def stop(detector,report,cancel):
            report.mark("LOCAL_KEYWORD")
            self.cancelled=True
            self.assertTrue(cancel())
            return "KEYWORD"
        self.mic.side_effect=stop
        self.assertEqual(self.probe()["error"],"CANCELLED")
        self.mic.reset_mock()
        self.assertEqual(self.probe()["error"],"CANCELLED")
        self.mic.assert_not_called()

    def test_existing_lease_or_conflict(self):
        for lock in (self.s.LOCK,w.audio.LOCK):
            with self.s.local.exclusive(lock):
                result=self.api.run(self.msg,lambda:None,lambda:False)
                self.assertEqual(result["error"],"STOP_FIRST")
        for reason in ("DOCK_OFFLINE","MIC_BUSY","LOCKED","CHECK_DEFAULT_OUTPUT"):
            self.ready.return_value=reason
            self.assertEqual(self.probe()["error"],reason)
        self.mic.assert_not_called()

    def test_startup_timeout_and_errors_are_safe(self):
        def stalled(detector,report,cancel):
            self.clock+=7
            self.assertTrue(cancel())
            return "PAUSED"
        self.mic.side_effect=stalled
        self.assertEqual(self.probe()["error"],"MIC_TIMEOUT")
        self.mic.side_effect=OSError("unrelated device details")
        self.assertEqual(self.probe(),{"ok":False,"error":"MIC_ERROR"})

    def test_telemetry_tells_keyword_from_buttons_and_does_not_keep_old_verified_result(self):
        r=self.s.Report()
        for trigger in ("KEYWORD","TRAY","TRAY","KEY"):
            r.ui_ok=True
            r.trigger(trigger)
            self.assertFalse(r.ui_ok)
        saved=json.loads(self.s.STATUS.read_text("utf8"))
        self.assertEqual((saved["hits"],saved["key_hits"],saved["tray_hits"]),(1,1,2))
        self.assertEqual(saved["last_trigger"],"KEY")
        self.assertNotIn("keyword",saved)
