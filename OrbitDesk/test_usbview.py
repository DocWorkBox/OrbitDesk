"""Observation only. Synthetic Windows USB rows and selected audio counts."""
import json
import unittest
from unittest.mock import patch
from OrbitDesk import usbview as usb


class DeskPort(unittest.TestCase):
    def test_exact_composite_only(self):
        device="USB\\VID_3654&PID_4655\\private"
        self.assertTrue(usb.matches(device))
        self.assertTrue(usb.matches(device.lower()))
        for other in [device.replace("4655","4655&MI_00"),device+"\\other",device[:-7],
                      device.replace("4655","4654"),"HID"+device,device.replace("USB","USBSTOR"),""]:
            self.assertFalse(usb.matches(other))

    def test_states_are_not_a_power_or_personal_identity_claim(self):
        self.assertEqual(usb.summary([],1000),{"state":"unseen"})
        self.assertEqual(usb.summary([(True,80,1)],1000),{"state":"present","age":920})
        self.assertEqual(usb.summary([(False,110,700),(False,130,740)],1000),{"state":"removed","age":260})
        self.assertEqual(usb.summary([(True,770,None),(False,150,710)],1000),{"state":"present","age":230})
        self.assertEqual(usb.summary([(True,770,None),(True,150,100)],1000),{"state":"multiple"})
        for unknown in (None,"true",1,0):
            self.assertEqual(usb.summary([(unknown,80,100)],1000),{"state":"unknown"})
        for bad in (None,0,-1,5000,35.5,True):
            self.assertEqual(usb.summary([(True,bad,1)],1000),{"state":"present"})
            self.assertEqual(usb.summary([(False,1,bad)],1000),{"state":"removed"})
        self.assertEqual(usb.summary([(False,90,100),(False,80,None)],1000),{"state":"removed"})
        self.assertEqual(usb.summary([(False,501,410)],1000),{"state":"removed"})
        self.assertEqual(usb.summary([(True,333,521)],1000),{"state":"present"})

    def test_unknown_on_partial_reads_and_missing_system_apis(self):
        for err in (OSError("private"),AttributeError("missing"),OverflowError()):
            with patch.object(usb,"_read",side_effect=err):
                self.assertEqual(usb.snapshot(),{"state":"unknown"})
        with patch.object(usb,"_read",return_value=[(True,99,0)]),patch.object(usb.time,"time",return_value=121):
            self.assertEqual(usb.snapshot(),{"state":"present","age":22})

    def test_never_report_invalid_filetimes_as_recent(self):
        self.assertIsNone(usb.filetime(0))
        self.assertIsNone(usb.filetime(116444736000000000))
        self.assertEqual(usb.filetime(116444736000000000+2467*10000000+900),2467)

    def test_export_has_no_usb_ages_addresses_or_private_audio_details(self):
        from OrbitDesk import worker as w
        d=dict(ok=True,dock_mics=0,dock_speakers=1,dock_audible=False,
               dock_capture=False,dock_render=False,other_capture=False,other_render=False,
               dock_roles=0,note="private")
        with patch.object(w,"band_exec",return_value={"devices":[]}),patch.object(w.audio,"snapshot",return_value=d),\
             patch.object(w.docks,"chosen",return_value="1234"),patch.object(w.station,"status",return_value={}),\
             patch.object(w.docks,"configure",return_value="1234"),\
             patch.object(usb,"snapshot",return_value={"state":"removed","age":987654,"extra":"private"}) as read:
            fast=w.handle({"action":"status"})
            read.assert_not_called()
            self.assertNotIn("usb",fast["dock"])
            chosen=w.handle({"action":"status","args":{"detail":True}})["dock"]
            self.assertEqual(chosen["usb"],{"state":"removed","age":987654})
            self.assertEqual((chosen["mic"],chosen["speaker"]),("missing","ready"))
            self.assertFalse(chosen["online"])
            self.assertFalse(chosen["safe"])
            dump=w.handle({"action":"exportDiagnostics"})["report"]["dock"]
            self.assertEqual(dump["usb"],{"state":"removed"})
            for key in ("age","suffix","1234","private","987654"):
                self.assertNotIn(key,json.dumps(dump))
            for field in ({"detail":1},{"detail":None},{"serial":"X"}):
                self.assertFalse(w.handle({"action":"status","args":field})["ok"])
            self.assertEqual(read.call_count,2)

    def test_invalid_availability_never_grants_a_route(self):
        from OrbitDesk import worker as w
        for n,want in ((False,"unknown"),(True,"unknown"),(None,"unknown"),
                       (0,"missing"),(1,"ready"),(2,"multiple"),(-1,"unknown")):
            self.assertEqual(w.port_state(dict(ok=True,count=n),"count"),want)
            self.assertEqual(w.port_state(dict(ok=False,count=n),"count"),"unknown")
        self.assertEqual(usb.safe_display({"state":"unexpected text","age":20}),dict(state="unknown"))
        for n in (-1,True,90.9,10**12):
            self.assertEqual(usb.safe_display({"state":"removed","age":n}),dict(state="removed"))
        self.assertEqual(usb.safe_display({"state":"multiple","age":4}),dict(state="multiple"))


