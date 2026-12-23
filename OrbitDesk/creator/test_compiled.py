"""Offline path from the fixed Windows installer through an actual compiled page.

The radio, Vela APIs and time are simulated. No scanning, credentials, mic,
network, device or user directories. Only our own hash-pinned RPK is evaluated.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import queue
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from OrbitDesk import worker as w
from OrbitDesk.band import __main__ as cli, link, transport, wire, verified_bundle
from OrbitDesk.band.test_band import D, REQ, PACKAGE, SimulatedPeer
from OrbitDesk.faces import facepacks as fp
from OrbitDesk.creator import sprout

pb=wire.message
live=w.live


class Feed:
    read_power=True
    def __init__(self):
        self.updates=[]
        self.themes=live.ThemeFlow(self.updates.append)
        self.commands=queue.Queue()

    def readline(self,_):
        return self.commands.get(timeout=25)


class DesktopTests(unittest.TestCase):
    def setUp(self):
        area=tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root=root=Path(area.name)
        for owner,name,value in ((live,"ORDER",root/"order.json"),(live,"CANCEL",root/"cancel"),
                                 (live.web,"HOME",root),(cli,"paired_devices",lambda:[D])):
            sub=patch.object(owner,name,value);sub.start();self.addCleanup(sub.stop)
        sub=patch.dict(os.environ,{"LOCALAPPDATA":str(root)})
        sub.start();self.addCleanup(sub.stop)
        self.assertTrue(fp.Library().root.is_relative_to(root))
        sub=patch.object(transport.socket,"socket")
        self.connect=sub.start();self.addCleanup(sub.stop)
        with ZipFile(io.BytesIO(verified_bundle())) as archive:
            self.script=root/"watch-page.js"
            self.script.write_bytes(archive.read("pages/Face/index.js"))
        self.pack=sprout.pack()
        asset=root/"sample.orbitface"
        asset.write_bytes(fp.encode(self.pack.meta,self.pack.images))
        self.info=fp.Library().install(asset)

    def test_approved_flow_from_setup_to_foreground_frames(self):
        from OrbitDesk.creator.loopback import PagePeer
        first=SimulatedPeer(present=False)
        self.connect.return_value=first
        opts=dict(REQ,confirm=PACKAGE)
        with patch.object(transport._Session,"_pace"),patch.object(transport.time,"sleep"):
            result=cli.execute("install",dict(opts))
            self.assertEqual(result["installed_version"],19)
            second=SimulatedPeer(present=True,version=16)
            self.connect.return_value=second
            result=cli.execute("update",dict(opts))
            self.assertEqual(result["installed_version"],19)
        self.assertEqual([len(p.parts) for p in (first,second)],[1944,1944])
        del first,second
        peer=PagePeer(self.script)
        self.connect.return_value=peer
        feed=Feed()
        evidence=[]
        requested=False
        saw_power=False
        confirmed=[]
        def event(row):
            nonlocal requested,saw_power
            evidence.append(row["event"])
            if row["event"]=="power":
                self.assertEqual(row,dict(event="power",charge="charging",percent=91))
                saw_power=True
            if row["event"]!="ack":return
            a=row["receipt"]
            self.assertEqual(a["v"],10)
            self.assertEqual(a["build"],19)
            if a["event"]=="state" and a["light"]=="held":self.assertEqual(a["level"],147)
            if a["event"]=="exit":return
            if a["light"]!="held" or a["frames"]==0:return
            if not requested and saw_power:
                with patch.object(live,"info",return_value=dict(running=True,route="direct",state="ACK",
                            ack=1,fresh=True,assets=True,version=19)):
                    applied=live.publish(dict(id=self.info["id"],sha256=self.info["sha256"],confirmed=True))
                self.assertTrue(applied["queued"])
                self.assertFalse(applied["screen_verified"])
                self.assertTrue(live.ORDER.exists())
                requested=True
            if not feed.themes.applied or a.get("skin")!=3:return
            self.assertEqual(a["pack"],feed.themes.applied)
            if len(confirmed)<6 and a["state"]==fp.STATES[len(confirmed)]:
                confirmed.append(a["state"])
                if len(confirmed)<6:
                    feed.commands.put(json.dumps({"state":fp.STATES[len(confirmed)]}).encode()+b"\n")
                else:
                    peer.finish=True

        with patch.object(link,"time",peer.clock):
            try:
                result=cli.execute("link",dict(opts),stream=feed,emit=event)
            finally:
                feed.commands.put(b'{"stop":"yes"}\n')
        self.assertEqual(result["reason"],"exit")
        self.assertFalse(result["screen_verified"])
        self.assertEqual(confirmed,list(fp.STATES))
        self.assertEqual(peer.commands.count((20,4)),1)
        self.assertTrue(peer.closed)
        self.assertTrue(saw_power)
        self.assertNotIn("recovery_requested",evidence)
        self.assertEqual(peer.last["writes"],48)
        self.assertEqual(peer.last["sha256"],hashlib.sha256(b"".join(self.pack.images[k] for k in fp.FILES)).hexdigest())
        self.assertEqual(peer.last["states"],list(fp.STATES))
        self.assertTrue(peer.last["ended"])
        self.assertEqual(peer.last["timers"],0)
        self.assertEqual(fp.Library().catalog()["selected"],self.pack.meta["id"])
        self.assertEqual([a["sync"] for a in feed.updates][-2:],["confirming","applied"])
        self.assertEqual(feed.updates[-1]["completed"],48)
        self.assertEqual(peer.power_during_transfer,0)
        self.assertGreaterEqual(peer.last["unique"],48)
        print("PASS SIMULATED V1 install + legacy to V1 update > compiled page >",len(confirmed),
              "states,",peer.last["unique"],"frames,",peer.last["writes"],"writes, power, clean exit")


if __name__=="__main__":unittest.main()
