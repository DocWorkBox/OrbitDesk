"""All tests use synthetic nonces, a fake paired target and a simulated socket."""
import hashlib
import hmac
import io
import json
from pathlib import Path
import struct
import tempfile
import threading
import unittest
from unittest.mock import patch
from zipfile import ZipFile
import zlib

from . import BandError, CERT_ID, PACKAGE, PIN, verified_bundle
from . import __main__ as cli, transport, wire, windows, link
from .wire import message as pb
from cryptography.hazmat.primitives.ciphers.aead import AESCCM

KEY = bytes(range(16))
D = windows.Device(0x020000000009, True, False, True, True)
REQ = dict(device_id=D.identifier, auth_key=KEY.hex())



class CachedDiscovery(unittest.TestCase):
    @staticmethod
    def info(addr=0x090000000001,sec=20,name="Xiaomi Smart Band 9 7F9A"):
        i=windows.Info()
        i.address=addr
        i.name=name
        if sec is not None:i.last_seen[:]=(2026,12,6,19,18,30,sec,123)
        return i

    def read(self,prior,search=None):
        used=[]
        def fake(select,*,discover,paired_only):
            self.assertFalse(paired_only)
            used.append(discover)
            return [d for i in (search if discover else prior) if (d:=select(i)) is not None]
        with patch.object(windows,"_query",side_effect=fake):
            devices=windows.paired_devices(discover=search is not None)
        self.assertEqual(used,[False] if search is None else [False,True])
        return [d.public() for d in devices]

    def test_passive_list_has_no_observation_claim(self):
        entry=self.read([self.info()])[0]
        self.assertEqual(set(entry),{"name","paired","connected","remembered","device_id","model_confirmed"})
        self.assertFalse(entry["paired"] or entry["connected"])
        self.assertNotIn("7F9A",str(entry))

    def test_variants_use_the_same_edition_and_tail_rules_as_the_native_import(self):
        for name in ("Xiaomi Smart Band 9 NFC 01af","小米手环 9 NFC版 019F","Mi Band 9 NFC-A9FF",
                     "Xiaomi Smart Band 9 NFC_A0BC","Mi Band 9 NFC","小米手环９　ＮＦＣ版"):
            with self.subTest(name=name):
                rows=self.read([self.info(name=name)])
                self.assertEqual(len(rows),1)
                self.assertTrue(rows[0]["model_confirmed"])
                self.assertNotIn("01AF",str(rows).upper())
        for name in ("Xiaomi Smart Band 9_7F9A","Xiaomi Band 9-7F9A","Mi Band 9 7F9A","小米手环 9 7F9A"):
            with self.subTest(name=name):
                row,=self.read([self.info(name=name)])
                self.assertFalse(row["model_confirmed"])
                self.assertNotIn("7F9A",str(row).upper())
        for name in ("小米手环9","Xiaomi Smart Band 9 NFCfead","Mi Band 9 5219 Extra","Xiaomi Smart Band 9 Pro 7F9A",
                     "Mi Band 9 Active A012","小米手环9 N F C","小米手环9 NFC\n","小米手环 9 NFC 01\tAF",
                     "Xiaomi Smart Band 9 NFC ab cd","Xiaomi Smart Band 9 NFC \u202e1234",
                     "Xiaomi Smart Band 9 12AF\n","Xiaomi SmarT Band 9 0XXX","Xiaomi Smart Band 9 1AF"):
            self.assertEqual(self.read([self.info(name=name)]),[],name)

    def test_unchanged_or_lost_cache_is_not_a_fresh_discovery(self):
        old=self.info()
        self.assertEqual(self.read([old],[]),[])
        for sec in [None,18,20,87]:
            self.assertNotIn("scan_change",self.read([old],[self.info(sec=sec)])[0])
        self.assertNotIn("scan_change",self.read([self.info(sec=None)],[old])[0])

    def test_same_identifier_can_advance_during_an_explicit_query(self):
        x=self.info(sec=21)
        x.last_used[:]=(2026,12,6,19,18,45,59,999)
        entry=self.read([self.info()],[x])[0]
        self.assertEqual(entry.get("scan_change"),"updated")
        self.assertFalse(entry["connected"] or entry["paired"])
        self.assertFalse(any(token in str(entry) for token in ("last_seen","last_used","2026","7F9A","address")))
        x.last_seen[:]=self.info().last_seen[:]
        self.assertNotIn("scan_change",self.read([self.info()],[x])[0])

    def test_new_record_is_distinct_from_an_update_and_always_refers_to_one_device(self):
        a,b=self.info(),self.info(addr=0x090000000002,sec=None)
        c=self.info(addr=0x090000000003,name="Other device")
        records=self.read([a,c],[a,c,b])
        self.assertEqual(len(records),2)
        self.assertNotIn("scan_change",records[0])
        self.assertEqual(records[1].get("scan_change"),"new")
        self.assertEqual(self.read([a,b],[self.info(sec=30),b])[0]["scan_change"],"updated")

