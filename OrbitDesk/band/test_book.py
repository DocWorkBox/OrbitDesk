"""Only synthetic records, addresses and one in-memory Bluetooth peer."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from . import BandError, __main__ as cli, windows, transport
from .test_band import D, KEY, REQ, SimulatedPeer

APP = "c6" * 16
DEVICE = f"{D.address:012x}"
ROUTE = KEY.hex() + "." + DEVICE


class Reconnect(unittest.TestCase):
    def test_system_connected_is_not_a_claim_on_the_authenticated_app_channel(self):
        from OrbitDesk import live
        from . import PACKAGE
        peer=SimulatedPeer(present=True,version=16)
        stream=live.FaceFeed()
        stream.join=stream.resume=True
        with patch.object(cli,"paired_devices",return_value=[replace(D,connected=True)]), \
             patch.object(transport.socket,"socket",return_value=peer), \
             patch("OrbitDesk.band.link.make_link",return_value=lambda s:{"restored":True}):
            r=cli.execute("link",dict(REQ,allow_session="SPP",auth_key=ROUTE,confirm=PACKAGE),stream=stream)
        self.assertEqual(r,{"restored":True})
        self.assertTrue(peer.authenticated and peer.closed and not peer.parts)

    def test_late_windows_confirmation_cannot_reopen_after_stop(self):
        from OrbitDesk import live
        from . import PACKAGE
        for stage in ("dial","login"):
            peer=SimulatedPeer(present=True,version=16)
            stream=live.FaceFeed()
            stream.join=stream.resume=True
            def at_connect(endpoint):
                if stage=="dial":stream.finished.set()
            verify=transport._Session.authenticate
            def at_login(session,*args,**kwargs):
                verify(session,*args,**kwargs)
                stream.finished.set()
            with (self.subTest(stage=stage),patch.object(cli,"paired_devices",return_value=[D]),
                  patch.object(live,"STOP") as stop,
                  patch.object(peer,"connect",side_effect=at_connect),
                  patch.object(transport._Session,"authenticate",at_login),
                  patch.object(transport.socket,"socket",return_value=peer),
                  patch("OrbitDesk.band.link.make_link") as make):
                stop.exists.return_value=False
                with self.assertRaisesRegex(BandError,"^CANCELLED$"):
                    cli.execute("link",dict(REQ,allow_session="SPP",auth_key=ROUTE,confirm=PACKAGE),stream=stream)
                self.assertTrue(peer.closed)
                self.assertEqual(peer.authenticated,stage=="login")
                make.return_value.assert_not_called()

    def test_unreachable_saved_socket_is_distinct_from_a_mid_login_disconnect(self):
        from OrbitDesk import live
        from . import PACKAGE
        stream=live.FaceFeed()
        stream.join=stream.resume=True
        with (patch.object(cli,"paired_devices",return_value=[D]),patch.object(live,"STOP") as stop,
              patch.object(transport.socket,"socket") as make):
            stop.exists.return_value=False
            make.return_value.__enter__.return_value.connect.side_effect=OSError()
            with self.assertRaisesRegex(BandError,"^BAND_DIAL_FAILED$"):
                cli.execute("link",dict(REQ,allow_session="SPP",auth_key=ROUTE,confirm=PACKAGE),stream=stream)
            self.assertEqual(make.call_count,1)

    def test_connected_exception_is_only_for_selected_saved_link(self):
        from OrbitDesk import live
        from . import PACKAGE
        stream=live.FaceFeed()
        stream.join=stream.resume=True
        held=replace(D,connected=True)
        with patch.object(cli,"paired_devices",return_value=[held]),patch.object(transport.socket,"socket") as make:
            for action in ("check","face","install","open","update","link"):
                with self.subTest(action=action),self.assertRaises(BandError):
                    cli.execute(action,dict(REQ,allow_session="SPP",auth_key=KEY.hex() if action=="link" else ROUTE,confirm=PACKAGE),stream=stream)
            for args in (dict(launch=True),dict(update=True),dict(install=True),{},dict(link=lambda s:None)):
                with self.assertRaisesRegex(BandError,"DEVICE_BUSY"):
                    transport.run(held,KEY,allow_session=True,nfc_confirmed=True,resume=True,**args)
            make.assert_not_called()

    def test_saved_target_missing_from_windows_uses_same_peer(self):
        peer = SimulatedPeer(present=True)
        with patch.object(cli, "paired_devices", return_value=[]), \
            patch.object(windows, "_query", return_value=[]) as query, \
            patch.object(transport.socket, "socket", return_value=peer):
            result = cli.execute("check", dict(REQ, allow_session="SPP", auth_key=ROUTE))
        self.assertTrue(result["authenticated"])
        self.assertEqual(len(query.call_args_list), 1)
        self.assertIs(query.call_args.kwargs["discover"], False)
        self.assertFalse(query.call_args.kwargs["paired_only"])
        self.assertNotIn(DEVICE, str(result))
        self.assertNotIn(KEY.hex(), str(result))

    def test_saved_device_address_and_installation_id_must_match(self):
        with patch.object(cli, "paired_devices", return_value=[D]), \
             patch.object(transport, "run", return_value={}) as run:
            cli.execute("check", dict(REQ, auth_key=ROUTE + "." + APP))
            self.assertEqual(run.call_args.kwargs.get("client_id"), APP)
            self.assertEqual(run.call_args.args[1], KEY)

    def test_only_the_right_address_may_be_used(self):
        malformed = [ROUTE[:-1]+"8", ROUTE+".", ROUTE+".0", ROUTE+".//", ROUTE+" "+APP,
                     KEY.hex()+".000000000000", ROUTE+"."+APP+".x", ROUTE+"\n"]
        with patch.object(cli, "paired_devices", return_value=[D]), patch.object(transport, "run") as run:
            for grant in malformed:
                with self.subTest(n=len(grant)), self.assertRaises(BandError):
                    cli.execute("check", dict(REQ, auth_key=grant, allow_session="SPP"))
            run.assert_not_called()

    def test_do_not_dial_an_active_or_renamed_cached_record(self):
        def query(select, **kw):
            item = windows.Info()
            item.name = "Unexpected record"
            item.address = D.address
            item.connected = 1
            return [select(item)]
        with patch.object(cli, "paired_devices", return_value=[]), \
             patch.object(windows, "_query", side_effect=query), patch.object(transport, "run") as run:
            with self.assertRaises(BandError):
                cli.execute("check", dict(REQ, auth_key=ROUTE, allow_session="SPP"))
            run.assert_not_called()

    def test_busy_cached_target_never_falls_back(self):
        busy = replace(D, connected=True)
        with patch.object(cli, "paired_devices", return_value=[busy]), \
             patch.object(windows, "_query") as q, patch.object(transport, "run") as run:
            with self.assertRaisesRegex(BandError, "^DEVICE_BUSY$"):
                cli.execute("check", dict(REQ, auth_key=ROUTE, allow_session="SPP"))
            q.assert_not_called()
            run.assert_not_called()

    def test_missing_legacy_record_and_missing_permission_never_dial(self):
        with patch.object(cli, "paired_devices", return_value=[]), \
             patch.object(windows, "_query") as q, patch.object(transport, "run") as run:
            for opts in [dict(REQ), dict(REQ, allow_session="SPP"), dict(REQ, auth_key=ROUTE)]:
                with self.assertRaises(BandError):
                    cli.execute("check", opts)
            q.assert_not_called()
            run.assert_not_called()

    def test_no_link_start_for_unsupported_secret_format(self):
        from OrbitDesk import live
        with patch.object(live, "running", return_value=False), patch.object(live.subprocess, "Popen") as process:
            for fake in (ROUTE + ".x", ROUTE[:-1]+"8", ".".join([KEY.hex(), "0"*12, APP])):
                with self.assertRaises(BandError):
                    live.start(dict(REQ, auth_key=fake, confirmed=True))
            process.assert_not_called()

    def test_negotiated_client_id_is_used_in_auth_only(self):
        from . import wire
        peer = SimulatedPeer()
        with patch.object(peer, "sendall", wraps=peer.sendall) as sent:
            session = transport._Session(peer)
            session.authenticate(KEY, client_id=APP)
        requests = []
        for call in sent.call_args_list:
            kind, _, body = wire.Decoder().read(call.args[0])
            if kind == wire.DATA and body.startswith(wire.PLAIN):
                requests.append(wire.unpack(body[2:]))
        info = wire.nested(requests[0], 3, 30)
        self.assertEqual(wire.one(info, 2), APP.encode("ascii"))
        self.assertEqual(wire.one(info, 3, int), 0)
        self.assertNotIn(APP.encode("ascii"), wire.one(requests[1], 3))
