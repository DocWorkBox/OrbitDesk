"""Host/worker/update protocol and interruption safety."""
from pathlib import Path
import importlib.util
from unittest import TestCase, main
from unittest.mock import patch

from OrbitDesk import VERSION, worker, live
from OrbitDesk.voice import station

HERE=Path(__file__).resolve().parent


class UpdateWiring(TestCase):
    def test_only_interactive_newer_desktop_may_start(self):
        desk=(HERE/'Desk.cs').read_text('utf-8-sig')
        self.assertIn('"installDesktop"',desk)
        self.assertIn('"cancelDesktop"',desk)
        self.assertEqual(VERSION,'1.0.2')
        host=(HERE/'DesktopUpdate.cs').read_text('utf-8-sig')
        for word in ('ActivePairWindow()','!gotStatus','PhoneKit.Included','--prepare-desktop',
                     'UPDATE_CALL','RadioJob','UPDATE_BUSY','cancelDesktop','UPDATE_SIGNATURE',
                     'Orbit.Update','DesktopUpdateBusy'):
            self.assertIn(word,host)
        for action in ('installDesktop','cancelDesktop','prepareDesktop','applyDesktop'):
            with self.assertRaises(worker.Refused):
                worker.dispatch(action,dict(version='1.2.3'))

    def test_private_worker_has_no_live_path_in_source_mode(self):
        with patch('sys.argv',['OrbitWorker.exe','--prepare-desktop']),patch.object(worker,'FROZEN',False):
            self.assertEqual(worker.main(),2)
        self.assertIn('--prepare-desktop',(HERE/'worker.py').read_text('utf-8-sig'))

    def test_embedded_update_agent_and_smoke_gate(self):
        build=(HERE/'build.ps1').read_text('utf-8-sig')
        for name in ('UpdateSwap.cs','Deployment.cs','DesktopUpdate.cs','Orbit.Update'):
            self.assertIn(name,build)
        swap=(HERE/'UpdateSwap.cs').read_text('utf8')
        for text in ('ConfirmTree','WaitForExit','Exchange(','--self-test','--overview','--restore-standby'):
            self.assertIn(text,swap)
        self.assertNotIn('.Kill(',swap)
        self.assertNotIn('cmd.exe',swap)
        self.assertNotIn('powershell',swap.lower())

    def test_pause_does_not_write_explicit_stop_or_hang_up_an_active_call(self):
        self.assertIsNotNone(importlib.util.find_spec('OrbitDesk.update_idle'))
        from OrbitDesk import update_idle
        with patch.object(update_idle,'signal',return_value=True),patch.object(worker,'FROZEN',False):
            self.assertTrue(station.update_idle.pause('voice'))
            self.assertTrue(live.update_idle.pause('band'))
            with self.assertRaises(ValueError):update_idle.pause('mcp')
        source=(HERE/'voice'/'station.py').read_text('utf-8')
        # The dedicated dial path must never interpret an update as hangup.
        stopped=source.split('def stopped():\n            nonlocal by_key')[1].split('result=web.dial')[0]
        self.assertNotIn('update_idle',stopped)
        self.assertNotIn('update_idle',source.split('def paused():')[1].split('\n\n')[0])
        self.assertIn('update_idle.pause("voice")',source)

    def test_signing_tool_not_part_of_frozen_worker(self):
        src=(HERE/'qa'/'payload.py').read_text('utf-8')
        for module in ('OrbitDesk.publish_update','OrbitDesk.desktop_update','OrbitDesk.update_feed','OrbitDesk.delta'):
            self.assertIn(module,src)


if __name__=='__main__':
    main()