class SimulatedPeer:
    """In-memory device. Each command must arrive in order and validate."""
    receipt_overrides = {}
    def __init__(self, *, present=False, reject=False, bad_ack=False,
                 no_commit=False, wrong_proof=False, interrupt=False, other_cert=False, version=8):
        self.out = bytearray()
        self.present, self.reject, self.bad_ack = present, reject, bad_ack
        self.no_commit, self.wrong_proof, self.interrupt = no_commit, wrong_proof, interrupt
        self.parts = []
        self.authenticated = False
        self.commands = []
        self.closed = False
        self.seq = 0
        self.sent_ack = 0
        self.phase = 0
        self.fingerprint = bytes(20) if other_cert else CERT_ID
        self.version = version
        self.goal=19
        self.size=1872030
        self.pin=PIN

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True

    def settimeout(self, _seconds):
        pass

    def connect(self, endpoint):
        assert endpoint == ("02:00:00:00:00:09", 5)

    def recv(self, n):
        if not self.out:
            raise TimeoutError()
        # TCP-style fragmentation includes split magic, header and payload.
        result = bytes(self.out[:min(n, 5)])
        del self.out[:len(result)]
        return result

    def respond(self, packet, plain=False):
        body = wire.PLAIN + packet if plain else wire.CIPHER + transport._cipher(self.tx, packet)
        self.out += wire.encode(wire.DATA, self.seq, body)
        self.seq += 1

    def sendall(self, data):
        kind, number, body = wire.Decoder().read(data)
        if kind == wire.SETUP:
            assert data.hex() == "a5a5020016001d4d0101030001000002020000fc03020020000402001027"
            self.out += data
            return
        if kind == wire.ACK:
            self.sent_ack += 1
            return
        if body.startswith(wire.MASS):
            assert self.phase == 2
            if self.interrupt:
                raise OSError("simulated interrupted upload")
            total, index = struct.unpack_from("<HH", body, 2)
            assert total == (2021 if self.goal==15 else 1945 if self.goal==18 else 1944 if self.goal in (17,19) else 1943) and index == len(self.parts) + 1
            self.parts.append(body[6:])
            if index == total:
                joined = b"".join(self.parts)
                assert zlib.crc32(joined[:-4]) == int.from_bytes(joined[-4:], "little")
                assert joined[:2] == b"\0@"
                assert joined[2:18] == self.expected_md5
                assert int.from_bytes(joined[18:22], "little") == self.size
                assert hashlib.sha256(joined[22:-4]).hexdigest() == self.pin
                self.present = not self.no_commit
                if self.present:
                    self.version = self.goal
            return
        plain = body.startswith(wire.PLAIN)
        raw = body[2:] if plain else transport._cipher(self.rx, body[2:])
        f = wire.unpack(raw)
        command = (wire.one(f, 1, int), wire.one(f, 2, int))
        self.commands.append(command)
        if command == (1, 26):
            assert plain
            self.client = wire.one(wire.nested(f, 3, 30), 1)
            self.server = b"emulated-device!"
            prk = hmac.digest(self.client + self.server, KEY, "sha256")
            # Independent RFC5869 expansion for the synthetic fixture.
            material1 = hmac.digest(prk, b"miwear-auth\x01", "sha256")
            material2 = hmac.digest(prk, material1 + b"miwear-auth\x02", "sha256")
            self.tx, self.rx, self.nonce = material1[:16], material1[16:], material2[4:8]
            proof = hmac.digest(self.tx, self.server + self.client, "sha256")
            challenge = pb((1, self.server), (2, bytes(32) if self.wrong_proof else proof))
            self.respond(pb((1, 1), (2, 26), (3, pb((31, challenge)))), plain=True)
            return
        if command == (1, 27):
            assert plain
            final = wire.nested(f, 3, 32)
            assert wire.one(final, 1) == hmac.digest(self.rx, self.client + self.server, "sha256")
            info = AESCCM(self.rx, tag_length=4).decrypt(self.nonce+bytes(8), wire.one(final, 2), None)
            assert wire.one(wire.unpack(info), 3) == b"OrbitDesk"
            self.authenticated = True
            self.respond(pb((1, 1), (2, 27), (3, pb((33, pb((1, 1)))))), plain=True)
            return
        assert self.authenticated and not plain
        if command == (20, 0):
            info = pb((1, PACKAGE.encode()), (2, self.fingerprint))
            if self.version is not None:
                info += pb((3, self.version))
            listing = pb((1, info)) if self.present else b""
            self.respond(pb((1, 20), (22, pb((1, listing)))))
        elif command == (20, 4):
            target = wire.nested(f, 22, 6)
            assert self.present and wire.one(target, 2) == b"pages/Face"
            assert wire.one(wire.nested(target, 1), 1) == PACKAGE.encode()
            assert wire.one(wire.nested(target, 1), 2) == self.fingerprint
            self.target = wire.one(target, 1)
            self.respond(pb((1, 20), (2, 6), (22, pb((5, self.target)))))
        elif command == (20, 8):
            delivery = wire.nested(f, 22, 9)
            assert wire.one(delivery, 1) == self.target
            state = json.loads(wire.one(delivery, 2))["state"]
            event = dict(orbit="ack", event="state", v=8, state=state, light="held",
                         private_field="do not return", **{k: 1 for k in link.COUNTS})
            event.update(self.receipt_overrides)
            msg = pb((1, self.target), (2, json.dumps(event).encode()))
            self.respond(pb((1, 20), (2, 9), (22, pb((9, msg)))))
        elif command == (20, 7):
            status = wire.nested(f, 22, 8)
            assert wire.one(status, 1) == self.target and wire.one(status, 2, int) in (1, 2)
        elif command == (20, 1):
            assert not self.present or (self.version and self.version < self.goal)
            info = wire.nested(f, 22, 2)
            assert wire.one(info, 1) == PACKAGE.encode() and wire.one(info, 3, int) == self.size
            assert wire.one(info, 2, int) == self.goal
            self.phase = 1
            self.respond(pb((1, 20), (22, pb((3, pb((1, int(self.reject))))))))
        elif command == (22, 0):
            assert not self.reject and self.phase == 1
            self.expected_md5 = wire.one(wire.nested(f, 24, 1), 2)
            ack = pb((1, bytes(16) if self.bad_ack else self.expected_md5), (4, 0))
            self.phase = 2
            self.respond(pb((1, 22), (24, pb((2, ack)))))
        else:
            raise AssertionError("unexpected command")


