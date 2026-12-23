"""No real hardware. Diagnose an interrupted call and keep the opt-in reconnect guard."""
from contextlib import ExitStack
from pathlib import Path
import json, tempfile, unittest, time
from unittest.mock import patch, Mock
from . import web, station as st
from .test_station import sample
from OrbitDesk import worker


class Interruption(unittest.TestCase):
    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        root=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.t=0
        self.r=st.Report()
        self.r.web=True
        for obj,key,value in [(st,"STATUS",root/"status"),(st,"NOW",lambda:self.t),
                (st.call,"snapshot",sample),(web.time,"monotonic",lambda:self.t),
                (web.time,"monotonic_ns",lambda:int(self.t*1e9))]:
            stack.enter_context(patch.object(obj,key,value))
        self.port_loss=sample(dock_mics=0,dock_speakers=0)

    def test_safe_policy_is_strict_and_does_not_copy_labels(self):
        self.assertIsNone(web.route_problem(sample(),idle=True))
        self.assertIsNone(web.route_problem(sample(dock_capture=True,dock_render=True)))
        for d,code in [
            (sample(ok=False,error="private"),"METER"),
            (sample(dock_roles=True),"METER"),(sample(dock_mics=True),"METER"),
            (sample(dock_speakers=1.0),"METER"),(sample(unlocked=False),"LOCK"),
            (sample(dock_roles=2),"DEFAULT"),(sample(other_capture=True),"INPUT_CHANGED"),
            (sample(other_render=True),"OUTPUT_CHANGED"),(sample(foreign_capture=True),"INPUT_BUSY"),
            (sample(foreign_render=True),"OUTPUT_BUSY"),(sample(dock_mics=2),"MULTIPLE"),
            (self.port_loss,"PORTS_LOST"),(sample(dock_mics=0),"MIC_LOST"),
            (sample(dock_speakers=0),"SPEAKER_LOST"),(None,"METER"),(True,"METER")]:
            self.assertEqual(web.route_problem(d),code)
            self.assertFalse(web.safe(d))
        for changed in ("dock_render","dock_capture","dock_audible"):
            self.assertEqual(web.route_problem(sample(**{changed:True}),idle=True),"IN_USE")
        for obj in (None,{},[],True,"private","__proto__"):
            self.assertNotIn('issue',st.call_timing(dict(result='ROUTE_CONFLICT',issue=obj)))
        self.assertNotIn('issue',st.call_timing(dict(result='ENDED',issue='PORTS_LOST')))

    def interrupt(self,d,after=None):
        self.t=1
        self.r.mark('LOCAL_KEYWORD')
        self.t=51
        self.r.mark('LOCAL_KEYWORD')
        view=Mock(used=False,verified=True,panel=False)
        view.ready.return_value="READY"
        view.pipe.command.side_effect=lambda s:"DIALING" if s=="DIAL" else "CALL_UI"
        meter=Mock()
        def data(*args):
            self.t+=1
            if self.t==52:return json.dumps(sample())
            if self.t<=55:return json.dumps(sample(dock_capture=True,dock_render=True,dock_audible=True))
            if self.t==56:return json.dumps(d)
            raise AssertionError("no later samples may be accepted")
        meter.receive.side_effect=data
        with patch.object(web,"Pipe",return_value=meter):
            result=web.dial(view,self.r,lambda:False,"KEYWORD")
        self.assertEqual(result,"ROUTE_CONFLICT")
        self.r.last_result=result
        if after:after(view,meter)
        self.r.mark(result,True)
        self.assertEqual(self.r.duplex,1)
        view.pipe.end_input.assert_called_once()
        view.release.assert_not_called()
        self.assertNotIn("private",st.STATUS.read_text())
        return json.loads(st.STATUS.read_text())['attempt']

    def stagger(self,first,second,mode="clean"):
        opt={"key":"none","reconnect":mode!="disabled"}
        def later(view,meter):
            view.pipe.end_input.assert_called_once()
            meter.close.assert_called_once()
            view.revision=("id",)
            view.unchanged.return_value=mode!="binding"
            if mode=="late":self.t+=6
            base=self.t
            def advance(secs):
                self.t+=secs
            def snapshot():
                # The observed device lost capture 260 ms after the first render event.
                self.assertGreaterEqual(self.t-base,.260)
                if mode=="timeout":raise TimeoutError()
                if mode=="slow":self.t+=9
                return second
            with patch.object(st,"paused",return_value=mode=="paused"),patch.object(st,"END_CALL") as end,patch.object(st.time,"sleep",side_effect=advance),patch.object(st.call,"snapshot",side_effect=snapshot) as read,patch.object(web,"BIND") as binding,patch.object(web,"settings",return_value={} if mode=="settings" else opt),patch.object(st.local,"native_busy",return_value=mode=="manual"),patch.object(st,"reconnect",side_effect=AssertionError("no live request")):
                end.exists.return_value=mode=="ended"
                binding.is_file.return_value=mode!="removed"
                st.confirm_port_loss(self.r,view,opt)
                if mode in ("clean","disabled","slow","timeout"):read.assert_called_once_with()
                else:read.assert_not_called()
                if mode in ("clean","disabled") and st.reconnectable(second):
                    st.confirm_port_loss(self.r,view,opt)
                    read.assert_called_once_with()
        return self.interrupt(first,later)

    def test_drop_in_two_samples_rechecks_after_media_release_and_observes_grace(self):
        for first,reason in ((sample(dock_speakers=0,dock_capture=True),"SPEAKER_LOST"),
                             (sample(dock_mics=0,dock_render=True),"MIC_LOST")):
            for mode in ("clean","disabled"):
                self.r=st.Report()
                self.r.web=True
                x=self.stagger(first,dict(self.port_loss,label="private"),mode)
                self.assertEqual((x["issue"],x["first_issue"]),("PORTS_LOST",reason))
                self.assertFalse(self.r.recovery)
                self.t+=14.9
                self.r.mark("DOCK_OFFLINE")
                self.assertFalse(self.r.recovery)
                self.t+=.2
                self.r.mark("DOCK_OFFLINE")
                self.assertTrue(self.r.recovery)
                self.r.recovery=False
                self.t+=22
                self.r.mark("DOCK_OFFLINE")
                self.assertFalse(self.r.recovery)
                self.r.trigger("KEYWORD")
                self.assertNotIn("first_issue",self.r.attempt)

    def test_partial_drop_does_not_allow_recovery_on_unrelated_or_late_data(self):
        values=[("clean",d) for d in (None,{},sample(),sample(dock_mics=0),sample(dock_speakers=0),
                dict(self.port_loss,dock_roles=1),dict(self.port_loss,unlocked=False),
                dict(self.port_loss,foreign_capture=True),dict(self.port_loss,foreign_render=True),
                dict(self.port_loss,dock_audible=True),dict(self.port_loss,dock_mics=2))]
        values.extend((mode,self.port_loss) for mode in ("timeout","slow","paused","settings","removed",
                     "ended","binding","manual","late"))
        for mode,second in values:
            with self.subTest(mode=mode):
                self.r=st.Report()
                self.r.web=True
                x=self.stagger(sample(dock_speakers=0),second,mode)
                self.assertEqual(x["issue"],"SPEAKER_LOST")
                self.assertNotIn("first_issue",x)
                self.t+=20
                self.r.mark("DOCK_OFFLINE")
                self.assertFalse(self.r.recovery)

    def test_omit_unverified_first_issue(self):
        row=dict(result="ROUTE_CONFLICT",issue="PORTS_LOST",first_issue="MIC_LOST",duplex=1000)
        self.assertEqual(st.call_timing(row).get("first_issue"),"MIC_LOST")
        for change in ({"issue":"SPEAKER_LOST"},{"result":"ENDED"},{"duplex":False},
                       {"first_issue":{}},{"first_issue":"private"},{"first_issue":"PORTS_LOST"}):
            self.assertNotIn("first_issue",st.call_timing(dict(row,**change)))

    def test_both_ports_lost_during_audio_end_can_recover_once(self):
        record=self.interrupt(dict(self.port_loss,extra='private'))
        self.assertEqual(record['issue'],"PORTS_LOST")
        self.assertFalse(self.r.recovery)
        self.t+=10
        self.r.mark("DOCK_OFFLINE")
        self.assertFalse(self.r.recovery)
        self.t+=6
        self.r.mark("DOCK_OFFLINE")
        self.assertTrue(self.r.recovery)
        self.r.recovery=False
        self.t+=900
        self.r.mark("DOCK_OFFLINE")
        self.assertFalse(self.r.recovery)
        self.r.trigger('KEYWORD')
        self.assertNotIn('issue',self.r.attempt)

    def test_foreign_input_during_audio_never_triggers_recovery(self):
        self.assertEqual(self.interrupt(sample(foreign_capture=True))['issue'],"INPUT_BUSY")
        for _ in range(4):
            self.t+=20
            self.r.mark('DOCK_OFFLINE')
            self.assertFalse(self.r.recovery)

    def test_preflight_and_malformed_samples_do_not_authorize_reconnect(self):
        view=Mock(used=False,verified=True,panel=False)
        for d in (self.port_loss,dict(self.port_loss,unlocked=False),None):
            self.r.mark('LOCAL_KEYWORD')
            self.t+=55
            self.r.mark('LOCAL_KEYWORD')
            with patch.object(st.call,'snapshot',return_value=d):
                view.used=False
                self.r.last_result=web.dial(view,self.r,lambda:False,"KEY")
            self.r.mark(self.r.last_result,True)
            self.assertEqual(self.r.last_result,'ROUTE_CONFLICT')
            self.assertNotIn('dial',self.r.attempt)
            self.r.mark('DOCK_OFFLINE')
            self.t+=25
            self.r.mark('DOCK_OFFLINE')
            self.assertFalse(self.r.recovery)
        view.ready.assert_not_called()

    def test_recheck_rejects_stale_unavailable_or_busy_ports(self):
        self.assertTrue(st.reconnectable(self.port_loss))
        for change in (dict(unlocked=False),dict(ok=False),dict(foreign_capture=True),
            dict(dock_roles=1),dict(dock_speakers=1),dict(other_render=True),
            dict(dock_render=True),dict(foreign_render=True),dict(dock_mics=2)):
            self.assertFalse(st.reconnectable(dict(self.port_loss,**change)),change)

    def test_do_not_leave_a_pending_request_after_recovery_or_interference(self):
        for new in ("LOCAL_KEYWORD","AUDIO_BUSY","LOCKED","CONNECTING_DOT","MANUAL","MIC_BUSY"):
            self.r.recovery=True
            self.r.mark(new)
            self.assertFalse(self.r.recovery,new)

    def test_recheck_all_guards_before_the_one_opted_in_request(self):
        from OrbitDesk import docks
        for permitted,matched,change,wanted in (
                (True,True,{},True),(False,True,{},False),(True,False,{},False),
                (True,True,{"foreign_capture":True},False),(True,True,{"dock_mics":1},False)):
            with self.subTest(permitted=permitted,matched=matched,change=change),ExitStack() as stack:
                root=Path(stack.enter_context(tempfile.TemporaryDirectory()))
                stack.enter_context(patch.multiple(st,OFF=root/'off',HANDOFF=root/'hand',END_CALL=root/'end'))
                stack.enter_context(patch.object(st.call,'STOP',root/'stop'))
                marker=root/'binding'
                marker.touch()
                stack.enter_context(patch.object(web,'BIND',marker))
                options=dict(reconnect=permitted,key="none",quietStandby=True)
                stack.enter_context(patch.object(web,"settings",return_value=options))
                stack.enter_context(patch.object(docks,"same_target",return_value=matched))
                stack.enter_context(patch.object(st.local,"native_busy",return_value=False))
                stack.enter_context(patch.object(st.call,"snapshot",return_value=dict(self.port_loss,**change)))
                def finish(*args):st.OFF.touch()
                request=stack.enter_context(patch.object(st,"reconnect",side_effect=finish))
                listen=stack.enter_context(patch.object(st,"web_round",side_effect=AssertionError("no call")))
                stack.enter_context(patch.object(st,"wait_dock",side_effect=finish))
                r=st.Report()
                def active(*args,**kwargs):
                    r.gate.armed=True
                    r.gate.offline=0
                    self.t=70
                    return "FA11"
                # The simulated outage lasts at least 15 seconds after a proven working lease.
                stack.enter_context(patch.object(docks,"configure",side_effect=active))
                st.standby(r)
                self.assertEqual(request.call_count,int(wanted))
                self.assertEqual(r.reconnects,int(wanted))
                listen.assert_not_called()


