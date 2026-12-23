"""Local button-pairing tests with a synthetic, consenting peripheral only."""
from dataclasses import replace
import hashlib
import hmac
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from . import BandError, transport, windows, wire
from .test_band import D, SimulatedPeer
from .wire import message as pb
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESCCM
from . import enroll
from OrbitDesk import worker

TARGET = replace(D, paired=False, remembered=False)
APPROVED = dict(confirmed=True, save_here=True, new_nfc=True, device_id=TARGET.identifier)
MODEL = b"miwear.watch.n66nfc"


class FirstPeer(SimulatedPeer):
    def __init__(self, mode=2, how=3, model=MODEL, mac=b"02:00:00:00:00:09",
                 stop="", refuse=False, bad=False):
        super().__init__(present=True)
        self.mode, self.how, self.model, self.mac = mode, how, model, mac
        self.stop, self.refuse, self.bad = stop, refuse, bad
        self.saved = []
        self.phases = []
        self.finalized = False

    def stage(self, target, key, companion):
        if self.stop == "save":
            raise OSError("storage not available")
        assert self.phases == [17, 18, 19]
        assert target.identifier == D.identifier
        assert key == self.session_secret and companion == self.client_id
        self.saved.append(True)

    def sendall(self, data):
        kind, number, body = wire.Decoder().read(data)
        if kind != wire.DATA or not body.startswith(wire.PLAIN):
            return super().sendall(data)
        obj = wire.unpack(body[2:])
        code = wire.one(obj, 2, int)
        assert wire.one(obj, 1, int) == 1
        if code in (26, 27):
            assert self.finalized
            if code == 26:
                assert wire.one(wire.nested(obj, 3, 30), 2) == self.client_id.encode("ascii")
            from . import test_band
            with patch.object(test_band, "KEY", self.session_secret):
                return super().sendall(data)
        self.phases.append(code)
        account = wire.nested(obj, 3)
        def answer(payload):
            self.respond(pb((1, 1), (2, code), (3, payload)), plain=True)
        if self.stop == str(code):
            return
        if code == 17:
            assert wire.one(wire.nested(account, 11), 1, int) == 0
            if self.stop == "bound":
                return answer(pb((3, 1)))
            record = pb((1, self.mode), (2, b"synthetic"), (3, self.mac), (4, self.model),
                        (5, self.how), (6, b"0"*16), (7, b"test"))
            return answer(pb((12, record)))
        if code == 18:
            if self.stop == "cancel":
                return answer(pb((3, 6)))
            query = wire.nested(account, 17)
            self.client_id = wire.one(query, 1).decode("ascii")
            assert len(self.client_id)==32
            pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b"\x04"+wire.one(query, 2))
            server = ec.generate_private_key(ec.SECP256R1())
            public = server.public_key().public_bytes(serialization.Encoding.X962,
                                                      serialization.PublicFormat.UncompressedPoint)[1:]
            self.shared = server.exchange(ec.ECDH(), pub)
            self.random = bytes(range(32, 48))
            sig = hmac.digest(self.shared, self.random, hashlib.sha256)
            return answer(pb((18, pb((1, public), (2, self.random),
                                        (3, b"X"*32 if self.bad else sig)))))
        if code == 19:
            query = wire.nested(account, 19)
            app = wire.one(query, 1)
            assert len(app)==16 and app!=self.random
            assert wire.one(query, 2) == hmac.digest(self.shared, app, "sha256")
            prk = hmac.digest(app+self.random, self.shared, "sha256")
            a = hmac.digest(prk, b"miwear-bind\1", "sha256")
            b = hmac.digest(prk, a+b"miwear-bind\2", "sha256")
            self.wrapper, self.session_secret = a[-16:], b[8:24]
            return answer(pb((20, pb((1, 0 if self.refuse else 1)))))
        assert code == 25 and self.saved == [True]
        plain = AESCCM(self.wrapper, tag_length=4).decrypt(bytes(range(16, 28)),
                    wire.one(wire.nested(account, 29), 1), b"bind-data")
        descriptor = wire.unpack(plain)
        assert wire.one(descriptor, 1)==b""
        client = wire.nested(descriptor, 2)
        assert wire.one(client, 1, int)==15 and wire.one(client, 3)==b"OrbitDesk"
        self.finalized=True
        return answer(pb((3, 0)))


