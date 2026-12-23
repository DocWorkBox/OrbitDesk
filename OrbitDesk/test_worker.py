from pathlib import Path
from unittest.mock import patch
import unittest
import json
import tempfile
from OrbitDesk import worker as w


class DeskTests(unittest.TestCase):
    def test_release_requests_cannot_bypass_manual_choice_or_active_calls(self):
        with tempfile.TemporaryDirectory() as root,patch.object(w,"ROOT",Path(root)),\
                patch.object(w.station,"status",return_value={"running":False}) as voice,\
                patch.object(w.releases,"fetch",return_value=(200,'',b'[]')) as api:
            request=lambda op,**args:w.handle({"action":op,"args":args})
            self.assertEqual(request("releaseInfo")["repo"],"DocWorkBox/OrbitDesk")
            self.assertFalse(request("checkRelease",url="other")["ok"])
            self.assertFalse(request("saveRelease",repo="foo/b",auto=False,auth_key="do-not-send")["ok"])
            self.assertFalse(request("saveRelease",repo="https://example.org",auto=True)["ok"])
            self.assertFalse(request("saveRelease",repo="example/desk",auto=False)["ok"])
            self.assertTrue(request("saveRelease",auto=False)["ok"])
            self.assertTrue(request("autoRelease")["ok"])
            api.assert_not_called()
            self.assertTrue(request("saveRelease",auto=True)["ok"])
            for stage in ("DIALING","LISTENING","SPEAKING","RELEASING","UNKNOWN"):
                voice.return_value={"running":True,"state":stage}
                for op in ("checkRelease","autoRelease"):
                    self.assertEqual(request(op),dict(ok=False,error="BUSY"))
            api.assert_not_called()
            voice.return_value={"running":True,"state":"LOCAL_KEYWORD"}
            for _ in range(2):self.assertEqual(request("autoRelease")["updates"]["problem"],"empty")
            api.assert_called_once_with("DocWorkBox/OrbitDesk","")
            self.assertTrue(request("saveRelease",auto=False)["ok"])
            self.assertEqual(request("releaseInfo")["repo"],"DocWorkBox/OrbitDesk")
            self.assertFalse(request("showReleases")["ok"])

    def test_frozen_desktop_only_offers_the_current_release(self):
        with (patch.object(w.sys,"frozen",True,create=True),patch.object(w,"band_exec") as radio):
            for op in ("previewBand","verifyPreview"):
                self.assertEqual(w.handle({"action":op}),dict(ok=False,error="UNKNOWN_ACTION"))
            radio.assert_not_called()

    def test_catalog_starts_with_default_and_places_imports_last(self):
        order=["orbit-v8","amber-cat","tidal-byte","sprout-glow","neon-fault","code-rain","luma-pupil","prompt-cursor","mine"]
        with patch.object(w.facepacks,"run",return_value=dict(packs=[{"id":n} for n in reversed(order)])):
            self.assertEqual([p["id"] for p in w.handle({"action":"catalog"})["packs"]],order)

    def test_bluetooth_faults_never_suggest_file_permissions(self):
        req=dict(device_id="a"*16,auth_key="b"*32,confirmed=True)
        for op in ("checkBand","openBand","installBand","updateBand","previewBand"):
            for error,expected in ((TimeoutError("private"),"LINK_TIMEOUT"),
                    (OSError("private"),"TRANSPORT_ERROR")):
                with self.subTest(op=op,error=expected),patch.object(w,"band_exec",side_effect=error):
                    self.assertEqual(w.handle(dict(action=op,args=req.copy())),dict(ok=False,error=expected))
        with patch.object(w,"dispatch",side_effect=OSError()):
            self.assertEqual(w.handle({"action":"catalog"}).get("error"),"IO_ERROR")

    def test_only_explicit_matching_live_upgrade_may_pause_before_transfer(self):
        req=dict(device_id="a"*16,auth_key="b"*32,confirmed=True,link_after=True,pause_current=True)
        ok=dict(authenticated=True,installed=True,package="com.local.orbitpet",bundle_version=19,
                installed_version=19,verification="version_confirmed")
        with (patch.object(w.live,"running",return_value=True),
              patch("OrbitDesk.band.windows.paired_devices",return_value=[]),
              patch.object(w.live,"pause_for_update") as pause,
              patch.object(w,"band_exec",return_value=ok) as write,
              patch.object(w.live,"start",return_value=dict(authenticated=True,installed=True,
                  link=dict(route="direct",running=True,state="LINKED"))) as start,
              patch.object(w.time,"sleep")):
            for bad in (dict(link_after=False),dict(pause_current="true"),dict(confirmed=False),dict(other=True)):
                self.assertFalse(w.handle(dict(action="updateBand",args=dict(req,**bad)))["ok"])
            for action in ("installBand","previewBand","checkBand"):
                self.assertFalse(w.handle(dict(action=action,args=req.copy()))["ok"])
            pause.assert_not_called()
            pause.side_effect=w.BandError("UPDATE_TARGET_CHANGED")
            self.assertEqual(w.handle(dict(action="updateBand",args=req.copy()))["error"],"UPDATE_TARGET_CHANGED")
            write.assert_not_called()
            pause.reset_mock();pause.side_effect=None
            result=w.handle(dict(action="updateBand",args=req.copy()))
            self.assertTrue(result["ok"])
            pause.assert_called_once_with(req["device_id"])
            self.assertEqual(write.call_count,1)
            self.assertEqual(start.call_count,1)
            self.assertNotIn("pause_current",write.call_args.args[1])
            self.assertNotIn(req["auth_key"],json.dumps(result))
            write.reset_mock();start.reset_mock()
            write.side_effect=w.BandError("INSTALL_UNVERIFIED")
            self.assertEqual(w.handle(dict(action="updateBand",args=req.copy()))["error"],"INSTALL_UNVERIFIED")
            self.assertEqual(write.call_count,1)
            start.assert_not_called()

    def test_progress_channel_contains_only_bounded_fragment_counts(self):
        import io
        out=io.BytesIO()
        for a,b in ((True,1),(1,0),(-1,2),(1,3000),(3,2),("a",2),(2,2.)):
            w.upload_notice(out,a,b)
        self.assertEqual(out.getvalue(),b"")
        w.upload_notice(out,0,2016)
        w.upload_notice(out,2016,2016)
        self.assertEqual(out.getvalue(),b"ORBIT_UPLOAD 0 2016\nORBIT_UPLOAD 2016 2016\n")

    def test_verified_v1_only_may_rejoin_after_a_specific_upgrade_approval(self):
        req=dict(device_id="a"*16,auth_key="b"*32,confirmed=True)
        upgraded=dict(authenticated=True,installed=True,package="com.local.orbitpet",bundle_version=19,
                      installed_version=19,verification="version_confirmed")
        with (patch.object(w,"band_exec",return_value=upgraded.copy()) as peer,
              patch.object(w.live,"running",return_value=False) as running,
              patch.object(w.live,"start") as join,patch.object(w.time,"sleep")):
            def update(source,op="updateBand"):
                return w.handle(dict(action=op,args=source))
            self.assertTrue(update(req.copy())["ok"])
            join.assert_not_called()
            for op in ("checkBand","installBand","previewBand","openBand"):
                self.assertFalse(update(dict(req,link_after=True),op)["ok"])
            self.assertFalse(update(dict(req,link_after="yes"))["ok"])
            self.assertFalse(update(dict(req,confirmed=False,link_after=True))["ok"])
            self.assertFalse(update(dict(req,observe_only=True))["ok"])
            peer.assert_called_once()
            approved=dict(req,link_after=True,observe_only=True)
            running.return_value=True
            self.assertEqual(update(approved.copy()).get("error"),"BUSY")
            peer.assert_called_once()
            running.return_value=False
            for defect in (dict(package="elsewhere"),dict(installed_version=None),dict(bundle_version=15),
                           dict(installed_version=8),dict(verification="listed_after_transfer"),dict(authenticated=False)):
                peer.return_value=dict(upgraded,**defect)
                self.assertEqual(update(approved.copy()).get("error"),"INSTALL_UNVERIFIED")
            join.assert_not_called()
            peer.reset_mock()
            peer.return_value=upgraded.copy()
            join.return_value=dict(authenticated=True,installed=True,link=dict(route="direct",running=True,state="LINKED"))
            result=update(approved.copy())
            self.assertTrue(result["ok"])
            self.assertEqual(result["link"]["route"],"direct")
            self.assertEqual(result["installed_version"],19)
            join.assert_called_once_with(dict(req,observe_only=True),join=True)
            self.assertEqual(peer.call_count,1)
            self.assertNotIn(req["auth_key"],json.dumps(result))
            # A failed launch cannot turn a successful write into a reason to send it again.
            peer.reset_mock()
            peer.return_value=upgraded.copy()
            join.side_effect=w.BandError("AUTH_FAILED")
            result=update(approved.copy())
            self.assertTrue(result["ok"])
            self.assertEqual(result["installed_version"],19)
            self.assertTrue(result["link_pending"])
            self.assertEqual(peer.call_count,1)
            self.assertNotIn("link",result)

    def test_only_verified_saved_update_may_resume_a_cached_windows_connection(self):
        from OrbitDesk.band.windows import Device
        dev=Device(123,False,True,True)
        req=dict(device_id=dev.identifier,auth_key="a"*32+".00000000007b",confirmed=True,link_after=True,pause_current=True)
        result=dict(authenticated=True,installed=True,package=w.PET_PACKAGE,bundle_version=w.PET_VERSION,
                    installed_version=w.PET_VERSION,verification="version_confirmed")
        success=dict(authenticated=True,installed=True,link=dict(route="direct",running=True,state="LINKED"))
        with patch.object(w.live,"start",return_value=success) as open_pet:
            self.assertIn("link",w.resume_updated_pet(result,req))
            self.assertEqual(open_pet.call_args.kwargs,dict(join=True,resume=True))
            self.assertNotIn("pause_current",open_pet.call_args.args[0])
            self.assertNotIn("link_after",open_pet.call_args.args[0])
            for other in (dict(req,auth_key="a"*32),dict(req,pause_current=False)):
                self.assertIn("link",w.resume_updated_pet(result,other))
                self.assertEqual(open_pet.call_args.kwargs,dict(join=True))
            open_pet.reset_mock()
            self.assertTrue(w.resume_updated_pet(result,dict(req,device_id="0"*16))["link_pending"])
            open_pet.assert_not_called()

    def test_windows_can_take_more_than_ten_seconds_to_release_after_sending(self):
        req=dict(device_id="a"*16,auth_key="b"*32,confirmed=True)
        success=dict(authenticated=True,installed=True,link=dict(route="direct",running=True,state="LINKED"))
        result=dict(authenticated=True,installed=True,package=w.PET_PACKAGE,bundle_version=w.PET_VERSION,
                    installed_version=w.PET_VERSION,verification="version_confirmed")
        with patch.object(w.live,"start") as join,patch.object(w.time,"sleep") as nap:
            join.return_value=success
            self.assertIn("link",w.resume_updated_pet(result.copy(),req))
            self.assertLessEqual(sum(c.args[0] for c in nap.call_args_list),.2)
            nap.reset_mock()
            join.side_effect=[w.BandError("DEVICE_BUSY")]*5+[success]
            self.assertIn("link",w.resume_updated_pet(result.copy(),req))
            self.assertGreater(sum(c.args[0] for c in nap.call_args_list),10)
            nap.reset_mock()
            join.side_effect=w.BandError("DEVICE_BUSY")
            self.assertTrue(w.resume_updated_pet(result.copy(),req)["link_pending"])
            self.assertLessEqual(sum(c.args[0] for c in nap.call_args_list),25)
            join.reset_mock()
            join.side_effect=w.BandError("AUTH_FAILED")
            self.assertTrue(w.resume_updated_pet(result.copy(),req)["link_pending"])
            self.assertEqual(join.call_count,1)

    def test_pack_selection_preempts_only_a_pending_or_running_face_test(self):
        with tempfile.TemporaryDirectory() as temp,patch.object(w.live,"FACE",Path(temp)/"face.json"),\
                patch.object(w.live,"running",return_value=True),patch.object(w.facepacks,"run") as choose:
            req=dict(action="choose",args=dict(id="amber-cat"))
            for current in ({"check":"start","at":43},{"state":"done","at":400},{}):
                w.live.save(w.live.FACE,current)
                choose.return_value={"selected":"amber-cat"}
                self.assertTrue(w.handle(req.copy())["ok"])
                after=w.live.load(w.live.FACE)
                if current.get("check"):self.assertEqual(after.get("check"),"stop")
                else:self.assertEqual(after,current)
            w.live.save(w.live.FACE,{"check":"start","at":23})
            choose.side_effect=w.facepacks.Invalid("invalid")
            self.assertFalse(w.handle(req.copy())["ok"])
            self.assertEqual(w.live.load(w.live.FACE)["check"],"start")

    def test_install_meter_only_wired_to_authorized_transfers(self):
        for op in ("installBand","updateBand","previewBand","checkBand","openBand"):
            events=[]
            def simulate(action,req,progress=None):
                if progress:progress(64,2016)
                return dict(approved=True)
            with patch.object(w,'band_exec',side_effect=simulate):
                req=dict(device_id="1"*16,auth_key="a"*32,confirmed=True)
                result=w.handle(dict(action=op,args=req),progress=lambda n,m:events.append((n,m)))
                self.assertTrue(result["ok"])
                self.assertEqual(events,[] if op in ("checkBand","openBand") else [(64,2016)])
                self.assertNotIn("a"*32,json.dumps(events))
                events.clear()
                bad=w.handle(dict(action=op,args=dict(req,confirmed=False)),progress=lambda n,m:events.append((n,m)))
                self.assertFalse(bad["ok"])
                self.assertFalse(events)

    def test_release_uses_generic_product_and_host_names(self):
        base=Path(__file__).parent
        for name in ("README.md","BUILD.md","band/README.md","faces/PROMPT.md","phone/README.md"):
            self.assertNotRegex((base/name).read_text("utf8"),"(?i)mimi|咪咪|米米|小咪|8352")
        build=(base/"build.ps1").read_text("utf8")
        self.assertNotIn("MimiSetup",build)
        for item in ("DotSetup.exe","DotVoice.exe","hanzi.json","base.txt","pypinyin-LICENSE.txt"):
            self.assertIn(item,build)
        self.assertEqual(w.HANDSET.name,"DotSetup.exe")
        self.assertIn("OrbitDeskDot",(base/"Desk.cs").read_text("utf8"))
        self.assertIn("choice.v2",(base/"pack.py").read_text("utf8"))
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name)
        for isolated in (patch.object(w.live,"WORK",self.base/"work.json"),
                         patch.object(w.live,"LOCK",self.base/"inactive.lock"),
                         patch.object(w.live,"STATUS",self.base/"health.json")):
            isolated.start()
            self.addCleanup(isolated.stop)

    def test_pinned_bundle_without_radio(self):
        d=w.handle({"action":"verifyPackage"})
        self.assertTrue(d["ok"])
        self.assertEqual((d["version"],d["package"]),(19,"com.local.orbitpet"))
        self.assertEqual((d["size"],d["blocks"]),(1872030,1944))
        self.assertFalse(d["writes"] or d["radio"])
        d=w.handle({"action":"verifyPreview"})
        self.assertTrue(d["ok"])
        self.assertEqual((d["version"],d["package"]),(15,"com.local.orbitpet"))
        self.assertEqual((d["size"],d["blocks"]),(1945435,2021))
        self.assertFalse(d["writes"] or d["radio"])

    def test_no_generic_commands(self):
        for action in ["openUrl","raw","dial","cmd","pair","uninstall","readfile","factoryReset"]:
            self.assertFalse(w.handle({"action":action})["ok"])

    def test_untrusted_packages_never_pass_to_transport(self):
        with patch.object(w,"band_exec") as run:
            for extra in [{},{"confirmed":True,"source":"foo.rpk"},{"confirmed":"yes"}]:
                args=dict(device_id="a"*16,auth_key="a"*32,**extra)
                self.assertFalse(w.handle({"action":"installBand","args":args})["ok"])
            run.assert_not_called()

    def test_device_and_authorization_are_not_retained(self):
        with patch.object(w,"band_exec",side_effect=w.BandError("test "+"c"*32)) as run:
            for action in ("installBand","openBand","checkBand"):
                args=dict(device_id="b"*16,auth_key="c"*32,confirmed=True)
                out=w.handle({"action":action,"args":args})
                self.assertFalse(out["ok"])
                self.assertNotIn("c"*32,json.dumps(out))
                self.assertEqual(run.call_args[0][1]["allow_session"],"SPP")

    def test_reply_wait_is_opt_in_and_validated(self):
        with patch.object(w.web,"HOME",self.base),patch.object(w,"SETTINGS",self.base/"settings.json"):
            basic=dict(key="none",keyword="你好星眸",autostart=False)
            extended=dict(basic,longReplyWait=True)
            self.assertEqual(w.validate_settings(extended),extended)
            for invalid in (1,180,"true",None,[],{}):
                with self.assertRaises(w.Refused):w.validate_settings(dict(basic,longReplyWait=invalid))
            for state in (basic,extended,dict(basic,longReplyWait=False)):
                w.SETTINGS.write_text(json.dumps(state),encoding="utf-8")
                self.assertEqual(w.read_settings(),extended if state.get('longReplyWait') else basic)
                self.assertNotIn('_invalid',w.web.settings())

    def test_settings_validation(self):
        with patch.object(w,"SETTINGS",self.base/"test.json"):
            for keyword in w.web.KWS:
                d=dict(key="none",keyword=keyword,autostart=False)
                self.assertTrue(w.handle(dict(action="settings",args=d))["ok"])
                self.assertEqual(json.loads(w.SETTINGS.read_text("utf8")),d)
            for k,v in [("keyword",".."),("key","command"),("autostart",1),("unknown",False)]:
                self.assertFalse(w.handle(dict(action="settings",args=dict(d,**{k:v})))["ok"])

    def test_fresh_and_legacy_wake_phrases(self):
        with patch.object(w.web,"HOME",self.base),patch.object(w,"SETTINGS",self.base/"settings.json"):
            self.assertEqual(w.read_settings()["keyword"],"你好星眸")
            self.assertNotIn("你好桌搭",w.web.KWS)
            for phrase in ("你好咪咪","你好青禾","小舟小舟","早安小星星","星眸你好","咪咪","大西瓜","你好"):
                doc=dict(key="none",keyword=phrase,autostart=False)
                self.assertTrue(w.handle(dict(action="settings",args=doc))["ok"])
                self.assertEqual(w.read_settings(),doc)
            for phrase in ("咪","好","你好@A","不支持123","请\n你好","明"*9,None,False,[]):
                self.assertFalse(w.handle(dict(action="settings",args=dict(doc,keyword=phrase)))["ok"])
            self.assertEqual(w.read_settings(),doc)
            self.assertTrue(w.handle(dict(action="settings",args=dict(doc,key="toggle")))["ok"])

    def test_optional_near_word_is_private_and_must_not_sound_identical(self):
        with patch.object(w.web,"HOME",self.base),patch.object(w,"SETTINGS",self.base/"settings.json"):
            doc=dict(key="none",keyword="你好青禾",nearWord="你好青松",autostart=False)
            self.assertTrue(w.handle(dict(action="settings",args=doc))["ok"])
            self.assertEqual(w.read_settings(),doc)
            for bad in (None,False,[],"","你","你好青禾","你好清河","你好青禾/xxx","你好AB?"):
                self.assertFalse(w.handle(dict(action="settings",args=dict(doc,nearWord=bad)))["ok"])
            self.assertTrue(w.handle(dict(action="settings",args=dict(doc,nearWord="你好 Dot")))["ok"])
            self.assertTrue(w.handle(dict(action="settings",args=doc))["ok"])
            self.assertFalse(w.handle(dict(action="settings",args=dict(doc,keyword="你好咪咪",nearWord="你好米米")))["ok"])
            self.assertEqual(w.read_settings(),doc)
            with patch.object(w,"status",return_value={"band":{"devices":[]},"dock":{},"settings":dict(doc)}):
                result=w.handle(dict(action="exportDiagnostics"))
                self.assertTrue(result["ok"])
                self.assertNotIn("nearWord",str(result))
                self.assertNotIn("你好青松",str(result))
            doc.pop("nearWord")
            self.assertTrue(w.handle(dict(action="settings",args=doc))["ok"])
            self.assertEqual(w.read_settings(),doc)

    def test_competitor_grammar_preserves_legacy_aliases_and_pending_custom_phrase(self):
        from OrbitDesk.voice.kws import Detector
        for word,near in (("你好青禾","你好青松"),("你好咪咪","你好小米")):
            detector=Detector(word,near_word=near)
            self.assertIn(word,detector.words)
            self.assertNotIn(near,detector.words)
            self.assertNotIn(near,detector.extra)
            self.assertIn("@IGNORE",detector.extra)
            if word=="你好咪咪":self.assertIn("你好米米",detector.words)
            for _ in range(2):
                self.assertFalse(detector.feed(bytes(32000)))
                detector.reset()
        for bad in ("你好清河","你好青禾","@INJECT","你好青松/xyz"):
            with self.assertRaises(ValueError):Detector("你好青禾",near_word=bad)

    def test_custom_wake_stays_active_across_stream_resets(self):
        from OrbitDesk.voice.kws import Detector
        try: detector=Detector("你好青禾")
        except (ValueError,KeyError): self.fail("a custom phrase needs a valid offline decoder")
        for _ in range(2):
            self.assertEqual(detector.words,{"你好青禾"})
            self.assertFalse(detector.feed(bytes(16000)))
            detector.reset()

    def test_history_stays_local(self):
        def session():
            return {"running":False,"previous_end":{"reason":"exit","at":12345,"ack":3}}
        with (patch.object(w,"band_exec",return_value={"devices":[]}),
              patch.object(w.audio,"snapshot",return_value={}),
              patch.object(w.station,"status",return_value={"state":"OFF"}),
              patch.object(w.live,"info",side_effect=session)):
            self.assertEqual(w.status()["band"]["link"]["previous_end"]["ack"],3)
            self.assertNotIn("previous_end",w.handle({"action":"exportDiagnostics"})["report"]["band"]["link"])

    def test_redacted_diagnostics(self):
        safe={"devices":[dict(paired=False,connected=True,name="unknown",device_id="secret")]}
        with patch.object(w,"band_exec",return_value=safe),patch.object(w.audio,"snapshot",return_value={}),patch.object(w.station,"status",return_value={"text":"secret","state":"OFF"}):
            out=w.handle({"action":"exportDiagnostics"})
            self.assertTrue(out["ok"])
            for term in ("device_id","name","secret","keyword"):
                self.assertNotIn(term,json.dumps(out))

    def test_selection_available_to_local_home_but_never_exported(self):
        with (tempfile.TemporaryDirectory() as temp,patch.object(w,"band_exec",return_value={"devices":[]}),
              patch.object(w.docks,"chosen",return_value=None),patch.object(w,"read_settings",return_value={}),
              patch.object(w.station,"status",return_value={}),patch.object(w.live,"info",return_value={"running":False}),
              patch.dict(w.os.environ,LOCALAPPDATA=temp)):
            src=Path(temp)/"OrbitDesk"/"faces"/"selected.txt"
            src.parent.mkdir(parents=True)
            for value,expected in [("amber-cat","amber-cat"),("my-desk-1","my-desk-1"),
                                   ("../file",None),("a"*41,None),("con",None),("",None)]:
                src.write_text(value,"ascii")
                self.assertEqual(w.status().get("selected_pack"),expected)
                self.assertNotIn("selected_pack",w.status(export=True))

    def test_status_proves_voice_freshness_without_sending_local_clock(self):
        sample={"state":"LOCAL_KEYWORD","at":90,"running":True,"web":True,
                "key_action":"call","key_status":"READY","setup":{"page":11,"ready":13,"extra":"ignore"}}
        with (patch.object(w,"band_exec",return_value={"devices":[]}),
              patch.object(w.docks,"chosen",return_value=None),
              patch.object(w,"read_settings",return_value={}),
              patch.object(w.station,"status",return_value=sample),
              patch.object(w.time,"time",return_value=100.25)):
            for stamp,fresh in ((90,True),(84,True),(83,False),(101,False),(True,False),
                                (None,False),("88",False)):
                sample["at"]=stamp
                v=w.status()["voice"]
                self.assertIs(v["fresh"],fresh)
                self.assertNotIn("at",v)
                self.assertEqual(v["key_status"],"READY" if fresh else "OFF")
                self.assertEqual(v["setup"],dict(page=11,ready=13) if fresh else {})
            for phase in ("DOCK_OFFLINE","LOCKED","KEYWORD","DIALING","SPEAKING"):
                sample.update(at=90,state=phase)
                self.assertEqual(w.status()["voice"]["setup"],{})
            sample.update(at=100,disabled=True)
            self.assertIs(w.status()["voice"]["fresh"],False)
            sample.update(disabled=False,running=False)
            self.assertIs(w.status()["voice"]["fresh"],False)

    def test_hangup_ttl_is_relative_and_never_restarts(self):
        sample=dict(state="LOCAL_KEYWORD",running=True,at=100,web=True,face_ended_at=99.5,
                    attempt=dict(ui=51,duplex=90,finish=1200,result="ENDED"))
        with (patch.object(w,"band_exec",return_value={"devices":[]}),
              patch.object(w.docks,"chosen",return_value=None),
              patch.object(w,"read_settings",return_value={}),
              patch.object(w.station,"status",return_value=sample),
              patch.object(w.time,"time",return_value=100.25) as clock):
            voice=w.status()["voice"]
            self.assertEqual(voice["expression"],"done")
            self.assertEqual(voice["expression_ms"],2050)
            self.assertNotIn("face_ended_at",voice)
            clock.return_value=102.4
            self.assertNotIn("expression",w.status()["voice"])
            sample.update(state="DOCK_OFFLINE")
            self.assertEqual(w.status()["voice"]["expression"],"interrupted")

    def test_call_trace_exposes_only_bounded_numbers_and_known_results(self):
        bad={"state":"OFF","attempt":{"dial":112,"capture":True,"ui":114,"duplex":-2,"signal":1200000,
             "finish":2412,"result":"secret","unknown":"secret","snippet":"text"}}
        with patch.object(w,"band_exec",return_value={"devices":[]}),patch.object(w.audio,"snapshot",return_value={}),patch.object(w.station,"status",return_value=bad):
            out=w.handle({"action":"exportDiagnostics"})
            self.assertTrue(out["ok"])
            self.assertEqual(out["report"]["voice"]["attempt"],{"dial":112,"ui":114,"finish":2412})
            self.assertNotIn("secret",json.dumps(out))
            bad["attempt"]="not a record"
            self.assertEqual(w.status()["voice"]["attempt"],{})

    def test_block_web_session_before_binding(self):
        with patch.object(w.web,"BIND",self.base/"unset"),patch.object(w.web,"Pipe") as pipe:
            self.assertEqual(w.web.probe()["state"],"NOT_BOUND")
            self.assertFalse(w.handle({"action":"start"})["ok"])
            pipe.assert_not_called()

    def test_local_binding_flags_do_not_expose_nickname_and_unbind_blocks_legacy(self):
        home=self.base/"OrbitDesk"
        with patch.object(w.web,"HOME",home):
            self.assertFalse(w.web.BIND.is_file())
            (self.base/"OrbitMimi").mkdir()
            (self.base/"OrbitMimi"/"mimi.v1").touch()
            self.assertTrue(w.web.BIND.is_file())
            (home/"Dot").mkdir(parents=True)
            (home/"Dot"/"choice.v2").touch()
            (home/"Dot"/"unbound").touch()
            self.assertFalse(w.web.BIND.is_file())

    def test_no_desktop_call_fallback_in_standalone_when_binding_is_removed(self):
        s=w.station
        report=s.Report()
        with patch.object(w.web,"HOME",self.base/"OrbitDesk"),patch.object(w.sys,"frozen",True,create=True),patch.object(s,"listen") as listen,patch.object(s,"OFF") as off,patch.object(s,"HANDOFF") as handoff,patch.object(s.call,"snapshot",return_value={}),patch.object(s.local,"native_busy",return_value=False),patch.object(s,"delay"):
            handoff.exists.return_value=False
            off.exists.side_effect=[False,True]
            with patch.object(s.Report,"mark",autospec=True) as mark:
                s.standby(report)
                self.assertTrue(any(c.args[1]=="NOT_BOUND" for c in mark.call_args_list))
            listen.assert_not_called()
            self.assertFalse(hasattr(s,"prepare"))

    def test_web_meter_must_prove_correct_route(self):
        sample=dict(dock_mics=1,dock_speakers=1,ok=True,unlocked=True,dock_roles=0,dock_capture=True,
                    dock_render=True,dock_audible=True,other_capture=False,other_render=False,
                    foreign_capture=False,foreign_render=False)
        self.assertTrue(w.web.safe(sample))
        self.assertTrue(w.web.safe(dict(sample,dock_roles=7)))
        for key,val in (("dock_roles",8),("foreign_render",True),("other_capture",True),
                        ("unlocked",False),("dock_speakers",2),("ok",False)):
            self.assertFalse(w.web.safe(dict(sample,**{key:val})))

if __name__=="__main__":unittest.main()
