"""Contract between the paired app, the Windows link and read-only clients."""
import json
import os
import subprocess
import sys
import time
import unittest
from unittest.mock import patch
import tempfile
from pathlib import Path
from OrbitDesk import receipts as r,live,observations as api
from OrbitDesk.band import link,BandError
from OrbitDesk import test_observations as http_tests


def reply(**fields):
    msg=dict(orbit="ack",event="state",state="idle",v=10,build=17,light="held",skin=0,
             assets=1,sense="off",**{k:1 for k in link.COUNTS})
    msg.update(fields)
    return link.diagnostics(json.dumps(msg).encode("utf8"))


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.name="Local\\OrbitDesk-test-"+r.new_id()
        self.book=r.Direct(self.name)
        self.addCleanup(self.book.close)
    def test_confirm_only_exact_new_command(self):
        b=self.book
        k=b.receive("thinking","preview")
        k2=b.receive("thinking","preview")
        self.assertNotEqual(k,k2)
        self.assertEqual(b.command(k)["stage"],"bridge_received")
        b.observe(reply(cid=k,state="thinking"))
        self.assertTrue(b.transmitted(k,"thinking"))
        for opts in [dict(build=16,cid=k),dict(cid=k,state="idle"),dict(cid=k,event="beat"),
                     dict(cid=k+"0"),dict(cid=k2),dict(cid=k,sense="on",event="light"),{}]:
            b.observe(reply(**dict({"state":"thinking"},**opts)))
            self.assertEqual(b.command(k)["stage"],"sent_to_band")
        b.observe(reply(cid=k,state="thinking"))
        self.assertEqual(b.command(k)["stage"],"device_confirmed")
        self.assertEqual(b.command(k2)["stage"],"bridge_received")
        self.assertIsNone(b.command(k)["displayed_face"])
    def test_motion_has_separate_provenance_and_no_raw_samples(self):
        b=self.book
        k=b.receive("thinking","sync")
        b.transmitted(k,"thinking")
        now=int(time.time()*1000)
        event=dict(gesture="shake",gestureAt=now,event="beat",state="thinking",sense="listening",cid=k,x=9,other="PRIVATE")
        for opts in [dict(build=16),dict(gesture="turn"),dict(gestureAt=True),dict(event="state"),
                     dict(gestureAt=-1),dict(state="done"),dict(sense="off")]:
            b.observe(reply(**dict(event,**opts)))
            self.assertIsNone(b.motion)
        b.observe(reply(**event))
        first=b.motion.copy()
        b.observe(reply(**event))
        self.assertEqual(b.motion,first)
        self.assertEqual(first["action"],"shake")
        self.assertEqual(b.command(k)["stage"],"sent_to_band")
        self.assertNotIn("PRIVATE",json.dumps(first))
        self.assertNotIn("x",first)
        b.observe(reply(**dict(event,gesture="tap",state="done",seq=2)))
        self.assertEqual(b.motion["action"],"tap")
        self.assertNotEqual(first["id"],b.motion["id"])
    @unittest.skipUnless(os.name=="nt","Windows mapping")
    def test_same_user_local_read_and_closed_session(self):
        b=self.book
        for i in range(70):k=b.receive("done","preview")
        b.transmitted(k,"done")
        b.observe(reply(cid=k,state="done"))
        code="from OrbitDesk.receipts import snapshot; import sys,json; b=snapshot(sys.argv[1]); print(len(b.recent()),b.command()['id'],b.command()['stage'])"
        self.assertEqual(subprocess.check_output([sys.executable,"-B","-c",code,self.name],
            creationflags=subprocess.CREATE_NO_WINDOW).decode().strip(),"64 "+k+" device_confirmed")
        self.assertFalse(r.snapshot(self.name+"-foreign").recent())
        b.close()
        self.assertIsNone(r.snapshot(self.name).command())
    def test_no_reflection_or_stale_mapping(self):
        b=self.book
        k=b.receive("idle","sync")
        b.rows[k].update(unexpected="PRIVATE",displayed_face="done",screen_verified=True,device_reported_face="PRIVATE")
        b.transmitted(k,"idle")
        answer=r.snapshot(self.name).command()
        self.assertNotIn("PRIVATE",str(answer))
        if answer:
            self.assertFalse(answer["screen_verified"])
            self.assertIsNone(answer["displayed_face"])
        self.assertIsNone(r.parse_snapshot(b'{}').command())
        self.assertIsNone(r.parse_snapshot(b'x'*70001).command())
        self.assertIsNone(r.parse_snapshot(b'{"rows":[{"face":"PRIVATE"}]}').command())
    def test_same_preview_gets_a_fresh_id_within_one_session(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(live,"running",return_value=True),\
                patch.object(live,"FACE",Path(tmp)/"face.json"),patch.object(live,"STOP",Path(tmp)/"stop"),\
                patch.object(live,"WORK",Path(tmp)/"work"),patch.object(live.web,"HOME",Path(tmp)),\
                patch.object(live.station,"STATUS",Path(tmp)/"voice"),patch.object(live,"MOTION",Path(tmp)/"motion"):
            feed=live.FaceFeed()
            feed.command_book=self.book
            feed.build=17
            for key in [1,2]:
                p=live.preview("idle")
                self.assertTrue(r.valid(p.get("id")))
                self.assertEqual(json.loads(feed.readline(256))["state"],"idle")
                self.assertEqual(feed.command_meta[0],p["id"])
                self.assertEqual(self.book.command()["source"],"preview")
            self.assertEqual(len(self.book.rows),2)
    def test_shake_only_reports_completion_for_the_new_build(self):
        event=dict(build=19,gesture="shake",gestureAt=int(time.time()*1000),
                   event="beat",state="done",sense="listening",seq=9)
        for patchdata in [dict(gesture="tap"),dict(state="thinking"),dict(build=18),dict(sense="off"),dict(build=20)]:
            self.assertNotIn("gesture",reply(**dict(event,**patchdata)))
        d=reply(**event)
        self.assertEqual(d["gesture"],"shake")
        self.book.observe(d)
        self.assertEqual(self.book.motion["local_face"],"done")
        self.assertFalse(self.book.motion["screen_verified"])
    def test_sensitivity_and_busy_state_are_explicit_and_scoped(self):
        with tempfile.TemporaryDirectory() as root,patch.object(live,"MOTION",Path(root)/"motion"),patch.object(live,"info") as info:
            info.return_value=dict(running=True,state="ACK",fresh=True,route="direct",version=17,sense="listening")
            with self.assertRaises(BandError):live.set_motion(True,2)
            info.return_value["version"]=18
            for value in (True,False,-1,3,"1",1.0):
                with self.assertRaises(BandError):live.set_motion(True,value)
            for value in (0,1,2):
                self.assertTrue(live.set_motion(True,value)["queued"])
                self.assertEqual(live.load(live.MOTION),dict(enabled=True,level=value))
            self.assertTrue(live.set_motion(False)["queued"])
            self.assertFalse(live.MOTION.exists())
    def test_patch_keeps_motion_out_of_call_and_explicit_preview(self):
        with tempfile.TemporaryDirectory() as root,patch.object(live,"running",return_value=True),\
                patch.object(live,"FACE",Path(root)/"preview"),patch.object(live,"STOP",Path(root)/"stop"),\
                patch.object(live,"WORK",Path(root)/"work"),patch.object(live.web,"HOME",Path(root)),\
                patch.object(live.station,"STATUS",Path(root)/"voice"),patch.object(live,"MOTION",Path(root)/"motion"),\
                patch.object(live.web,"settings",return_value={"workEvents":True}):
            feed=live.FaceFeed()
            feed.command_book=self.book
            feed.build=19
            live.save(live.MOTION,dict(enabled=True,level=2))
            live.signal("thinking",time.time())
            with patch.object(feed.dock,"offline",return_value=False):
                self.assertEqual(json.loads(feed.readline(256))["state"],"thinking")
                self.assertEqual(feed.command_meta[1:],(True,2,True))
                live.save(live.station.STATUS,dict(state="LISTENING",at=time.time(),web=True,attempt=dict(dial=5,capture=17,ui=41,duplex=53)))
                feed.current()
                self.assertFalse(feed.motion_free)
                live.save(live.station.STATUS,{})
                live.preview("thinking")
                self.assertEqual(json.loads(feed.readline(256))["state"],"thinking")
                self.assertEqual(feed.command_meta[1:],(True,2,False))
            self.assertEqual(reply(build=18,cid="0111222233334444")["cid"],"0111222233334444")
            self.assertEqual(reply(build=19,cid="0111222233334444")["cid"],"0111222233334444")
            self.assertNotIn("cid",reply(build=20,cid="0111222233334444"))
    def test_motion_survives_rejoin_only_for_the_original_direct_band(self):
        ident,other="1"*16,"2"*16
        with (tempfile.TemporaryDirectory() as tmp,patch.object(live,"HOME",Path(tmp)),
              patch.object(live,"MOTION",Path(tmp)/"motion.json"),patch.object(live,"STATUS",Path(tmp)/"health.json"),
              patch.object(live,"info") as status):
            status.return_value=dict(running=True,state="ACK",fresh=True,route="direct",version=19,sense="off")
            def join(owner,build=19,sense="off"):
                live.MOTION.unlink(missing_ok=True)
                mark=live.update_marker(owner)
                live.save(live.STATUS,dict(handoff=mark))
                live.bind_motion(owner,mark,build,sense)
                return live.motion_selection(mark)
            self.assertFalse(join(ident).get("enabled"))
            self.assertTrue(live.set_motion(True,2)["remembered"])
            self.assertEqual(live.motion_selection(),dict(enabled=True,level=2))
            self.assertEqual(live.load(live.motion_file(ident)),dict(enabled=True,level=2))
            self.assertFalse(join(other).get("enabled"))
            self.assertTrue(live.set_motion(True,0)["remembered"])
            self.assertEqual(join(ident),dict(enabled=True,level=2))
            self.assertEqual(join(ident,18),dict(enabled=True,level=2))
            # A legacy unscoped file is still readable for display only.
            live.save(live.MOTION,dict(enabled=True,level=0))
            mark=live.load(live.STATUS)["handoff"]
            self.assertFalse(live.motion_selection(mark).get("enabled"))
            self.assertEqual(live.motion_selection(mark,legacy_view=True),dict(enabled=True,level=0))
            self.assertFalse(join(ident,16).get("enabled"))
            self.assertFalse(join(ident,19,None).get("enabled"))
            self.assertEqual(join(ident),dict(enabled=True,level=2))
            self.assertTrue(live.set_motion(False)["remembered"])
            self.assertEqual(join(ident),dict(enabled=False,level=2))
            self.assertTrue(live.set_motion(True)["remembered"])
            self.assertEqual(join(ident),dict(enabled=True,level=2))
            self.assertEqual(join(other),dict(enabled=True,level=0))
            self.assertFalse(live.motion_selection(live.update_marker(ident)).get("enabled"))
            live.save(live.STATUS,dict(handoff=live.update_marker(other)))
            self.assertFalse(live.motion_selection().get("enabled"))
            with self.assertRaises(BandError):live.set_motion(True,2)
            self.assertEqual(join(other),dict(enabled=True,level=0))
            for bad in (dict(enabled=1,level=2),dict(enabled=True,level=3),dict(enabled=True,level=True),
                        dict(enabled=True),dict(enabled=True,level=2,unknown="wrong")):
                live.save(live.motion_file(ident),bad)
                self.assertFalse(join(ident).get("enabled"))
            with self.assertRaises(BandError):live.motion_file("../other")

    def test_legacy_selection_can_be_migrated_without_changing_a_running_link(self):
        from OrbitDesk.band.windows import Device
        old=Device(123,False,True,True)
        with (tempfile.TemporaryDirectory() as tmp,patch.object(live,"HOME",Path(tmp)),patch.object(live,"running",return_value=True),
              patch.object(live,"MOTION",Path(tmp)/"motion.json"),patch.object(live,"STATUS",Path(tmp)/"health.json"),
              patch("OrbitDesk.band.windows.paired_devices",return_value=[old,Device(456,False,True,True)])):
            live.save(live.STATUS,dict(handoff=live.update_marker(old.identifier),ack=9,route="direct",state="ACK",version=19))
            live.save(live.MOTION,dict(enabled=True,level=0))
            initial=live.MOTION.read_bytes()
            self.assertTrue(live.migrate_motion())
            self.assertEqual(live.MOTION.read_bytes(),initial)
            self.assertEqual(live.load(live.motion_file(old.identifier)),dict(enabled=True,level=0))
            self.assertEqual(len(list(Path(tmp).glob("gesture-*.json"))),1)
            live.save(live.motion_file(old.identifier),dict(enabled=False,level=1))
            self.assertFalse(live.migrate_motion())
            self.assertEqual(live.load(live.motion_file(old.identifier)),dict(enabled=False,level=1))

    def test_settings_only_active_v1_and_explicit(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(live,"MOTION",Path(tmp)/"motion"),\
                patch.object(live,"info") as status:
            base=dict(running=True,state="ACK",fresh=True,route="direct",version=17,sense="off")
            for patchdata in ({"running":False},{"version":16},{"route":"phone"},{"sense":None},{"fresh":False}):
                status.return_value=dict(base,**patchdata)
                with self.assertRaises(BandError):live.set_motion(True)
            status.return_value=base
            for invalid in [1,None,{},"yes"]:
                with self.assertRaises(BandError):live.set_motion(invalid)
            self.assertTrue(live.set_motion(True)["queued"])
            self.assertTrue(live.MOTION.exists())
            status.return_value=dict(base,fresh=False)
            self.assertTrue(live.set_motion(False)["queued"])
            self.assertFalse(live.MOTION.exists())


class ReadRoutes(unittest.TestCase):
    setUp=http_tests.ReadOnly.setUp
    tearDown=http_tests.ReadOnly.tearDown
    request=http_tests.ReadOnly.request
    @unittest.skipUnless(os.name=="nt","Windows mapping")
    def test_listening_server_before_link_both_clients_and_release(self):
        from OrbitDesk.events import call_tool
        def fetch(path):
            code,raw=self.request(path)
            self.assertEqual(code,200)
            return json.loads(raw)
        def latest():
            result=call_tool("orbit_latest",{})
            self.assertFalse(result["isError"])
            return json.loads(result["content"][0]["text"])
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ,LOCALAPPDATA=td):
            self.assertIsNone(fetch("/commands/latest")["command"])
            self.assertIsNone(latest()["event"])
            script="""from OrbitDesk.receipts import Direct
import sys, time
b=Direct()
k=b.receive('done','preview')
b.transmitted(k,'done')
b.observe(dict(event='state',state='done',cid=k,v=10,build=17))
b.gesture('tap',int(time.time()*1000),'done',35)
b.publish()
print(k,flush=True)
input()
b.close()
"""
            with subprocess.Popen([sys.executable,"-B","-c",script],creationflags=subprocess.CREATE_NO_WINDOW,
                                  stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as p:
                try:
                    key=p.stdout.readline().strip()
                    self.assertTrue(r.valid(key))
                    http=fetch("/commands/"+key)["command"]
                    self.assertEqual(http["stage"],"device_confirmed")
                    self.assertEqual(http,latest()["command"])
                    self.assertEqual(latest()["event"],fetch("/events/latest")["event"])
                    self.assertEqual(latest()["event"]["action"],"tap")
                finally:p.communicate("\n",timeout=10)
            self.assertIsNone(fetch("/commands/latest")["command"])
            self.assertIsNone(latest()["command"])
            self.assertIsNone(latest()["event"])
            self.assertFalse(list(Path(td).iterdir()))

    def test_query_is_local_and_read_only(self):
        b=r.Journal()
        k=b.received("done","sync")
        with patch.object(r,"snapshot",return_value=b):
            for path in ["/commands","/commands/latest","/commands/"+k,"/events/latest"]:
                self.assertEqual(self.request(path)[0],200)
                self.assertEqual(self.request(path,verb="POST")[0],405)
                self.assertEqual(self.request(path,{"Origin":"https://example.org"})[0],403)
                self.assertEqual(self.request(path+"?other")[0],404)
            self.assertEqual(json.loads(self.request("/commands/"+k)[1])["command"]["stage"],"bridge_received")
            self.assertEqual(self.request("/commands/0")[0],404)
            self.assertIn("command",json.loads(self.request("/health")[1])["api"])
            self.assertEqual(self.n,0)