class LocalPair(unittest.TestCase):
    def simulate(self, peer, target=TARGET):
        with patch.object(enroll, "available", return_value=True), \
             patch.object(enroll, "stage", peer.stage), \
             patch.object(enroll, "candidates", return_value=[target]), \
             patch.object(transport.socket, "socket", return_value=peer), \
             patch.object(worker.live, "running", return_value=False):
            result=worker.handle(dict(action="pairLocalBand",args=APPROVED.copy()))
        self.assertNotIn(D.identifier, str(result))
        self.assertNotIn("synthetic", str(result))
        self.assertNotIn("02:00:00", str(result))
        return result

    def test_true_pairing_then_fresh_challenge_and_app_read_only(self):
        peer=FirstPeer()
        result=self.simulate(peer)
        self.assertEqual(peer.phases,[17,18,19,25])
        self.assertEqual(result,dict(ok=True,enrolled=True,authenticated=True,
                                     installed=True,installed_version=8))
        self.assertEqual(peer.commands,[(1,26),(1,27),(20,0)])
        self.assertTrue(peer.closed)
        for item in (peer.session_secret.hex(),peer.client_id):
            self.assertNotIn(item,json.dumps(result))

    def test_no_local_downgrade_and_no_completing_an_existing_relationship(self):
        for fields, reason in [({"mode":1},"SERVER_REQUIRED"), ({"mode":7},"LOCAL_UNSUPPORTED"),
              ({"how":0},"LOCAL_UNSUPPORTED"), ({"how":1},"LOCAL_UNSUPPORTED"),
              ({"how":2},"LOCAL_UNSUPPORTED"), ({"stop":"bound"},"ENROLL_PROTECTED"),
              ({"model":b"miwear.watch.n66"},"DEVICE_CHANGED"),
              ({"mac":b"02:00:00:00:00:01"},"DEVICE_CHANGED")]:
            with self.subTest(case=fields):
                peer=FirstPeer(**fields)
                self.assertEqual(self.simulate(peer),dict(ok=False,error=reason))
                self.assertEqual(peer.phases,[17])
                self.assertFalse(peer.saved)

    def test_refusal_or_bad_proof_never_writes_or_finishes(self):
        for opts in ({"bad":True},{"refuse":True},{"stop":"cancel"},{"stop":"17"},
                     {"stop":"18"},{"stop":"19"},{"stop":"save"}):
            with self.subTest(opts=opts):
                peer=FirstPeer(**opts)
                self.assertFalse(self.simulate(peer)["ok"])
                self.assertNotIn(25,peer.phases)
                self.assertFalse(peer.saved)
                self.assertTrue(peer.closed)

    def test_disappearing_finish_preserves_one_unconfirmed_record(self):
        peer=FirstPeer(stop="25")
        self.assertEqual(self.simulate(peer),dict(ok=False,error="BIND_UNCERTAIN"))
        self.assertEqual(peer.saved,[True])
        self.assertFalse(peer.authenticated)
        self.assertEqual(peer.phases.count(25),1)

    def test_post_binding_app_identity_problem_does_not_trigger_a_second_bind(self):
        peer=FirstPeer()
        peer.fingerprint=bytes(20)
        result=self.simulate(peer)
        self.assertTrue(result["authenticated"])
        self.assertTrue(result["enrolled"])
        self.assertNotIn("installed",result)
        self.assertEqual(peer.phases,[17,18,19,25])

    def test_existing_busy_missing_stale_and_extra_fields_block_before_radio(self):
        with patch.object(enroll,"available",return_value=True), \
             patch.object(transport.socket,"socket") as radio, \
             patch.object(worker.live,"running",return_value=False):
            for variants in [[],[D],[TARGET,TARGET],[replace(TARGET,connected=True)],
                    [replace(TARGET,remembered=True)],[replace(TARGET,paired=True)],
                    [replace(TARGET,previous_use=True)],[replace(TARGET,address=D.address+1)]]:
                with patch.object(enroll,"candidates",return_value=variants):
                    self.assertFalse(worker.handle({"action":"pairLocalBand","args":APPROVED.copy()})["ok"])
            with patch.object(enroll,"candidates",return_value=[TARGET]):
                for bad in ({"new_nfc":1},{"save_here":0},{"confirmed":None},
                            {"reset":False},{"auth_key":"0"*32},{"device_id":"invalid"}):
                    self.assertFalse(worker.handle({"action":"pairLocalBand","args":{**APPROVED,**bad}})["ok"])
                with patch.object(enroll,"available",return_value=False):
                    self.assertFalse(worker.handle({"action":"pairLocalBand","args":APPROVED.copy()})["ok"])
                with patch.object(worker.live,"running",return_value=True):
                    self.assertFalse(worker.handle({"action":"pairLocalBand","args":APPROVED.copy()})["ok"])
            radio.assert_not_called()

    def test_never_publish_plaintext_or_overwrite_an_existing_device(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name)
            with patch.object(enroll,"local_data",return_value=root), \
                 patch.object(enroll,"protect",return_value=b"S"*136):
                self.assertTrue(enroll.available(D.identifier))
                enroll.stage(D,bytes(range(16)),"c"*32)
                files=list(root.rglob("*.pending"))
                self.assertEqual(len(files),1)
                self.assertEqual(files[0].read_bytes(),b"S"*136)
                self.assertFalse(enroll.available(D.identifier))
                with self.assertRaises((OSError,BandError)):
                    enroll.stage(D,bytes(range(16)),"b"*32)
                self.assertEqual(files[0].read_bytes(),b"S"*136)
                self.assertFalse(list(root.rglob("*.grant")))
                files[0].rename(files[0].with_suffix(".grant"))
                self.assertFalse(enroll.available(D.identifier))
                with self.assertRaises((OSError,BandError)):
                    enroll.stage(D,bytes(range(16)),"b"*32)
                self.assertFalse(list(root.rglob("*.pending")))
