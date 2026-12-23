"""Static package constraints. JVM behavior is tested separately without a phone."""
from pathlib import Path
import unittest
from xml.etree import ElementTree as xml
import re
import json
import hashlib

HERE=Path(__file__).resolve().parent
A="{http://schemas.android.com/apk/res/android}"


class MobileContract(unittest.TestCase):
    def test_mi_fitness_handoff_is_explicit_and_does_not_request_access_on_return(self):
        activity=(HERE/"src"/"MainActivity.java").read_text("utf8")
        self.assertIn("打开小米运动健康",activity)
        self.assertIn("getLaunchIntentForPackage(",activity)
        self.assertIn("Intent.makeMainActivity(",activity)
        self.assertIn("handoff.start(",activity)
        self.assertIn("handoff.paused()",activity)
        self.assertIn("handoff.consumeReturn()",activity)
        resume=activity.split("void onResume()",1)[1].split("\n    }",1)[0]
        self.assertIn("inspect()",resume)
        self.assertIn("canListDevices()",resume)
        self.assertNotRegex(resume,r"requestPermissions|startForegroundService|permission\(\)|authorize\(|requestPermission\(")
        self.assertNotRegex(activity,r"AccountManager|WebView|EditText|ACTION_VIEW|openConnection|CookieManager")
        self.assertIn("HealthHandoff.sameSelection(",activity)
        self.assertGreaterEqual(activity.count("getConnectedNodes()"),2)

    def test_personal_lab_apk_contains_only_pinned_stable_watch_package(self):
        activity=(HERE/"src"/"MainActivity.java").read_text("utf8")
        self.assertIn("Intent.ACTION_CREATE_DOCUMENT",activity)
        self.assertIn("Intent.EXTRA_LOCAL_ONLY",activity)
        self.assertIn("ContentResolver.SCHEME_CONTENT",activity)
        self.assertIn("仅限小米开发对接",activity)
        self.assertNotRegex(activity,r'android\.intent\.action\.INSTALL_PACKAGE|setDataAndType|ACTION_VIEW|ACTION_INSTALL_PACKAGE')
        spec=(HERE/"src"/"WearBundle.java").read_text("utf8")
        data=(HERE.parent/"band"/"assets"/"orbitpet-v13.rpk").read_bytes()
        self.assertIn(hashlib.sha256(data).hexdigest(),spec)
        self.assertIn(str(len(data)),spec)
        self.assertNotIn("v10",spec)
        self.assertNotIn("v12",spec)
        self.assertNotIn("v14",spec)
        self.assertNotIn("v15",spec)
        package=(HERE/"build.py").read_text("utf8")
        self.assertIn("assets/orbitpet-v13.rpk",package)
        self.assertNotIn("orbitpet-v12.rpk",package)
        self.assertNotIn("orbitpet-v14.rpk",package)
        self.assertNotIn("orbitpet-v15.rpk",package)
        self.assertNotIn("orbitpet-v10.rpk",package)

    def test_checks_watch_installation_before_starting_phone_service(self):
        activity=(HERE/"src"/"MainActivity.java").read_text("utf8")
        self.assertIn(".isWearAppInstalled(node.id)",activity)
        self.assertIn("同签名",activity)
        self.assertLess(activity.index(".isWearAppInstalled(node.id)"),activity.index("startForegroundService("))

    def test_manifest_exposes_only_user_entry_and_no_audio_network_or_health(self):
        m=xml.parse(HERE/"AndroidManifest.xml")
        self.assertEqual(m.getroot().get("package"),json.loads(
            (HERE.parent/"watch"/"src"/"manifest.json").read_text("utf8"))["package"])
        permissions={p.get(A+"name").split(".")[-1] for p in m.findall("uses-permission")}
        self.assertEqual(permissions,{"BLUETOOTH","BLUETOOTH_CONNECT","FOREGROUND_SERVICE",
                                "FOREGROUND_SERVICE_CONNECTED_DEVICE","POST_NOTIFICATIONS"})
        services=m.findall(".//service")
        self.assertEqual(len(services),1)
        self.assertEqual(services[0].get(A+"foregroundServiceType"),"connectedDevice")
        self.assertEqual(services[0].get(A+"exported"),"false")
        self.assertEqual(m.find("application").get(A+"allowBackup"),"false")
        self.assertEqual({p.get(A+"name") for p in m.findall("queries/package")},{"com.mi.health","com.xiaomi.wearable"})
        self.assertFalse(m.findall(".//receiver") or m.findall(".//provider"))
        self.assertEqual(len(m.findall(".//activity")),1)

    def test_only_bonded_selected_computer_and_user_started_session(self):
        source=(HERE/"src"/"RelayService.java").read_text("utf8")
        self.assertIn("BluetoothDevice.BOND_BONDED",source)
        self.assertIn("getRemoteDevice()",source)
        self.assertIn("listenUsingRfcommWithServiceRecord(",source)
        self.assertIn("START_NOT_STICKY",source)
        self.assertIn("getConnectedNodes()",source)
        self.assertIn("isWearAppInstalled(",source)
        self.assertIn("checkPermission(",source)
        self.assertIn("removeListener(",source)
        self.assertIn("launchWearApp(",source)
        self.assertIn("onTaskRemoved(",source)
        for p in (HERE/"src").glob("*.java"):
            text=p.read_text("utf8")
            self.assertNotRegex(text,r'listenUsingInsecure|java\.net\.|Log\.[iewd]\(|\.getAuthKey|\.getAddress\(|getBondedDevices\(\)\.iterator\(\)\.next\(\)')
            self.assertNotRegex(text,r'(?i)Mimi|8352|咪咪|AstroBox')
        activity=(HERE/"src"/"MainActivity.java").read_text("utf8")
        self.assertIn("Permission.DEVICE_MANAGER",activity)
        self.assertNotIn("Permission.NOTIFY",activity)

    def test_app_page_matches_watch_entry(self):
        page=json.loads((HERE.parent/"watch"/"src"/"manifest.json").read_text("utf8"))["router"]["entry"]
        source=(HERE/"src"/"Wire.java").read_text("utf8")
        self.assertIn('PAGE="/'+page+'";',source)


if __name__=="__main__":unittest.main()
