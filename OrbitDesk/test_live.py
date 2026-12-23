import json
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch,Mock

from OrbitDesk import worker
from OrbitDesk.band.link import diagnostics
from OrbitDesk import live


class LiveTest(unittest.TestCase):
    def test_wire_revision_is_not_an_unknown_or_newer_app_build(self):
        base=dict(orbit="ack",event="beat",state="idle",v=10,light="held",skin=0,assets=1,
                  seq=1,ms=1,gap=0,ok=1,fail=0,pending=0,frames=1,prev=0,phase=1,reason=0)
        def ack(**kw):return diagnostics(json.dumps(dict(base,**kw)).encode("utf8"))
        self.assertEqual(live.receipt_version(ack(),None),10)
        self.assertEqual(live.receipt_version(ack(build=18),18),18)
        self.assertEqual(live.receipt_version(ack(build=19),19),19)
        self.assertEqual(live.receipt_version(ack(build=19),None),19)
        self.assertIsNone(live.receipt_version(ack(),19))
        self.assertIsNone(live.receipt_version(ack(build=18),19))
        for v in (20,True,13,"19",None):
            self.assertIsNone(live.receipt_version(ack(build=v),None))
    def test_last_interruption_survives_subsequent_dials_without_identifiers(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(live,"HOME",Path(folder)):
            def failed(**kw):
                live.remember_end(dict(route="direct",state="ERROR",ack=2440,frames=24739,
                    handoff="private",version=16,light="held",hides=1,gaps=0,**kw))
            failed(error="RECEIPT_LOST",end="error")
            first=live.previous_end()
            self.assertEqual(first["reason"],"RECEIPT_LOST")
            self.assertNotIn("private",str(first))
            self.assertEqual(first["ack"],2440)
            live.remember_end(dict(route="direct",state="ERROR",ack=0,error="BAND_DIAL_TIMEOUT"))
            self.assertEqual(first,live.previous_end())
            live.remember_end(dict(route="phone",ack=42,end="exit"))
            self.assertEqual(first,live.previous_end())
            live.remember_end(dict(route="direct",ack=43,end="exit"))
            self.assertEqual(live.previous_end()["reason"],"exit")
            self.assertEqual(live.previous_end()["ack"],43)
            live.remember_end(dict(route="direct",ack=1,end="input_closed"))
            self.assertEqual(live.previous_end()["reason"],"exit")

    def test_update_catches_short_sent_gap_but_never_follows_a_different_session(self):
        ident="1"*16
        marker=live.update_marker(ident)
        sent=dict(running=True,route="direct",version=18,ack=3,fresh=True,state="SENT",last_event="state")
        ack=dict(sent,state="ACK",ack=4,reported_face="done")
        for case in ("brief","session","identity","version","expired","stop","hidden","voice","blocked","timeout","paused"):
            with (self.subTest(case=case),tempfile.TemporaryDirectory() as folder,
                  patch.object(live,"HOME",Path(folder)),
                  patch.object(live,"STATUS",Path(folder)/"status.json"),
                  patch.object(live,"ORDER",Path(folder)/"order"),
                  patch.object(live,"running",return_value=False),
                  patch.object(live,"voice_busy",return_value=case=="voice"),
                  patch.object(live.time,"sleep") as nap):
                live.save(live.STATUS,dict(handoff=marker))
                stage=sent.copy()
                change={"version":dict(version=17),"expired":dict(fresh=False),"stop":dict(running=False),
                        "hidden":dict(last_event="hide"),"blocked":dict(sync="syncing"),
                        "paused":dict(sweep={"stage":"active"})}.get(case,{})
                if case=="identity":live.save(live.STATUS,dict(handoff=live.update_marker("2"*16)))
                def wait(delay):
                    if case=="session":live.save(live.STATUS,dict(handoff=live.update_marker(ident)))
                    if case!="timeout":stage.update(ack,**change)
                nap.side_effect=wait
                with patch.object(live,"info",side_effect=lambda:stage.copy()):
                    if case=="brief":
                        live.pause_for_update(ident)
                        self.assertEqual(nap.call_count,1)
                        self.assertTrue((Path(folder)/(marker[:24]+".pause")).is_file())
                    else:
                        expected={"timeout":"UPDATE_RECEIPT_TIMEOUT","voice":"BUSY"}.get(case,"UPDATE_TARGET_CHANGED")
                        with self.assertRaisesRegex(live.BandError,expected):live.pause_for_update(ident)
                        self.assertFalse(list(Path(folder).glob("*.pause")))
                        if case in ("identity","voice"):nap.assert_not_called()
                        if case=="timeout":
                            self.assertGreaterEqual(sum(c.args[0] for c in nap.call_args_list),1.)
                            self.assertLessEqual(sum(c.args[0] for c in nap.call_args_list),3.)

    def test_update_signal_is_scoped_to_one_live_session(self):
        import time
        ident="1"*16
        with tempfile.TemporaryDirectory() as folder,patch.object(live,"HOME",Path(folder)),\
                patch.object(live,"STATUS",Path(folder)/"health.json"),patch.object(live,"running",return_value=True),\
                patch.object(live,"voice_busy",return_value=False):
            marker=live.update_marker(ident)
            self.assertNotIn(ident,marker)
            self.assertNotEqual(marker,live.update_marker(ident))
            data=dict(state="ACK",route="direct",version=8,version_at=int(time.time()),ack=2,reported_face="idle",handoff=marker)
            live.save(live.STATUS,data)
            with patch.object(live.health,"view",return_value={"fresh":True,"last_event":"state"}):
                state=live.info()
                self.assertNotIn("handoff",state)
                self.assertEqual(state["version_at"],data["version_at"])
                self.assertTrue(live.update_matches(ident,state))
                for v in (8,13,15,16,17,18,19):
                    current=dict(state,version=v)
                    self.assertTrue(live.session_matches(ident,current))
                    self.assertFalse(live.session_matches("2"*16,current))
                    for delta in (dict(state="SENT"),dict(route="phone"),dict(fresh=False),dict(reported_face=None)):
                        self.assertFalse(live.session_matches(ident,dict(current,**delta)))
                for delta in (dict(state="RECOVERING"),dict(fresh=False),dict(route="phone"),
                              dict(version=19),dict(version=None),dict(running=False),dict(sweep={"stage":"active"})):
                    self.assertFalse(live.update_matches(ident,dict(state,**delta)))
                with self.assertRaisesRegex(live.BandError,"UPDATE_TARGET_CHANGED"):
                    live.pause_for_update("2"*16)
                self.assertFalse(list(Path(folder).glob("*.pause")))
                with patch.object(live,"running",side_effect=[True,False]):
                    live.pause_for_update(ident)
                self.assertTrue((Path(folder)/(marker[:24]+".pause")).is_file())
                self.assertFalse((Path(folder)/"stop").exists())
                feed=live.FaceFeed()
                feed.pause_path=Path(folder)/(marker[:24]+".pause")
                self.assertEqual(feed.readline(1024),b"")

    def test_reported_face_is_a_bounded_live_receipt_not_a_screen_claim(self):
        with patch.object(live,"load") as load, patch.object(live,"running",return_value=True) as active, \
                patch.object(live.health,"view",return_value={"fresh":True,"last_event":"state"}) as view:
            d={"route":"direct","state":"ACK","ack":1,"reported_face":"done","screen_verified":True}
            load.side_effect=lambda p:d.copy() if p==live.STATUS else {}
            self.assertEqual(live.info()["reported_face"],"done")
            self.assertIs(live.info()["screen_verified"],False)
            for bad in ("no","../../path",12,{},["done"],None):
                d["reported_face"]=bad
                self.assertIsNone(live.info()["reported_face"])
            d["reported_face"]="working"
            for failed in ("hide","exit","gap"):
                view.return_value={"fresh":True,"last_event":failed}
                self.assertIsNone(live.info()["reported_face"])
            view.return_value={"fresh":False,"last_event":"state"}
            self.assertIsNone(live.info()["reported_face"])
            view.return_value={"fresh":True,"last_event":"state"}
            active.return_value=False
            self.assertIsNone(live.info()["reported_face"])

    def test_failed_dot_call_shows_a_short_interruption_then_returns_to_work(self):
        for state in ("WEB_NOT_READY","DIAL_REFUSED","NO_CALL","NO_DUPLEX","MEDIA_LOST","ROUTE_CONFLICT"):
            v={"state":state,"at":100}
            job={"state":"working","at":98}
            self.assertEqual(live.desired(101,{},v,job),"interrupted",state)
            self.assertEqual(live.desired(107,{},v,job),"working",state)
            self.assertEqual(live.desired(102,{"state":"done","at":100},v,job),"interrupted",state)

    def test_measures_first_signals_only_for_the_current_call(self):
        s=worker.station
        with tempfile.TemporaryDirectory() as tmp,patch.object(s,"STATUS",Path(tmp)/"status.json"),patch.object(s,"NOW") as clock:
            clock.return_value=500
            report=s.Report()
            report.trigger("TRAY")
            self.assertEqual(json.loads(s.STATUS.read_text())["attempt"],{})
            for ms,key,stage in ((80,"dial","DIALING"),(225,"capture","MIC_ONLY"),
                        (540,"duplex","LISTENING"),(700,"ui","LISTENING"),
                        (960,"signal","SPEAKING"),(1355,"signal","SPEAKING")):
                clock.return_value=500+ms/1000
                report.observe(key)
                report.mark(stage)
                saved=json.loads(s.STATUS.read_text())["attempt"]
                self.assertEqual(saved[key],min(ms,960))
            clock.return_value=510
            report.finish("ENDED")
            report.mark("ENDED",True)
            sample=json.loads(s.STATUS.read_text())["attempt"]
            self.assertEqual(sample,dict(dial=80,capture=225,duplex=540,ui=700,signal=960,finish=10000,result="ENDED"))
            clock.return_value=512
            report.mark("LOCAL_KEYWORD")
            self.assertEqual(json.loads(s.STATUS.read_text())["attempt"],sample)
            report.trigger("PANEL")
            self.assertEqual(json.loads(s.STATUS.read_text())["attempt"],{})
            self.assertFalse(report.ui_ok)

    def test_call_sequence_survives_standby_restart_without_replaying_the_smile(self):
        for state in ("KEY","TRAY","KEYWORD","PANEL","WAIT_FOR_USER_CALL","DIALING","MIC_ONLY"):
            self.assertEqual(live.desired(100,{},dict(state=state,at=99,web=True)),"waiting")
        for state in ("LOCAL_KEYWORD","BUTTON_READY","STARTING","CONNECTING_DOT","ROTATE","OFF"):
            self.assertEqual(live.desired(100,{},dict(state=state,at=100,web=True)),"idle")
        ended=dict(state="LOCAL_KEYWORD",web=True,at=100,face_ended_at=99.75,
                   attempt=dict(ui=120,duplex=200,signal=530,finish=2000,result="ENDED"))
        self.assertEqual(live.desired(100,{},ended),"done")
        self.assertEqual(live.desired(102.8,{},dict(ended,at=102)),"idle")
        self.assertEqual(live.desired(100,{},dict(ended,state="DIALING")),"waiting")
        self.assertEqual(live.desired(100,{},dict(ended,attempt={})),"idle")
        self.assertEqual(live.desired(100,{},dict(state="CHECK_DEFAULT_OUTPUT",at=100)),"idle")
        for reason in ("DOCK_OFFLINE","RECONNECTING","NO_DUPLEX",
                       "ROUTE_CONFLICT","WEB_NOT_READY","MEDIA_LOST","DOCK_CHANGED","NO_METER"):
            self.assertEqual(live.desired(100,{"at":99,"state":"working"},dict(ended,state=reason)),"interrupted",reason)
        self.assertEqual(live.desired(100,{},dict(ended,at=25,state="DOCK_OFFLINE")),"idle")

    def test_call_faces_wait_for_the_same_dot_window_and_duplex_report(self):
        ready=dict(dial=5,capture=17,ui=41,duplex=53)
        voice=dict(state="LISTENING",at=98,web=True)
        for stage in ("LISTENING","SPEAKING"):
            voice["state"]=stage
            for attempt in (None,{},dict(ui=41),dict(duplex=53,signal=55),
                            dict(ready,ui=-1),dict(ready,duplex=False),
                            dict(ready,finish=150),dict(ready,result="ENDED")):
                self.assertEqual(live.desired(100,{},dict(voice,attempt=attempt)),"waiting")
            self.assertEqual(live.desired(100,{},dict(voice,web=False,attempt=ready)),"waiting")
            self.assertEqual(live.desired(100,{},dict(voice,state="MIC_ONLY",attempt=ready)),"waiting")
            self.assertEqual(live.desired(100,{},dict(voice,attempt=ready)),"thinking")
            with_signal=dict(ready,signal=1240)
            self.assertEqual(live.desired(100,{},dict(voice,attempt=with_signal)),
                             "working" if stage=="SPEAKING" else "thinking")

    def test_speech_pauses_have_short_hysteresis_and_do_not_redial(self):
        sample=dict(ok=True,dock_mics=1,dock_speakers=1,dock_capture=True,
                    dock_render=True,dock_audible=True,other_capture=False,other_render=False)
        active=worker.audio.Call(0)
        self.assertEqual(active.tick(dict(sample,dock_render=False),1),"MIC_ONLY")
        self.assertEqual(active.tick(sample,2),"SPEAKING")
        self.assertEqual(active.tick(dict(sample,dock_audible=False),2.24),"SPEAKING")
        self.assertEqual(active.tick(dict(sample,dock_audible=False),2.60),"LISTENING")
        self.assertEqual(active.tick(dict(sample,dock_render=False,dock_audible=False),3),"LISTENING")
        self.assertEqual(active.tick(sample,3.2),"SPEAKING")

    def test_dock_failure_during_disabled_standby_survives_previews_and_recovers(self):
        meter=live.DockSignal()
        good=dict(ok=True,dock_mics=1,dock_speakers=1,dock_roles=0)
        for row in ({},dict(ok=False),good,dict(good,dock_mics=True),dict(good,dock_roles=1)):
            meter.record(101,row)
            self.assertFalse(meter.offline(101))
        for row in (dict(good,dock_mics=0),dict(good,dock_speakers=0),dict(good,dock_mics=2,dock_roles=1)):
            meter.record(102,row)
            self.assertTrue(meter.offline(102))
            self.assertFalse(meter.offline(107))
            meter.record(103,good)
            self.assertFalse(meter.offline(103))
        with (patch.object(live,"load",return_value=dict(state="done",at=175)),
              patch.object(live.time,"time",return_value=175)):
            stream=live.FaceFeed()
            stream.dock.record(175,dict(good,dock_speakers=0))
            self.assertEqual(stream.current()[0],"interrupted")
            stream.dock.record(175,good)
            self.assertEqual(stream.current()[0],"done")

    def test_legacy_example_prefers_new_native_slot_only_for_exact_bytes(self):
        import hashlib
        with tempfile.TemporaryDirectory() as tmp,patch.object(live.web,"HOME",Path(tmp)):
            root=Path(tmp)/"faces"
            (root/"packs").mkdir(parents=True)
            path=root/"packs"/"firefly-sprout.orbitface"
            path.write_bytes(b"fixture")
            (root/"selected.txt").write_text("firefly-sprout","ascii")
            stream=live.FaceFeed()
            with patch.object(live.facepacks,"OLD_SPROUT",hashlib.sha256(b"fixture").hexdigest()):
                stream.build=13
                self.assertEqual(stream.current()[1],0)
                for build in (16,17):
                    stream.build=build
                    self.assertEqual(stream.current()[1],4)
                path.write_bytes(b"user modified")
                for build in (16,17):
                    other=live.FaceFeed()
                    other.build=build
                    self.assertEqual(other.current()[1],0)

    def test_extended_slots_are_sent_on_both_supported_releases(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(live.web,"HOME",Path(folder)):
            root=Path(folder)/"faces"
            root.mkdir()
            for slot,name in live.SLOT_NAMES.items():
                (root/"selected.txt").write_text(name,encoding="ascii")
                for build in (13,16,17):
                    with self.subTest(slot=slot,build=build):
                        feed=live.FaceFeed()
                        feed.build=build
                        self.assertEqual(feed.current()[1],slot if build!=13 or slot<=2 else 0)

    def test_turning_a_dot_call_into_faces_tracks_live_report_changes(self):
        s=worker.station
        with tempfile.TemporaryDirectory() as tmp,patch.object(s,"STATUS",Path(tmp)/"status.json"),patch.object(s,"NOW") as clock:
            clock.return_value=1000
            report=s.Report()
            report.web=True
            report.trigger("KEYWORD")
            for ms,point,stage,expected in (
                    (80,"dial","DIALING","waiting"),(225,"capture","MIC_ONLY","waiting"),
                    (540,"duplex","LISTENING","waiting"),(700,"ui","LISTENING","thinking"),
                    (960,"signal","SPEAKING","working"),(1500,None,"LISTENING","thinking")):
                clock.return_value=1000+ms/1000
                if point:report.observe(point)
                report.mark(stage)
                current=json.loads(s.STATUS.read_text())
                self.assertEqual(live.desired(current["at"],{},current),expected)
            report.finish("ENDED")
            report.mark("ENDED",True)
            current=json.loads(s.STATUS.read_text())
            self.assertEqual(live.desired(current["face_ended_at"],{},current),"done")
            report.trigger("KEY")
            report.mark("LISTENING",True)
            current=json.loads(s.STATUS.read_text())
            self.assertEqual(live.desired(current["at"],{},current),"waiting")

    def test_voice_is_bounded_and_current_call_wins(self):
        speech={"state":"SPEAKING","at":98,"web":True,"attempt":dict(ui=3,duplex=8,signal=55)}
        self.assertEqual(live.desired(100,{},speech),"working")
        self.assertEqual(live.desired(100,{"state":"idle","at":95},speech),"working")
        self.assertEqual(live.desired(103,{"state":"working","at":95},speech),"working")
        self.assertEqual(live.desired(116,{},speech),"idle")
        self.assertEqual(live.desired(100,{},dict(speech,state="DIALING")),"waiting")
        self.assertEqual(live.desired(100,{},dict(speech,state="LISTENING")),"thinking")

    def test_pack_must_be_reported_by_a_capable_active_watch(self):
        with patch.object(live,"load") as load, patch.object(live,"running",return_value=True) as active, \
                patch.object(live.health,"view",return_value={"fresh":True,"last_event":"state"}) as view:
            doc=dict(route="direct",state="ACK",ack=2,active_pack="orbit-v8",version=8,reported_face="idle")
            load.side_effect=lambda p:doc.copy() if p==live.STATUS else {}
            self.assertIsNone(live.info()["active_pack"])
            doc.update(version=13,active_pack="amber-cat")
            self.assertEqual(live.info()["active_pack"],"amber-cat")
            doc.update(active_pack="custom")
            self.assertIsNone(live.info()["active_pack"])
            doc.update(version=15,assets=True)
            self.assertEqual(live.info()["active_pack"],"custom")
            doc.update(version=16,light="held",sync="applied",completed=48,custom_sha256="9"*64)
            self.assertEqual(live.info()["custom_sha256"],"9"*64)
            for bad in (dict(assets=False),dict(completed=47),dict(sync="syncing"),dict(light="failed"),
                        dict(route="phone"),dict(custom_sha256="not a digest"),dict(active_pack="orbit-v8")):
                copy=doc.copy()
                doc.update(bad)
                self.assertNotIn("custom_sha256",live.info())
                doc.update(copy)
            doc.update(active_pack="tidal-byte")
            for flaw in ("hide","gap","exit"):
                view.return_value={"fresh":True,"last_event":flaw}
                self.assertIsNone(live.info()["active_pack"])
            view.return_value={"fresh":False,"last_event":"beat"}
            self.assertIsNone(live.info()["active_pack"])
            view.return_value={"fresh":True,"last_event":"beat"}
            active.return_value=False
            self.assertIsNone(live.info()["active_pack"])

    def test_v9_receipt_and_legacy(self):
        base=dict(orbit="ack",v=9,event="state",state="idle",light="held",seq=3,frames=2,ms=1000,gap=0,
                  ok=1,fail=0,pending=0,phase=1,reason=0,prev=0)
        def result(**change):return diagnostics(json.dumps(dict(base,**change)).encode())
        self.assertEqual(result(skin=2)["skin"],2)
        for k in (4,5,6,7,8):
            self.assertEqual(result(v=10,build=16,assets=0,skin=k)["skin"],k)
            for older in (12,14,15):
                self.assertIsNone(result(v=10,build=older,assets=1,skin=k))
            self.assertIsNone(result(v=9,build=16,skin=k))
        for invalid in (3,-1,7.0,True,9):
            self.assertIsNone(result(v=10,build=16,assets=1,skin=invalid))
        self.assertEqual(result(v=8)["v"],8)
        for v in [True,1.0,"1",7,-1,None]:
            self.assertIsNone(result(skin=v))
        self.assertNotIn("account",result(account="test",skin=0))

    def test_only_packaged_slots_enter_the_link(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d)
            (home/"faces").mkdir()
            selected=home/"faces"/"selected.txt"
            for key,want in [("amber-cat",1),("tidal-byte",2),("custom",0),("../",0)]:
                selected.write_text(key,"ascii")
                with patch.object(live.web,"HOME",home),patch.object(live,"STOP",home/"stop"),patch.object(
                       live,"FACE",home/"preview.json"),patch.object(live.station,"STATUS",home/"status.json"):
                    payload=json.loads(live.FaceFeed().readline(256))
                    self.assertEqual(payload,{"state":"idle","skin":want})

    def test_call_requires_one_trigger_and_a_measured_return_path(self):
        web=worker.web
        session=Mock(used=False,browser="123")
        session.ready.return_value="READY"
        session.pipe.command.side_effect=lambda op:"DIALING" if op=="DIAL" else "CALL_UI"
        meter=Mock()
        def reading(**kw):
            row=dict(dock_mics=1,dock_speakers=1,ok=True,unlocked=True,dock_roles=0,dock_capture=False,
                dock_render=False,dock_audible=False,other_capture=False,other_render=False,
                foreign_capture=False,foreign_render=False)
            return json.dumps(dict(row,**kw))
        meter.receive.side_effect=[reading(),reading(dock_capture=True),
            reading(dock_capture=True,dock_render=True,dock_audible=True),reading(),reading()]
        report=worker.station.Report()
        report.mark=Mock()
        with patch.object(web,"Pipe",return_value=meter),patch.object(
                web.call,"snapshot",return_value=json.loads(reading())),patch.object(web.time,"monotonic",side_effect=[10,11,12,13,18]):
            self.assertEqual(web.dial(session,report,lambda:False,"UNKNOWN"),"STALE")
            self.assertEqual(web.dial(session,report,lambda:False,"KEYWORD"),"ENDED")
            self.assertEqual(web.dial(session,report,lambda:False,"KEYWORD"),"STALE")
        self.assertEqual((report.hits,report.prepared,report.duplex,report.heard,report.ui_ok),(1,1,1,1,True))
        self.assertEqual(report.attempt["result"],"ENDED")
        self.assertEqual(set(report.attempt),{"dial","capture","ui","duplex","signal","finish","result"})
        self.assertEqual((report.last_trigger,report.key_hits,report.tray_hits),("KEYWORD",0,0))
        self.assertEqual(sum(c.args==("DIAL",) for c in session.pipe.command.call_args_list),1)
        meter.close.assert_called_once()

    def test_conflicting_microphone_prevents_a_call(self):
        web=worker.web
        session=Mock(used=False,browser="123")
        session.ready.return_value="READY"
        meter=Mock()
        meter.receive.return_value=json.dumps(dict(dock_mics=1,dock_speakers=1,ok=True,unlocked=True,dock_roles=0,
            dock_capture=False,dock_render=False,dock_audible=False,other_capture=False,other_render=False,
            foreign_capture=True,foreign_render=False))
        report=worker.station.Report()
        report.mark=Mock()
        with patch.object(web,"Pipe",return_value=meter),patch.object(
                web.call,"snapshot",return_value=json.loads(meter.receive.return_value)):
            self.assertEqual(web.dial(session,report,lambda:False,"KEYWORD"),"ROUTE_CONFLICT")
        session.ready.assert_not_called()
        session.pipe.command.assert_not_called()
        self.assertEqual((report.hits,report.last_trigger,report.ui_ok),(1,"KEYWORD",False))
        self.assertFalse(report.heard or report.duplex or report.prepared)
        self.assertEqual(set(report.attempt),{"finish","result","issue"})
        self.assertEqual(report.attempt["issue"],"INPUT_BUSY")
        self.assertEqual(report.attempt["result"],"ROUTE_CONFLICT")

if __name__=="__main__":unittest.main()