class WakeHints(unittest.TestCase):
    def test_new_utterance_replaces_stale_note(self):
        with patch.object(st,"NOW",return_value=0) as clock:
            hint=st.WakeHint()
            hint.activity("SIMILAR")
            clock.return_value=.20
            hint.activity('SOUND')
            self.assertEqual(hint.current(),'SIMILAR')
            clock.return_value=.96
            hint.activity('SOUND')
            self.assertEqual(hint.current(),'SOUND')
            hint.activity('ENDING')
            clock.return_value=3.0
            self.assertIsNone(hint.current())

    def test_one_lease_of_feedback_and_never_an_extra_trigger(self):
        with patch.object(st,"NOW",return_value=0) as clock:
            hint=st.WakeHint()
            self.assertIsNone(hint.current())
            hint.activity('SOUND')
            self.assertEqual(hint.current(),"SOUND")
            clock.return_value=2
            hint.activity("private data")
            hint.activity("SIMILAR")
            hint.activity("SOUND")
            self.assertEqual(hint.current(),"SIMILAR")
            clock.return_value=3
            hint.activity("ENDING")
            self.assertEqual(hint.current(),"ENDING")
            clock.return_value=10
            self.assertIsNone(hint.current())
            self.assertFalse(hasattr(hint,'audio'))

    def test_no_wake_hints_outside_the_fresh_nonexported_voice_tab(self):
        base=dict(state="LOCAL_KEYWORD",web=True,at=int(time.time()),running=True,hint="SOUND")
        with ExitStack() as stack:
            stack.enter_context(patch.object(worker.docks,"chosen",return_value="AA11"))
            stack.enter_context(patch.object(worker.docks,"configure",return_value="AA11"))
            stack.enter_context(patch.object(worker.audio,"snapshot",side_effect=sample))
            stack.enter_context(patch.object(worker.web.BIND,'is_file',return_value=True))
            stack.enter_context(patch.object(worker,"read_settings",return_value={}))
            stack.enter_context(patch.object(worker,"band_exec",return_value=dict(devices=[])))
            stack.enter_context(patch.object(worker.live,"info",return_value=dict(running=False)))
            status=stack.enter_context(patch.object(st,"status",return_value=base))
            self.assertEqual(worker.status()["voice"]["hint"],"SOUND")
            self.assertNotIn("hint",worker.status(export=True)["voice"])
            for item in [dict(panel_only=True),dict(hint="private"),dict(hint={}),dict(state="BUTTON_READY"),
                         dict(web=False),dict(at=1),dict(state="DIALING"),dict(disabled=True)]:
                status.return_value=dict(base,**item)
                self.assertNotIn("hint",worker.status()["voice"])

    def test_classifications_only_and_no_volume_on_disk(self):
        from .kws import Detector
        import numpy as np
        detector=Detector.__new__(Detector)
        detector._np=np
        detector._spotter=Mock()
        detector._spotter.is_ready.return_value=False
        detector.words=frozenset({"你好咪咪","你好米米"})
        detector.reset()
        items=[]
        detector.on_activity=items.append
        for data in (bytes(3200),b'\x01\x00'*1600):
            self.assertFalse(detector.feed(data))
        self.assertEqual(items,[])
        self.assertFalse(detector.feed(b'\x00\x04'*1600))
        self.assertEqual(items,["SOUND"])
        detector._spotter.is_ready.return_value=True
        detector._spotter.get_result.return_value="你好明明"
        self.assertFalse(detector.feed(bytes(3200)))
        self.assertEqual(items,["SOUND","SIMILAR"])
        detector._spotter.get_result.return_value="private"
        self.assertFalse(detector.feed(bytes(3200)))
        self.assertEqual(items,["SOUND","SIMILAR"])
        detector._spotter.get_result.return_value="你好咪咪"
        self.assertTrue(detector.feed(bytes(3200)))

    def test_recent_status_expiry_and_reset_does_not_create_a_second_monitor(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(st,"STATUS",Path(folder)/'status'),patch.object(st,"NOW",return_value=10) as clock:
            r=st.Report()
            r.web=True
            r.hint=st.WakeHint()
            r.mark("LOCAL_KEYWORD")
            r.hint.activity("SOUND")
            r.mark("LOCAL_KEYWORD")
            self.assertEqual(json.loads(st.STATUS.read_text())['hint'],'SOUND')
            self.assertEqual(r.hits,0)
            clock.return_value=19
            r.mark("LOCAL_KEYWORD")
            self.assertNotIn('hint',json.loads(st.STATUS.read_text()))
            r.hint.activity("ENDING")
            r.mark("MIC_BUSY")
            self.assertNotIn('hint',json.loads(st.STATUS.read_text()))
            self.assertEqual(r.hits,0)

