"""Never elect a coincidentally similar speaker or a different owner's dock."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, Mock
from OrbitDesk import worker as w
from OrbitDesk import docks

A="65fe3cd2"*4
B="eb450c80"*4


class DockChoice(unittest.TestCase):
    def setUp(self):
        t=TemporaryDirectory();self.addCleanup(t.cleanup)
        self.home=Path(t.name)/"OrbitDesk";self.home.mkdir()
        for ctx in (patch.object(w.web,"HOME",self.home),
                    patch.object(w.station,"ROOT",self.home/"station"),
                    patch.object(w.station,"LOCK",self.home/"station"/"lock"),
                    patch.dict(os.environ,{"ORBIT_DOCK_SUFFIX":"FA11","ORBIT_DOCK_PIN":B}),
                    patch.object(docks,"read_inventory",return_value=[
                        {"suffix":"8352","pin":A,"state":"offline"},
                        {"suffix":"01AF","pin":B,"state":"online"}])):
            obj=ctx.start();self.addCleanup(ctx.stop)
            if isinstance(obj,Mock):self.listed=obj

    def attempt(self,**args):
        return w.handle({"action":"selectDock","args":args})

    def test_clean_install_never_assumes_a_dock_or_trusts_environment(self):
        self.assertIsNone(docks.configure(self.home))
        self.assertEqual(os.environ.get("ORBIT_DOCK_SUFFIX",""),"")
        self.assertEqual(os.environ.get("ORBIT_DOCK_PIN",""),"")
        self.assertFalse(docks.chosen(self.home))
        with patch.object(w,"FROZEN",True),patch.object(w.subprocess,"Popen") as proc:
            for op in ["start","setupDot","reconnect"]:
                self.assertEqual(w.handle({"action":op})["error"],"CHOOSE_DOCK")
            proc.assert_not_called()

    def test_only_paired_unambiguous_complete_devices_with_confirmation(self):
        self.assertFalse(self.attempt(suffix="8352")["ok"])
        self.assertFalse(self.attempt(suffix="8352",confirmed=1)["ok"])
        self.assertFalse(self.attempt(suffix="0ABC",confirmed=True)["ok"])
        self.assertFalse(self.attempt(suffix="01AF",confirmed=True,pin=A)["ok"])
        self.assertFalse(self.attempt(suffix="01AF\n",confirmed=True)["ok"])
        self.listed.return_value.append({"suffix":"01AF","pin":A,"state":"offline"})
        self.assertEqual(self.attempt(suffix="01AF",confirmed=True)["error"],"DOCK_AMBIGUOUS")
        self.listed.return_value=[{"suffix":"8352","pin":A,"state":"incomplete"}]
        self.assertFalse(self.attempt(suffix="8352",confirmed=True)["ok"])
        self.assertFalse(docks.chosen(self.home))

    def test_binding_pins_selected_hardware_while_offline(self):
        self.assertTrue(self.attempt(suffix="8352",confirmed=True)["ok"])
        self.assertEqual(docks.configure(self.home),"8352")
        self.assertEqual(os.environ["ORBIT_DOCK_PIN"],A)
        self.assertEqual(os.environ["ORBIT_DOCK_SUFFIX"],"8352")
        self.assertTrue(self.attempt(suffix="01AF",confirmed=True)["ok"])
        self.assertEqual(docks.configure(self.home),"01AF")
        self.assertEqual(os.environ["ORBIT_DOCK_PIN"],B)
        # Simulate a re-pair with the same display name. Never silently follow it.
        self.listed.return_value=[{"suffix":"01AF","pin":A,"state":"online"}]
        self.assertIsNone(docks.configure(self.home,strict=True))
        self.assertFalse(os.environ.get("ORBIT_DOCK_PIN"))

    def test_legacy_consent_only_targets_legacy_unit(self):
        old=self.home.parent/"OrbitMimi";old.mkdir();(old/"mimi.v1").touch()
        self.assertEqual(docks.configure(self.home),"8352")
        self.assertEqual(os.environ["ORBIT_DOCK_PIN"],A)
        self.assertEqual(self.attempt(suffix="01AF",confirmed=True)["error"],"DETACH_DOT")
        self.listed.return_value=[{"suffix":"01AF","pin":B,"state":"online"}]
        self.assertIsNone(docks.configure(self.home))
        (old/"mimi.v1").unlink()
        folder=self.home/"Dot";folder.mkdir();(folder/"choice.v2").touch()
        self.assertEqual(docks.chosen(self.home),"8352")
        (folder/"unbound").touch()
        self.assertIsNone(docks.chosen(self.home))

    def test_cannot_change_target_during_test_or_binding(self):
        w.station.ROOT.mkdir()
        with w.station.local.exclusive(w.station.LOCK):
            self.assertEqual(self.attempt(suffix="8352",confirmed=True)["error"],"STOP_FIRST")
        folder=self.home/"Dot";folder.mkdir();(folder/"choice.v3").touch()
        self.assertTrue(w.web.BIND.is_file())
        self.assertFalse(docks.chosen(self.home))
        self.assertEqual(self.attempt(suffix="01AF",confirmed=True)["error"],"DETACH_DOT")
        self.assertTrue(w.handle(dict(action="unbindDot",args={"confirmed":True}))["ok"])
        self.assertFalse((folder/"choice.v3").exists())

    def test_local_selection_check_also_works_while_online(self):
        self.assertTrue(self.attempt(suffix="8352",confirmed=True)["ok"])
        self.assertFalse(docks.same_selection(self.home))
        self.assertEqual(docks.configure(self.home,strict=True),"8352")
        self.listed.return_value[0]["state"]="online"
        self.assertFalse(docks.same_target(self.home))
        self.listed.reset_mock()
        self.assertTrue(docks.same_selection(self.home))
        self.listed.assert_not_called()
        with patch.dict("os.environ",ORBIT_DOCK_PIN="1"*32,ORBIT_DOCK_SUFFIX="2222"):
            self.assertFalse(docks.same_selection(self.home))
        with patch.dict("os.environ",ORBIT_DOCK_PIN="z"*32):
            self.assertFalse(docks.same_selection(self.home))
        (self.home/"dock.json").unlink()
        self.assertFalse(docks.same_selection(self.home))

    def test_live_reconnect_never_reelects_a_device(self):
        self.assertTrue(self.attempt(suffix="8352",confirmed=True)["ok"])
        self.assertFalse(docks.same_target(self.home))
        self.assertEqual(docks.configure(self.home,strict=True),"8352")
        self.assertTrue(docks.same_target(self.home))
        self.listed.return_value[0]["pin"]=B
        self.assertFalse(docks.same_target(self.home))
        self.assertEqual(os.environ.get("ORBIT_DOCK_PIN"),A)
        self.listed.return_value[0]["pin"]=A
        self.listed.return_value[0]["state"]="online"
        self.assertFalse(docks.same_target(self.home))
        self.listed.return_value=[]
        self.assertFalse(docks.same_target(self.home))

    def test_damaged_configuration_blocks_fallback(self):
        folder=self.home/"Dot";folder.mkdir();(folder/"choice.v2").touch()
        for bad in ('{}','invalid','{"pin":"abc","suffix":"8352"}',
                    json.dumps({"suffix":"AAAA","pin":A}),json.dumps({"suffix":"8352","pin":B,"extra":0})):
            (self.home/"dock.json").write_text(bad)
            self.assertIsNone(docks.configure(self.home))
            self.assertFalse(os.environ.get("ORBIT_DOCK_SUFFIX"))

    def test_reports_and_webview_never_receive_private_hardware_tokens(self):
        view=w.handle({"action":"listDocks"})
        self.assertEqual(len(view["docks"]),2)
        self.assertEqual(view["docks"][1]["suffix"],"01AF")
        self.assertNotIn(A,str(view))
        self.assertNotIn(B,str(view))
        self.assertTrue(self.attempt(suffix="01AF",confirmed=True)["ok"])
        with patch.object(w.audio,"snapshot",return_value={}),patch.object(w,"band_exec",return_value={"devices":[]}):
            self.assertEqual(w.status()["dock"]["suffix"],"01AF")
            report=w.handle({"action":"exportDiagnostics"})["report"]
            for word in ["01AF",A,B,"pin","suffix"]:self.assertNotIn(word,str(report))

    def test_native_response_has_strict_schema_and_limit(self):
        sample="PAIR 8352 "+A+" offline"
        self.assertEqual(docks.parse((sample+"\r\n").encode())[0]["pin"],A)
        for bad in [sample+"\nraw id",sample.replace("8352","XXXX"),sample.replace(A,"other"),
                    sample.replace("offline","none"),"\n".join([sample]*100)]:
            with self.assertRaises(docks.Failure):docks.parse(bad.encode())
