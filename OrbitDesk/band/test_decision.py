"""Synthetic account replies. Never open a physical radio."""
import unittest
from unittest.mock import patch

from . import BandError, transport, wire
from .test_band import SimulatedPeer, D, KEY
from .wire import message as pb


class DecisionPeer(SimulatedPeer):
    def __init__(self, decision, at=27):
        super().__init__(present=True)
        self.decision, self.at = decision, at

    def respond(self, packet, plain=False):
        fields = wire.unpack(packet)
        if plain and fields.get(2) == [self.at]:
            packet = pb((1, 1), (2, self.at), (3, self.decision))
        super().respond(packet, plain)


class Decisions(unittest.TestCase):
    def refuse(self, packet, at=27):
        peer = DecisionPeer(packet, at)
        with patch.object(transport.socket, "socket", return_value=peer):
            with self.assertRaises(BandError):
                transport.run(D, KEY, launch=True)
        self.assertEqual(peer.commands, [(1, 26)] + ([(1, 27)] if at == 27 else []))
        self.assertTrue(peer.closed)

    def test_explicit_refusal_is_final(self):
        self.refuse(pb((33, pb((1, 0)))))

    def test_empty_duplicate_or_wrong_wire_result_never_opens_app(self):
        for result in [b"", b"ok", pb((2, 1)), pb((1, 2)), pb((1, b"1")),
                       pb((1, 1), (1, 0)), pb((1, 1), (1, 1))]:
            with self.subTest(result=result):
                self.refuse(pb((33, result)))
        self.refuse(b"")
        self.refuse(pb((33, pb((1, 1))), (33, pb((1, 1)))))

    def test_account_errors_override_success(self):
        for code in (1, 6, 7, 9, 10, 250):
            with self.subTest(code=code):
                self.refuse(pb((3, code), (33, pb((1, 1)))))
        self.refuse(pb((3, 6)), at=26)

    def test_success_allows_capabilities(self):
        peer = DecisionPeer(pb((33, pb((1, 1), (2, 22), (3, 9)))))
        with patch.object(transport.socket, "socket", return_value=peer):
            result = transport.run(D, KEY)
        self.assertTrue(result["authenticated"])
        self.assertTrue(result["installed"])
