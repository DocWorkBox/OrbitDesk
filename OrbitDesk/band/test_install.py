"""Regression tests for actual Windows pacing, progress and no retransmission."""
from __future__ import annotations
import json
import unittest
from unittest.mock import patch
from . import __main__ as cli, transport, BandError, PACKAGE, VERSION, dry_run
from .test_band import D, KEY, REQ, SimulatedPeer


class Clock:
    def __init__(self, step=0.079):
        self.now=0.
        self.step=step

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now+=seconds

    def pace(self):
        self.now+=self.step


class JoinDialTests(unittest.TestCase):
    def test_verified_update_can_dial_again_without_resending_the_app_or_login(self):
        from unittest.mock import Mock
        from OrbitDesk import live
        from dataclasses import replace
        from . import windows
        from pathlib import Path
        from tempfile import TemporaryDirectory
        clock=Clock()
        busy=SimulatedPeer(present=True,version=17)
        busy.connect=Mock(side_effect=TimeoutError())
        busy2=SimulatedPeer(present=True,version=17)
        busy2.connect=Mock(side_effect=TimeoutError())
        peer=SimulatedPeer(present=True,version=17)
        stream=live.FaceFeed()
        stream.join=True
        def wait(t):
            self.assertTrue(busy.closed)
            clock.sleep(t)
            return False
        held=replace(D,connected=True)
        # The initial lookup saw a free port. Two dials then timed out
        # before login. The Windows flag flickered during the release.
        def listed():
            t=clock.now
            if 9<=t<=10.5:return [D]
            return [held if t<42 else D]
        with TemporaryDirectory() as root,patch.object(live,"STOP",Path(root)/"stop"),\
                patch.object(live,"time",clock),patch.object(transport,"time",clock),\
                patch.object(stream.finished,"wait",side_effect=wait),\
                patch.object(transport.socket,"socket",side_effect=[busy,busy2,peer]) as make,\
                patch.object(transport._Session,"_pace"),patch.object(windows,"paired_devices",side_effect=listed),\
                patch.object(cli,"paired_devices",return_value=[D]),\
                patch("OrbitDesk.band.link.make_link",return_value=lambda s:{"connected":True}):
            result=cli.execute("link",dict(REQ,confirm=PACKAGE,allow_session="SPP"),stream=stream)
        self.assertEqual(result,{"connected":True})
        self.assertTrue(42<=clock.now<=61)
        self.assertEqual(make.call_count,3)
        self.assertTrue(busy.closed and busy2.closed and not busy.commands and not busy2.commands)
        self.assertTrue(peer.authenticated and peer.closed and not peer.parts)

    def test_link_retry_stops_at_login_and_never_retries_non_transient_errors(self):
        from unittest.mock import Mock
        for name in ("login","refused","stopped","exhausted"):
            with self.subTest(name=name):
                pages=[SimulatedPeer(present=True,version=17) for _ in range(3)]
                if name=="login":pages[0].recv=Mock(side_effect=TimeoutError())
                else:
                    for p in pages:p.connect=Mock(side_effect=PermissionError() if name=="refused" else TimeoutError())
                wait=Mock(return_value=name!="stopped")
                with patch.object(transport.socket,"socket",side_effect=pages) as make,patch.object(transport._Session,"_pace"):
                    with self.assertRaisesRegex(BandError,{"login":"LINK_TIMEOUT","refused":"TRANSPORT_ERROR"}.get(name,"BAND_DIAL_TIMEOUT")):
                        transport.run(D,KEY,link=lambda s:None,nfc_confirmed=True,allow_session=True,before_redial=wait)
                self.assertEqual(make.call_count,3 if name=="exhausted" else 1)
                self.assertEqual(wait.call_count,{"stopped":1,"exhausted":2}.get(name,0))

    def test_standalone_open_observe_and_old_sessions_cannot_request_redial(self):
        from unittest.mock import Mock
        for kwargs in (dict(launch=True),dict(),dict(link=lambda s:None,allow_session=False)):
            busy=SimulatedPeer(present=True,version=17)
            busy.connect=Mock(side_effect=TimeoutError())
            wait=Mock(return_value=True)
            with patch.object(transport.socket,"socket",return_value=busy) as make:
                with self.assertRaisesRegex(BandError,"BAND_DIAL_TIMEOUT"):
                    transport.run(D,KEY,nfc_confirmed=True,before_redial=wait,**kwargs)
            self.assertTrue(busy.closed)
            self.assertEqual(make.call_count,1)
            wait.assert_not_called()

    def test_elapsed_deadline_cancels_redial_after_system_sleep(self):
        from unittest.mock import Mock
        peer=SimulatedPeer(present=True,version=17)
        peer.connect=Mock(side_effect=TimeoutError())
        clock=Clock()
        def resumed(device,until):
            self.assertTrue(peer.closed)
            clock.sleep(until+1)
            return True
        with patch.object(transport.socket,"socket",return_value=peer) as make,patch.object(transport,"time",clock):
            with self.assertRaisesRegex(BandError,"BAND_DIAL_TIMEOUT"):
                transport.run(D,KEY,link=lambda s:None,allow_session=True,nfc_confirmed=True,before_redial=resumed)
            self.assertEqual(make.call_count,1)

    def test_port_wait_ends_on_stop_busy_timeout_or_changed_target(self):
        from OrbitDesk import live
        from . import windows
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from dataclasses import replace
        from unittest.mock import Mock
        for cause in ("stopped","wait_interrupted","busy","duplicate","unknown","missing","changed"):
            with self.subTest(cause=cause),TemporaryDirectory() as root:
                feed=live.FaceFeed()
                feed.join=True
                clock=Clock()
                stop=Path(root)/"stop"
                if cause=="stopped":stop.touch()
                if cause=="wait_interrupted":feed.finished.set()
                cases={"busy":[replace(D,connected=True)],"duplicate":[D,D],"missing":[],
                       "changed":[Mock(identifier=D.identifier,address=-1,connected=False)]}
                read=Mock(return_value=cases.get(cause,[D]))
                if cause=="unknown":read.side_effect=OSError()
                with patch.object(live,"time",clock),patch.object(live,"STOP",stop),\
                        patch.object(windows,"paired_devices",read),\
                        patch.object(feed.finished,"wait",side_effect=lambda t:clock.sleep(t) or feed.finished.is_set()):
                    valid=feed.wait_for_port(D,6.)
                self.assertEqual(valid,cause=="missing")
                self.assertLessEqual(clock.now,6.01)
                if cause=="busy":self.assertGreaterEqual(clock.now,5)