class ProtectedSession(unittest.TestCase):
    """One inaccessible Windows session must not erase both verified ports."""
    baseline=dict(ok=False,ports_verified=True,error="owner_80070005",dock_mics=1,
                  dock_speakers=1,dock_roles=7,unlocked=True,dock_capture=True,
                  dock_render=True,dock_audible=True,private="private")

    def read(self,fields=None,rc=3,raw=None):
        import subprocess
        from OrbitDesk.voice import audio
        blob=json.dumps(dict(self.baseline,**(fields or {}))).encode() if raw is None else raw
        err=subprocess.CalledProcessError(rc,["synthetic-meter"],output=blob)
        with patch.object(audio.subprocess,"run",side_effect=err):
            return audio.snapshot()

    def test_no_permit_when_session_ownership_unknown(self):
        from OrbitDesk.voice import audio,station,web
        for roles,locked,reason in ((7,False,"NO_METER"),(4,False,"NO_METER"),
                                    (0,False,"NO_METER"),(0,True,"LOCKED")):
            d=self.read(dict(dock_roles=roles,unlocked=not locked))
            self.assertTrue(audio.ports_only(d))
            self.assertFalse(audio.valid(d) or audio.idle(d) or web.safe(d))
            self.assertEqual(web.route_problem(d),"METER")
            self.assertFalse(station.reconnectable(d))
            self.assertEqual(station.reason(d),reason)
            self.assertFalse(set(d)&{"error","private","dock_capture","dock_render","dock_audible"})
        self.assertEqual(station.reason(self.read(dict(dock_mics=0,dock_speakers=0))),"DOCK_OFFLINE")

    def test_only_bounded_and_verified_owner_error_can_report_ports(self):
        from subprocess import CalledProcessError
        for fields in [dict(ok=True),dict(ports_verified=False),dict(ports_verified=1),
                       dict(error="label_80070005"),dict(error="owner_80004005"),
                       dict(dock_mics=True),dict(dock_speakers=-1),dict(dock_roles=8),
                       dict(unlocked=1),dict(dock_roles=False),dict(dock_mics=9999999)]:
            with self.subTest(fields=fields),self.assertRaises(CalledProcessError):self.read(fields)
        for raw in [b"",b"{",b" "*4097,b"[]",b"null",b"false",b"\xff",
                    b'{"error":"owner_80070005","ok":false}']:
            with self.assertRaises(CalledProcessError):self.read(raw=raw)
        with self.assertRaises(CalledProcessError):self.read(rc=1)

    def test_battery_and_availability_are_independent_of_call_permission(self):
        from OrbitDesk import worker as w,observations
        status=dict(running=True,web=True,key_status="READY",key_action="call",dual_ready=True,
                    state="LOCAL_KEYWORD",at=1000,hit=0)
        with patch.object(w,"band_exec",return_value={"devices":[]}),patch.object(w.time,"time",return_value=1001),\
             patch.object(w.docks,"chosen",return_value="1234"),patch.object(w.docks,"configure",return_value="1234"),\
             patch.object(w.station,"status",return_value=status),patch.object(w.live,"info",return_value={"running":False}),\
             patch.object(w,"read_settings",return_value={}),patch.object(w.dock_battery,"percent",return_value=92) as power,\
             patch.object(w.web.BIND,"is_file",return_value=True),patch.object(usb,"snapshot",return_value={"state":"present"}):
            for roles in (7,0):
                with patch.object(w.audio,"snapshot",return_value=self.read(dict(dock_roles=roles))):
                    s=w.status(detail=True);dock=s["dock"]
                    self.assertTrue(dock["online"])
                    self.assertFalse(dock["safe"] or s["voice"]["dual_ready"])
                    self.assertEqual((dock["speaker"],dock["mic"],dock["battery"]),("ready","ready",92))
                    self.assertTrue(dock["meter_pending"])
                    self.assertEqual(dock["default_output"],"dock" if roles else "elsewhere")
                    self.assertNotIn("owner_",json.dumps(s))
                    self.assertTrue(observations._dock(dock,1001)["connected"])
                    self.assertEqual(observations._dock(dock,1001)["battery_percent"],92)
            self.assertEqual(power.call_count,2)
            for field in ("dock_mics","dock_speakers"):
                with patch.object(w.audio,"snapshot",return_value=self.read({field:0})):
                    d=w.status(detail=True)["dock"]
                    self.assertFalse(d["online"] or d["safe"])
                    self.assertNotIn("battery",d)
            self.assertEqual(power.call_count,2)


if __name__=="__main__":unittest.main()
