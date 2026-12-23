"""Local-only integrations. No account, real user config, device or audio."""
import io
import tempfile
import unittest
from unittest.mock import patch
import json
from pathlib import Path
import tomllib

from OrbitDesk import worker as w
from OrbitDesk import live


def rpc(method,params=None,key=1):
    message={"jsonrpc":"2.0","method":method}
    if key is not None:message["id"]=key
    if params is not None:message["params"]=params
    return message


def tool(name,args):
    return rpc("tools/call",{"name":name,"arguments":args})


class EventTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        self.last=self.root/"work.json"
        self.init=rpc("initialize",{"protocolVersion":"2025-11-25","capabilities":{},
            "clientInfo":{"name":"local-tests","version":"1"}})
        self.ready=rpc("notifications/initialized",key=None)
        self.addCleanup(patch.stopall)
        for item in (patch.object(w.web,"HOME",self.root),patch.object(live,"WORK",self.last,create=True),
                     patch.object(live,"LOCK",self.root/"inactive.lock"),patch.object(live,"STATUS",self.root/"health.json"),
                     patch.object(w,"SETTINGS",self.root/"settings.json")):item.start()

    def settings(self,enabled=True):
        d={"keyword":"你好星眸","key":"none","autostart":False,"workEvents":enabled}
        result=w.handle({"action":"settings","args":d})
        self.assertTrue(result["ok"])

    def talk(self,*requests,init=True):
        api=getattr(w,"events",None)
        self.assertIsNotNone(api,"missing local, read-limited MCP")
        rows=[self.init,self.ready] if init else []
        rows.extend(requests)
        data=b"".join((r if isinstance(r,bytes) else json.dumps(r).encode())+b"\n" for r in rows)
        out=io.BytesIO()
        api.serve(io.BytesIO(data),out)
        return [json.loads(x) for x in out.getvalue().splitlines()]

    def test_protocol_and_surface(self):
        init,tools,pong=self.talk(rpc("tools/list"),rpc("ping",key=0))
        self.assertEqual(init["result"]["protocolVersion"],"2025-11-25")
        self.assertEqual(set(init["result"]["capabilities"]),{"tools"})
        self.assertEqual(pong,dict(jsonrpc="2.0",id=0,result={}))
        self.assertEqual({t["name"] for t in tools["result"]["tools"]},{"orbit_status","orbit_face","orbit_hook","orbit_devices","orbit_latest"})
        for t in tools["result"]["tools"]:self.assertFalse(t["inputSchema"]["additionalProperties"])

    def test_invalid_transport_and_sensitive_fields_do_not_get_forwarded(self):
        mark="never log this"
        seq=[b"{bad",b"x"*40000,rpc("made/up"),tool("orbit_hook",dict(event="PreToolUse",prompt=mark)),
            tool("orbit_face",dict(state=mark)),tool("dial",{}),tool("install",{}),rpc("ping")]
        out=self.talk(*seq)
        self.assertNotIn(mark,str(out))
        self.assertFalse(self.last.exists())
        for result in out[1:-1]:self.assertTrue("error" in result or result["result"].get("isError"))
        self.assertEqual(out[-1]["result"],{})
        self.assertIn("error",self.talk(tool("orbit_hook",{"event":"Stop"}),init=False)[0])

    def test_default_off_never_dials_or_writes_until_opted_in(self):
        with patch.object(w.web,"dial") as dial,patch.object(w.audio,"snapshot") as mic,patch.object(w,"band_exec") as band:
            result=self.talk(tool("orbit_hook",{"event":"PreToolUse"}),tool("orbit_status",{}),tool("orbit_face",{"state":"done"}))
            self.assertFalse(self.last.exists())
            self.assertEqual(json.loads(result[1]["result"]["content"][0]["text"]),{})
            self.assertTrue(result[-1]["result"]["isError"])
            self.assertNotIn("keyword",str(result));self.assertNotIn("device_id",str(result))
            dial.assert_not_called();mic.assert_not_called();band.assert_not_called()

    def test_minimal_events_no_raw_arguments_no_stale_face(self):
        self.settings(True)
        with patch.object(live,"running",return_value=True):
            for event,state in [("UserPromptSubmit","thinking"),("PreToolUse","working"),("PostToolUse","thinking"),
                    ("PermissionRequest","waiting"),("Stop","done"),("Interrupt","interrupted")]:
                result=self.talk(tool("orbit_hook",{"event":event}))[-1]["result"]
                self.assertEqual(result["content"],[{"type":"text","text":"{}"}])
                note=json.loads(self.last.read_text("utf8"))
                self.assertEqual(set(note),{"state","at"})
                self.assertEqual(note["state"],state)
                now=note["at"]
                self.assertEqual(live.desired(now,{},{"state":"LOCAL_KEYWORD","at":now},note),state)
                self.assertEqual(live.desired(now,{},{"state":"SPEAKING","at":now,"web":True,
                    "attempt":dict(ui=1,duplex=2,signal=3)},note),"working")
                self.assertEqual(live.desired(now,{"state":"idle","at":now},{},note),"idle")
                self.assertEqual(live.desired(now+181,{},{},note),"idle")
                self.assertEqual(live.desired(now-2,{},{},note),"idle")
            self.settings(False)
            self.assertFalse(self.last.exists())

    def test_configuration_has_static_arguments_only_and_no_user_files(self):
        entry=r"C:\Users\Example Name\OrbitDesk\engine\OrbitWorker.exe"
        api=getattr(w,"events",None)
        self.assertIsNotNone(api)
        text=api.configuration(entry)
        self.assertNotIn("$",text)
        data=tomllib.loads(text)
        self.assertEqual(data["mcp_servers"]["orbit_desk"]["command"],entry)
        self.assertEqual(data["mcp_servers"]["orbit_desk"]["args"],["--mcp"])
        for event in ["UserPromptSubmit","PreToolUse","PostToolUse","PermissionRequest","Stop","Interrupt"]:
            hook=data["hooks"][event][0]["hooks"][0]
            self.assertEqual(hook["server"],"orbit_desk")
            self.assertEqual(hook["tool"],"orbit_hook")
            self.assertEqual(hook["type"],"mcp_tool")
            self.assertEqual(hook["input"],{"event":event})
        self.assertFalse(list(self.root.iterdir()))

    def test_desktop_config_is_preview_only_never_overwrites_the_users_config(self):
        entry=r"C:\Programs\Orbit Desk\engine\OrbitWorker.exe"
        with patch.object(w,"FROZEN",True),patch.object(w.sys,"executable",entry):
            preview=w.handle({"action":"codexConfig"})
            self.assertTrue(preview['ok'])
            self.assertEqual(tomllib.loads(preview["toml"])["mcp_servers"]["orbit_desk"]["command"],entry)
            self.assertFalse(w.handle({"action":"codexConfig","args":{"source":".."}})["ok"])
            self.assertFalse(list(self.root.iterdir()))

    def test_mcp_never_claims_a_live_hold_from_a_previous_receipt(self):
        healthy=dict(running=True,state="ACK",frames=124,version=9,light="held",ack=10,
                     fresh=True,last_event="beat",receipt_age=1,advancing=True)
        def inspect(fields):
            with patch.object(live,"info",return_value=fields):
                reply=self.talk(tool("orbit_status",{}))[-1]["result"]
                return json.loads(reply["content"][0]["text"])
        self.assertTrue(inspect(healthy)["keep_request"])
        for change in (dict(fresh=False),dict(running=False),dict(state="OFF"),dict(state="SENT"),
                       dict(state="RECOVERING"),dict(last_event="hide"),dict(last_event="gap"),
                       dict(last_event="exit"),dict(ack=False),dict(ack=0),dict(fresh=1)):
            with self.subTest(change=change):
                out=inspect(dict(healthy,**change))
                self.assertFalse(out["keep_request"])
                self.assertFalse(out["confirmed"])
                self.assertFalse(out["screen_verified"])
        out=inspect(dict(healthy,light="failed"))
        self.assertTrue(out["confirmed"])
        self.assertFalse(out["keep_request"])

    def test_mcp_exposes_response_totals_but_no_face_names_or_unknown_fields(self):
        data=dict(running=True,state="ACK",frames=124,version=9,light="held",ack=10,
                  fresh=True,last_event="beat",receipt_age=1,advancing=True,
                  responses=dict(count=2,recent_ms=342,max_ms=552,private="never send"))
        with patch.object(live,"info",return_value=data):
            def read():
                result=self.talk(tool("orbit_status",{}))[-1]["result"]
                return json.loads(result["content"][0]["text"])
            out=read()
            self.assertEqual(out['responses'],dict(count=2,recent_ms=342,max_ms=552))
            self.assertTrue(out['advancing'])
            self.assertEqual(out['receipt_age'],1)
            data['responses']['recent_ms']=553
            data['receipt_age']="never send"
            data['advancing']=1
            out=read()
            self.assertNotIn("never send",str(out))
            self.assertIsNone(out.get('responses'))
            self.assertIsNone(out.get('receipt_age'))
            self.assertFalse(out['advancing'])

    def test_preview_failure_is_reported_if_the_file_cannot_be_replaced(self):
        self.settings(True)
        view=self.root/"temporary-face.json"
        with (patch.object(live,"FACE",view),patch.object(live,"running",return_value=True),
              patch.object(live.os,"replace",side_effect=PermissionError),patch.object(live.time,"sleep")):
            reply=self.talk(tool("orbit_face",dict(state="done")))[-1]["result"]
            self.assertTrue(reply["isError"])
            self.assertNotIn("queued",str(reply))
            self.assertFalse(view.exists())
            self.assertEqual(list(self.root.glob("temporary-face.*.tmp")),[])

    def test_readonly_link_report_is_whitelisted_even_when_connected(self):
        status={"state":"ACK","running":True,"frames":124,"version":9,"light":"held","ack":10,
                "device":"do-not-leak","voice":{},"address":"do-not-leak","auth_key":"do-not-leak"}
        with patch.object(live,"info",return_value=status):
            answer=self.talk(tool("orbit_status",{}))[-1]["result"]
            self.assertNotIn("do-not-leak",str(answer))
            self.assertFalse(json.loads(answer["content"][0]["text"])["screen_verified"])

if __name__=="__main__":unittest.main()
