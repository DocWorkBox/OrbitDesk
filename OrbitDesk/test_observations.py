"""Read-only HTTP and device provenance. No radios or user data."""
import http.client
import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

from OrbitDesk import observations as api

NOW = 1735689600
ISO = "2025-01-01T00:00:00.000Z"


def sample():
    return dict(ok=True, dock=dict(suffix="8352", online=True, mic="ready", speaker="ready",
                                   battery=100, usb=dict(state="present")),
                band=dict(devices=[dict(connected=True, model_confirmed=False, device_id="PRIVATE")],
                          link=dict(state="OFF", running=False, ack=3)),
                voice=dict(bound=True, account="PRIVATE"),
                settings=dict(keyword="PRIVATE"), unknown="PRIVATE")


class Devices(unittest.TestCase):
    def test_hfp_not_charging_or_screen(self):
        doc=api.devices(sample(), NOW)
        dock, band = doc["dock"], doc["band"]
        self.assertEqual(dock["name"], "多功能桌搭 8352")
        self.assertTrue(dock["connected"])
        self.assertEqual(dock["battery_percent"], 100)
        self.assertEqual(dock["battery_source"], "windows_hfp")
        self.assertIsNone(dock["charging"])
        self.assertTrue(dock["reasons"]["charging"])
        self.assertEqual(dock["updated_at"], ISO)
        self.assertEqual(dock["battery_updated_at"], ISO)
        self.assertTrue(band["connected"])
        self.assertFalse(band["direct_connected"])
        self.assertFalse(band["model_confirmed"])
        self.assertIsNone(band["battery_percent"])
        self.assertIsNone(band["charging"])
        self.assertTrue(band["reasons"]["battery_percent"])
        self.assertNotIn("PRIVATE",json.dumps(doc))
        self.assertNotIn("state", band)

    def test_unknown_vs_real_zero(self):
        for x in [None, True, -1, 80.0, 101, "100", {}, [], 0, 50]:
            r=sample()
            r["dock"]["battery"]=x
            d=api.devices(r,NOW)["dock"]
            if type(x) is int and 0<=x<=100:
                self.assertEqual(d["battery_percent"], x)
            else:
                self.assertIsNone(d["battery_percent"])
                self.assertIsNone(d["battery_updated_at"])
                self.assertTrue(d["reasons"]["battery_percent"])

    def test_disconnected_or_missing(self):
        r=sample()
        r["dock"].update(online=False,speaker="missing",mic="missing")
        r["band"]["devices"][0]["connected"]=False
        a=api.devices(r,NOW)
        for key in ("dock","band"):
            self.assertFalse(a[key]["connected"])
            self.assertIsNone(a[key]["battery_percent"])
            self.assertIn("未连接",a[key]["reasons"]["battery_percent"])
        for v in [None, {}, {"ok":False}, [], "bad", {"dock":{"suffix":"PRIVATE"}}]:
            a=api.devices(v,NOW)
            self.assertNotIn("PRIVATE",json.dumps(a))
            for key in ("dock","band"):
                self.assertIsNone(a[key]["connected"])
                self.assertTrue(a[key]["reasons"]["connected"])

    def test_ambiguous_records(self):
        r=sample()
        r["band"]["devices"]*=2
        r["dock"].update(mic="multiple",online=False)
        for key in ("dock","band"):
            d=api.devices(r,NOW)[key]
            self.assertIsNone(d["connected"])
            self.assertTrue(d["reasons"]["connected"])

    def test_direct_power(self):
        r=sample()
        link=r["band"]["link"]
        link.update(state="ACK",running=True,route="direct",fresh=True,power_age=5,
                    power={"percent":37,"charge":"charging"})
        d=api.devices(r,NOW)["band"]
        self.assertTrue(d["direct_connected"])
        self.assertEqual((d["battery_percent"],d["charging"]),(37,True))
        self.assertEqual(d["battery_updated_at"],"2024-12-31T23:59:55.000Z")
        self.assertEqual(d["battery_source"],"band_status")
        for charge,expected in (("unplugged",False),("full",None),("unknown",None)):
            link["power"]["charge"]=charge
            d=api.devices(r,NOW)["band"]
            self.assertIs(d["charging"],expected)
            self.assertEqual(d["charge_state"],None if charge=="unknown" else charge)
        for change in ({"running":False},{"route":"phone"},{"power_age":211},{"power_age":-1},
                       {"power_age":False},{"fresh":False},{"power":{"percent":88,"charge":"PRIVATE"}}):
            result=api.devices({**r,"band":{**r["band"],"link":{**link,**change}}},NOW)["band"]
            self.assertIsNone(result["battery_percent"])
            self.assertIsNone(result["charging"])
            self.assertTrue(result["reasons"]["battery_percent"])
            self.assertNotIn("PRIVATE",json.dumps(result))

    def test_cache_deduplicates_and_expires(self):
        n=[1]
        calls=[]
        def get():
            calls.append(True)
            if len(calls)>1:raise OSError("PRIVATE")
            return sample()
        c=api.Samples(get,clock=lambda:n[0])
        with ThreadPoolExecutor(5) as pool:
            values=list(pool.map(lambda _: c.read(),range(8)))
        self.assertTrue(all(v["dock"]["battery_percent"]==100 for v in values))
        self.assertEqual(len(calls),1)
        n[0]+=7
        d=c.read()
        self.assertIsNone(d["dock"]["battery_percent"])
        self.assertNotIn("PRIVATE",json.dumps(d))
        self.assertEqual(len(calls),2)


class ReadOnly(unittest.TestCase):
    def setUp(self):
        self.n=0
        def get():
            self.n+=1
            return sample()
        self.server=api.bind(get,port=0)
        self.port=self.server.server_port
        self.t=threading.Thread(target=self.server.serve_forever,kwargs={"poll_interval":0.02},daemon=True)
        self.t.start()
    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.t.join(2)
    def request(self,path,headers=None,verb="GET"):
        c=http.client.HTTPConnection("127.0.0.1",self.port,timeout=3)
        try:
            c.request(verb,path,headers=headers or {})
            r=c.getresponse()
            body=r.read()
            self.assertNotIn(b"PRIVATE",body)
            self.assertIsNone(r.getheader("Access-Control-Allow-Origin"))
            if r.status==200:self.assertEqual(r.getheader("Cache-Control"),"no-store")
            return r.status,body
        finally:
            c.close()
    def test_routes(self):
        for route in ["/devices","/v1/devices"]:
            status,body=self.request(route)
            self.assertEqual(status,200)
            self.assertEqual(json.loads(body)["dock"]["battery_percent"],100)
        self.assertEqual(self.n,1)
        self.assertEqual(self.request("/devices?debug=1")[0],404)
        self.assertEqual(self.request("/devices",verb="POST")[0],405)
        self.assertEqual(self.request("/devices",{"Host":"bad.invalid"})[0],403)
        self.assertEqual(self.request("/devices",{"Origin":"https://example.org"})[0],403)
        self.assertEqual(self.request("/devices",{"Sec-Fetch-Site":"cross-site"})[0],403)
        self.assertEqual(self.request("/health")[0],200)
        self.assertEqual(self.n,1)