class UploadClock(unittest.TestCase):
    def test_only_retry_connect_before_any_traffic(self):
        from unittest.mock import Mock
        busy=SimulatedPeer(present=True,version=8)
        busy.connect=Mock(side_effect=TimeoutError())
        peer=SimulatedPeer(present=True,version=8)
        with patch.object(transport.socket,"socket",side_effect=[busy,peer]) as make,\
                patch.object(transport._Session,"_pace"),patch.object(transport.time,"sleep"):
            result=transport.run(D,KEY,update=True,nfc_confirmed=True,allow_session=True)
        self.assertEqual(result["installed_version"],19)
        self.assertEqual(make.call_count,2)
        self.assertTrue(busy.closed and not busy.commands)
        self.assertEqual(len(peer.parts),1944)
        self.assertEqual(peer.commands.count((20,1)),1)
        for failed in ("auth","prepare","send"):
            peer=SimulatedPeer(present=True,version=8,interrupt=failed=="send")
            if failed=="auth":peer.recv=Mock(side_effect=TimeoutError())
            if failed=="prepare":
                original=peer.recv
                def failed_ack(n):
                    if (20,1) in peer.commands:raise TimeoutError()
                    return original(n)
                peer.recv=failed_ack
            with patch.object(transport.socket,"socket",return_value=peer) as make,\
                    patch.object(transport._Session,"_pace"),patch.object(transport.time,"sleep"):
                with self.assertRaisesRegex(BandError,{"auth":"LINK_TIMEOUT","prepare":"UPLOAD_PREP_TIMEOUT","send":"INSTALL_UNVERIFIED"}[failed]):
                    transport.run(D,KEY,update=True,nfc_confirmed=True,allow_session=True)
                self.assertEqual(make.call_count,1)
                self.assertLessEqual(peer.commands.count((20,1)),1)

    def send(self, peer, clock, **args):
        sess=transport._Session(peer)
        sess.authenticate(KEY)
        with patch.object(transport, "time",clock), patch.object(sess, "_pace",clock.pace):
            return sess.install_verified(**args)

    def test_clock_with_normal_windows_rounding_allows_full_upload(self):
        size=dry_run()
        peer=SimulatedPeer()
        clock=Clock()
        got=self.send(peer,clock)
        self.assertGreater(clock.now,150)
        self.assertEqual((got,len(peer.parts)),(VERSION, size["blocks"]))
        self.assertEqual(peer.commands.count((20,1)),1)

    def test_deadline_is_bounded_and_never_restarts_uncertain_upload(self):
        peer=SimulatedPeer()
        clock=Clock(.5)
        with self.assertRaisesRegex(BandError,"^INSTALL_UNVERIFIED$"):
            self.send(peer,clock)
        self.assertLessEqual(clock.now,365)
        self.assertLess(len(peer.parts),dry_run()["blocks"])
        self.assertEqual(peer.commands.count((20,1)),1)

    def test_progress_counts_local_fragments_and_precedes_device_verification(self):
        events=[]
        peer=SimulatedPeer()
        total=dry_run()["blocks"]
        self.assertEqual(self.send(peer, Clock(), progress=lambda n,m: events.append((n,m,len(peer.parts),peer.commands[-1]))),VERSION)
        self.assertEqual((events[0][:2],events[-1][:2]),((0,total),(total,total)))
        self.assertTrue(all(m==total and n==count for n,m,count,_ in events))
        self.assertTrue(all(0<b[0]-a[0]<=64 for a,b in zip(events,events[1:])))
        self.assertLessEqual(len(events),70)
        self.assertNotEqual(events[-1][-1],(20,0))
        self.assertEqual(peer.commands[-1],(20,0))

    def test_reporting_errors_do_not_stop_a_transfer(self):
        def closed(*_):
            raise BrokenPipeError()
        peer=SimulatedPeer()
        self.assertEqual(self.send(peer,Clock(),progress=closed),VERSION)
        self.assertEqual(peer.commands.count((20,1)),1)

    def test_no_progress_when_rejected_and_no_confirmation_if_not_installed(self):
        for option in [dict(reject=True),dict(bad_ack=True),dict(no_commit=True)]:
            with self.subTest(option=option):
                peer=SimulatedPeer(**option)
                events=[]
                with self.assertRaises(BandError):
                    self.send(peer,Clock(),progress=lambda n,m:events.append((n,m)))
                self.assertEqual(bool(events),bool(option.get("no_commit")))
                if events:self.assertEqual(events[-1][0],events[-1][1])

    def test_progress_is_optional_and_never_contains_device_or_key(self):
        peer=SimulatedPeer()
        events=[]
        clk=Clock()
        with patch.object(transport, "time",clk), patch.object(transport._Session,"_pace",clk.pace), \
             patch.object(cli, "paired_devices",return_value=[D]), patch.object(transport.socket,"socket",return_value=peer):
            result=cli.execute("install",dict(REQ,confirm=PACKAGE),progress=lambda a,b:events.append((a,b)))
        self.assertTrue(result["installed"])
        self.assertEqual(result["installed_version"],VERSION)
        self.assertTrue(events)
        self.assertTrue(all(type(x) is int for pair in events for x in pair))
        self.assertNotIn(KEY.hex(),json.dumps(events))

if __name__=="__main__":unittest.main()