class DirectTests(unittest.TestCase):
    def setUp(self):
        self.radio = patch.object(transport.socket, "socket")
        self.open = self.radio.start()
        self.addCleanup(self.radio.stop)
        devices = patch.object(cli, "paired_devices", return_value=[D])
        self.devices = devices.start()
        self.addCleanup(devices.stop)

    def run_peer(self, action="check", **settings):
        peer = SimulatedPeer(**settings)
        req = dict(REQ)
        if action in ("install", "open", "face", "update"):
            req["confirm"] = PACKAGE
        if action=="preview-update":
            req["confirm"]=PACKAGE
            req["preview"]="v15"
            peer.goal=15
            peer.size=1945435
            peer.pin="bf384c861ead4ec2833348bfb77a1dfb239a9999eb315c218b6b5d7ad205b0ed"
        if action == "face":
            req["state"] = "thinking"
        self.open.return_value = peer
        with patch.object(transport.time, "sleep"), patch.object(transport._Session, "_pace"):
            result = cli.reply([action], io.BytesIO((json.dumps(req) + "\n").encode()))
        self.assertTrue(peer.closed)
        self.assertNotIn(KEY.hex(), json.dumps(result))
        self.assertNotIn("02:00", json.dumps(result))
        return peer, result

    def test_crc_split_and_coalesced(self):
        self.assertEqual(wire.crc16(b"123456789"), 0xbb3d)
        decoder = wire.Decoder()
        data = wire.encode(wire.DATA, 256, b"x")
        self.assertIsNone(decoder.read(data[:1]))
        self.assertEqual(decoder.read(data[1:] + data), (wire.DATA, 0, b"x"))
        self.assertEqual(decoder.read(), (wire.DATA, 0, b"x"))
        with self.assertRaisesRegex(BandError, "CRC_MISMATCH"):
            decoder.read(data[:-1] + b"z")

    def test_bad_wire(self):
        for payload in (b"\x00", b"\xff"*32, b"\x0a\x01", b"\x13", b"\x0d\x00"):
            with self.assertRaises(BandError):
                wire.unpack(payload)
        with self.assertRaises(BandError):
            wire.one(wire.unpack(pb((1, 1), (1, 2))), 1, int)

    def test_names(self):
        for name in ("小米手环9 NFC版", "Xiaomi Smart Band 9 NFC", "Mi Band 9 NFC-A9FF"):
            self.assertTrue(windows.supported(name))
        for name in ("小米手环9", "Xiaomi Band 9 Pro", "小米手环多功能桌搭8352", "Xiaomi Band 9 NFC evil"):
            self.assertFalse(windows.supported(name))

    def test_public_identity_is_restricted(self):
        r = cli.reply(["enumerate"], io.BytesIO())
        self.assertEqual(len(r["devices"]), 1)
        self.assertEqual(r["devices"][0]["device_id"], D.identifier)
        self.assertNotIn("address", json.dumps(r))
        self.assertFalse(r["inquiry"])
        self.open.assert_not_called()

    def test_unconfirmed_name(self):
        self.assertTrue(windows.candidate("Xiaomi Smart Band 9 A0bc"))
        for bad in ("Xiaomi Smart Band 9 pro 1234", "Xiaomi Smart Band 9 Active 1234",
                    "Xiaomi Smart Band 9 1234x", "Xiaomi Smart Band 9", "Xiaomi Smart Band 9 Z999"):
            self.assertFalse(windows.candidate(bad))
        self.devices.return_value = [windows.Device(D.address, True, False, True)]
        output = cli.reply(["enumerate"], io.BytesIO())["devices"][0]
        self.assertEqual(output["name"], "Xiaomi Smart Band 9（待核实 NFC）")
        self.assertFalse(output["model_confirmed"])
        request = dict(REQ, confirm=PACKAGE)
        with self.assertRaisesRegex(BandError, "CONFIRM_MODEL"):
            cli.execute("install", request)
        self.open.assert_not_called()
        with patch.object(transport, "run", return_value={"installed": True}) as run:
            self.assertTrue(cli.execute("install", dict(request, confirm_model="N66"))["installed"])
            self.assertTrue(run.call_args.kwargs["nfc_confirmed"])

    def test_dry_run(self):
        r = cli.reply(["dry-run"], io.BytesIO())
        self.assertEqual((r["size"], r["blocks"], r["version"]), (1872030, 1944, 19))
        self.devices.assert_not_called()
        self.open.assert_not_called()
        # The release's public device-side identity must correspond to the
        # developer certificate in that exact pinned RPK, not a user key.
        blob = verified_bundle()
        with ZipFile(io.BytesIO(blob)) as z:
            end = z.start_dir
        self.assertEqual(blob[end-16:end], b"RPK Sig Block 42")
        size = struct.unpack_from("<Q", blob, end-24)[0]
        start = end-8-size
        self.assertEqual(struct.unpack_from("<Q", blob, start)[0], size)
        self.assertEqual(struct.unpack_from("<I", blob, start+16)[0], 0x01000101)

        def first(block):
            size = struct.unpack_from("<I", block)[0]
            self.assertLessEqual(size, len(block)-4)
            return block[4:4+size], block[4+size:]
        signers, _ = first(blob[start+20:end-24])
        signer, _ = first(signers)
        signed_data, _ = first(signer)
        _, rest = first(signed_data)
        certs, _ = first(rest)
        der, _ = first(certs)
        self.assertEqual(hashlib.sha1(der, usedforsecurity=False).digest(), CERT_ID)

    def test_discovery_requires_specific_mode(self):
        self.assertFalse(cli.execute("enumerate", {})["inquiry"])
        self.devices.assert_called_once_with(discover=False)
        self.assertTrue(cli.execute("discover", {})["inquiry"])
        self.devices.assert_called_with(discover=True)
        self.open.assert_not_called()

    def test_busy_priority_and_single_session(self):
        self.devices.return_value = [windows.Device(D.address, False, True, False)]
        with self.assertRaisesRegex(BandError, "DEVICE_BUSY"):
            cli.execute("check", {"device_id": D.identifier})
        self.devices.return_value = [windows.Device(D.address, False, False, False)]
        with self.assertRaisesRegex(BandError, "PAIRING_REQUIRED"):
            cli.execute("check", REQ.copy())
        self.open.assert_not_called()
        with patch.object(transport, "run", return_value={"installed": True}) as run:
            cli.execute("check", dict(REQ, allow_session="SPP"))
            self.assertTrue(run.call_args.kwargs["allow_session"])

    def test_open_only_current_signed_app(self):
        for params, reason in (({}, "NOT_INSTALLED"), (dict(present=True, other_cert=True), "APP_IDENTITY_MISMATCH")):
            peer, result = self.run_peer("open", **params)
            self.assertEqual(result["error"], reason)
            self.assertNotIn((20, 4), peer.commands)
        peer, result = self.run_peer("open", present=True)
        self.assertTrue(result["open_requested"])
        self.assertFalse(result["screen_verified"])
        self.assertEqual(peer.commands[-1], (20, 4))

    def test_bundle_tamper(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "broken.rpk"
            dest.write_bytes(verified_bundle()[:-1])
            with patch("OrbitDesk.band.BUNDLE", dest), self.assertRaisesRegex(BandError, "PACKAGE_CHANGED"):
                cli.execute("install", dict(REQ, confirm=PACKAGE))
        self.open.assert_not_called()

    def test_cli_guard(self):
        for request in ({}, REQ, dict(REQ, confirm="other"), dict(REQ, confirm=PACKAGE, path="anything")):
            self.assertFalse(cli.reply(["install"], io.BytesIO(json.dumps(request).encode()))["ok"])
        for raw in (b"", b"[1]", b"X"*1025, b"{}", b'{"auth_key":0}'):
            self.assertFalse(cli.reply(["check"], io.BytesIO(raw))["ok"])
        self.assertFalse(cli.reply(["remove"], io.BytesIO())["ok"])
        self.open.assert_not_called()

    def test_absent_busy_and_unpaired(self):
        for entries, code in (([], "DEVICE_NOT_FOUND"), ([D, D], "DEVICE_NOT_FOUND"),
                              ([windows.Device(D.address, True, True, True)], "DEVICE_BUSY"),
                              ([windows.Device(D.address, False, False, True)], "PAIRING_REQUIRED")):
            self.devices.return_value = entries
            self.assertEqual(cli.reply(["check"], io.BytesIO(json.dumps(REQ).encode()))["error"], code)
        self.open.assert_not_called()

    def test_device_must_authenticate(self):
        peer, result = self.run_peer(wrong_proof=True)
        self.assertEqual(result.get("error"), "AUTH_FAILED")
        self.assertEqual(peer.commands, [(1, 26)])

    def test_check_no_write(self):
        peer, result = self.run_peer(present=True)
        self.assertEqual(result, dict(ok=True, authenticated=True, installed=True, installed_version=8))
        self.assertEqual(peer.commands, [(1, 26), (1, 27), (20, 0)])
        self.assertEqual(peer.sent_ack, 3)

    def test_approved_install_verified_after_transfer(self):
        peer, result = self.run_peer("install")
        self.assertTrue(result["ok"] and result["installed"])
        self.assertEqual(len(peer.parts), 1944)
        self.assertEqual(peer.commands[-4:], [(20, 0), (20, 1), (22, 0), (20, 0)])

    def test_update_forward_only_and_no_deletion(self):
        for old, code in ((20, "NO_UPGRADE"), (19, "NO_UPGRADE"), (99, "NO_UPGRADE"), (None, "UNKNOWN_VERSION")):
            peer, result = self.run_peer("update", present=True, version=old)
            self.assertEqual(result["error"], code)
            self.assertFalse(peer.parts)
        peer, result = self.run_peer("update", present=True, version=7)
        self.assertEqual(result["installed_version"],19)
        self.assertNotIn((20, 3), peer.commands)
        self.assertEqual(result["verification"], "version_confirmed")
        for old in (8,9,10,11,12,13,14,15,16,17,18):
            peer,result=self.run_peer("update",present=True,version=old)
            self.assertEqual(result["installed_version"],19)
            self.assertNotIn((20,3),peer.commands)
        for old in (10,11,12,13,14):
            peer,result=self.run_peer("preview-update",present=True,version=old)
            self.assertEqual(result["installed_version"],15)
            self.assertNotIn((20,3),peer.commands)

    def test_release_and_display_extensions_require_valid_protocol_and_bounds(self):
        for v,release in ((9,11),(10,12),(9,13),(10,14),(10,15),(10,16),(10,17),(10,18),(10,19)):
            event=dict(orbit="ack",event="beat",light="held",state="idle",v=v,build=release,skin=0,
                       level=0,levelAge=45000,**{k:1 for k in link.COUNTS})
            event["ms"]=47000
            if v==10:event["assets"]=1
            def clean(**change):return link.diagnostics(json.dumps(dict(event,**change)).encode())
            self.assertEqual(clean()["build"],release)
            self.assertEqual(clean()["level"],0)
            self.assertEqual(clean(level=255)["level"],255)
            for bad in [dict(level=True),dict(level=256),dict(levelAge=-1),dict(levelAge=45001),
                        dict(level="2"),dict(ms=22),dict(levelAge=1.0),dict(levelAge=None)]:
                # A malformed optional sensor must not disrupt exit and hide receipts.
                safe=clean(event="exit",**bad)
                self.assertEqual(safe["event"],"exit")
                self.assertNotIn("level",safe)
                self.assertNotIn("levelAge",safe)
            for b in (True,20,release+0.,None,13 if v==10 else 15):
                self.assertNotIn("build",clean(build=b))
                self.assertNotIn("level",clean(build=b))

    def test_preview_upgrade_is_separately_confirmed_and_always_checked(self):
        for req in (REQ,dict(REQ,confirm=PACKAGE),dict(REQ,confirm=PACKAGE,preview="v11"),dict(REQ,confirm=PACKAGE,preview="v12"),dict(REQ,confirm=PACKAGE,preview="v14")):
            self.assertFalse(cli.reply(["preview-update"],io.BytesIO(json.dumps(req).encode()))["ok"])
        self.assertFalse(cli.reply(["install"],io.BytesIO(json.dumps(dict(REQ,confirm=PACKAGE,preview="v10")).encode()))["ok"])
        self.open.assert_not_called()
        result=cli.reply(["preview-check"],io.BytesIO())
        self.assertEqual((result["version"],result["size"],result["blocks"]),(15,1945435,2021))
        self.assertFalse(result["radio"] or result["writes"])
        self.open.assert_not_called()
        peer,result=self.run_peer("preview-update",present=True,version=9)
        self.assertEqual((result["bundle_version"],result["installed_version"],len(peer.parts)),(15,15,2021))
        self.assertNotIn((20,3),peer.commands)
        for old,code in ((None,"UNKNOWN_VERSION"),(15,"NO_UPGRADE"),(16,"NO_UPGRADE")):
            peer,result=self.run_peer("preview-update",present=True,version=old)
            self.assertEqual(result["error"],code)
            self.assertFalse(peer.parts)
        peer,result=self.run_peer("preview-update",present=True,other_cert=True)
        self.assertEqual(result["error"],"APP_IDENTITY_MISMATCH")
        self.assertFalse(peer.parts)
        peer,result=self.run_peer("preview-update",present=False)
        self.assertEqual(result["error"],"NOT_INSTALLED")
        self.assertFalse(peer.parts)

    def test_preview_receipts_are_strict(self):
        event=dict(orbit="ack",v=10,assets=1,skin=3,pack="e23bd612",event="state",state="done",light="held",
             **{k:1 for k in link.COUNTS})
        self.assertEqual(link.diagnostics(json.dumps(event).encode())["pack"],"e23bd612")
        for extra in (dict(assets=True),dict(assets=2),dict(skin=True),dict(pack="invalid"),dict(assets=0),dict(v=9),dict(v=10.0)):
            self.assertIsNone(link.diagnostics(json.dumps(dict(event,**extra)).encode()))
        event.pop("pack")
        self.assertIsNone(link.diagnostics(json.dumps(event).encode()))
        event.update(skin=0,assets=0)
        self.assertEqual(link.diagnostics(json.dumps(event).encode())["assets"],0)

    def test_round_trip_face(self):
        peer, result = self.run_peer("face", present=True)
        self.assertTrue(result["acknowledged"])
        self.assertEqual(result["state"], "thinking")
        self.assertEqual(result["receipt"]["state"], "thinking")
        self.assertNotIn("private_field", result["receipt"])
        self.assertFalse(result["screen_verified"])
        self.assertEqual(peer.commands[-4:], [(20, 4), (20, 8), (20, 7), (20, 7)])

    def test_message_validation(self):
        for invalid in (b"[]", b"\xff", b"x"*1100, b'{"v":8,"orbit":"ack","state":"bad"}'):
            self.assertIsNone(link.diagnostics(invalid))
        for state in ("", "alien", "ignored", 3):
            with self.assertRaisesRegex(BandError, "INVALID_FACE"):
                link.make_link(state, None, None)

    def test_link_receipts_only_for_target(self):
        s = SimulatedPeer(present=True)
        t = transport._Session(s)
        t.authenticate(KEY)
        t.open_pet()
        self.assertEqual(link._inbound(t, transport.time.monotonic()+1), ("connect", None))
        for app in (pb((1,b"other"),(2,CERT_ID)),pb((1, PACKAGE.encode()), (2, bytes(20)))):
            s.respond(pb((1, 20), (2, 6), (22, pb((5, app)))))
            self.assertEqual(link._inbound(t, transport.time.monotonic()+1), (None, None))

    def test_combined_direct_checks_pet_once_then_opens_in_same_session(self):
        for present in (False,True):
            ready=threading.Event()
            class Input:
                join=True
                def readline(self, limit):
                    ready.wait(1)
                    return b'{"stop":"yes"}\\n'
            history=[]
            def emit(event):
                history.append(event)
                if event["event"]=="ack":ready.set()
            peer=SimulatedPeer(present=present)
            self.open.reset_mock()
            self.open.return_value=peer
            cli.execute("link",dict(REQ,confirm=PACKAGE),stream=Input(),emit=emit)
            self.open.assert_called_once()
            self.assertTrue(peer.closed)
            self.assertEqual(peer.commands.count((20,0)),1)
            self.assertEqual(peer.commands.count((20,4)),int(present))
            self.assertNotIn((20,1),peer.commands)
            if present:
                self.assertTrue(history[0]["open_requested"])
                self.assertEqual(history[0]["installed_version"],8)
                self.assertEqual(history[-1]["event"],"ack")
            else:
                self.assertEqual(history,[dict(event="no_pet",authenticated=True,installed=False)])

    def test_live_channel_ack_then_user_stop(self):
        ready = threading.Event()
        class Input:
            def readline(self, limit):
                ready.wait(1)
                return b'{"stop":"yes"}\n'
        history = []

        def emit(event):
            history.append(event["event"])
            if event["event"] == "ack":
                ready.set()
        peer = SimulatedPeer(present=True)
        self.open.return_value = peer
        out = cli.execute("link", dict(REQ, confirm=PACKAGE, state="waiting"), stream=Input(), emit=emit)
        self.assertEqual(out["event"], "stopped")
        self.assertEqual(history, ["requested", "sent", "ack"])
        self.assertEqual(peer.commands.count((20, 4)), 1)
        self.assertTrue(peer.closed)

    def test_explicit_exit_does_not_launch_again(self):
        ready = threading.Event()
        class Input:
            def readline(self, limit):
                ready.wait(1)
                return b""
        self.open.return_value = peer = SimulatedPeer(present=True)
        ack = {"event": "exit", "phase": 1, "seq": 6, "reason": 3}
        try:
            with patch.object(link, "_inbound", return_value=("ack", ack)):
                state = cli.execute("link", dict(REQ, confirm=PACKAGE), stream=Input())
            self.assertEqual(state["reason"], "exit")
            self.assertEqual(peer.commands.count((20, 4)), 1)
        finally:
            ready.set()

    def test_refusal_or_stale_ack_never_uploads(self):
        for setting, code in (("present", "ALREADY_INSTALLED"), ("reject", "INSTALL_REFUSED"),
                              ("bad_ack", "UPLOAD_ACK_INVALID")):
            peer, result = self.run_peer("install", **{setting: True})
            self.assertEqual(result.get("error"), code)
            self.assertFalse(peer.parts)

    def test_lost_or_unconfirmed_transfer(self):
        for setting in ("interrupt", "no_commit"):
            peer, result = self.run_peer("install", **{setting: True})
            self.assertEqual(result.get("error"), "INSTALL_UNVERIFIED")
            self.assertEqual(peer.commands.count((20, 1)), 1)


if __name__ == "__main__":
    unittest.main()
