"""The setup preflight returns two finite states and never requests permission."""
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from OrbitDesk import worker as w

class TestAccess(unittest.TestCase):
    def setUp(self):
        self.root=Path(w.__file__).resolve().parent.parent
        self.native=self.root/'work'/'ptt'
        stub=patch.object(w.subprocess,'run')
        self.run=stub.start()
        self.addCleanup(stub.stop)
        for item in (patch.object(w.docks,'chosen',side_effect=AssertionError('no dock required')),
                     patch.object(w,'status',side_effect=AssertionError('no device request')),
                     patch.object(w,'spawn',side_effect=AssertionError('no host launch'))):
            item.start()
            self.addCleanup(item.stop)

    def invoke(self):
        return w.handle(dict(action='checkAccess',args={}))

    def test_all_states_without_account_or_device(self):
        for radio in ('READY','MISSING','OFF','DISABLED','NO_CLASSIC','UNKNOWN'):
            for mic in ('ALLOWED','DENIED_USER','DENIED_SYSTEM','PROMPT','UNKNOWN'):
                self.run.return_value=SimpleNamespace(
                    returncode=0,stdout=f'ORBIT_SETUP_V1 {radio} {mic}\r\n'.encode('ascii'))
                self.assertEqual(self.invoke(),dict(ok=True,radio=radio,mic=mic))
        self.assertEqual(self.run.call_count,30)
        args,kw=self.run.call_args
        self.assertEqual(args[0],[str(w.web.BASE/'DockWakeInput.exe'),'--check-access'])
        self.assertEqual(kw['cwd'],w.web.BASE)
        self.assertEqual(kw['creationflags'],w.audio.FLAGS)
        self.assertEqual(kw['stdin'],subprocess.DEVNULL)
        self.assertEqual(kw['stderr'],subprocess.DEVNULL)
        self.assertEqual(kw['stdout'],subprocess.PIPE)
        self.assertLessEqual(kw['timeout'],7)
        self.assertFalse(kw.get('shell'))

    def test_fail_closed_on_other_output_or_stalled_helper(self):
        good=b'ORBIT_SETUP_V1 READY ALLOWED'
        for payload in (good+b' account',good+b'\n'+good,b'OK',good+b'\x00',b'',
                        b'ORBIT_SETUP_V1 READY Active',b'ORBIT_SETUP_V1 USERRAW DENIED_USER',b'\xf8',b' ' + good):
            self.run.return_value=SimpleNamespace(returncode=0,stdout=payload)
            self.assertEqual(self.invoke(),dict(ok=True,radio='UNKNOWN',mic='UNKNOWN'))
        self.run.return_value=SimpleNamespace(returncode=2,stdout=good+b'\n')
        self.assertEqual(self.invoke(),dict(ok=True,radio='UNKNOWN',mic='UNKNOWN'))
        for e in (PermissionError('path'),subprocess.TimeoutExpired('detail',7),FileNotFoundError()):
            self.run.side_effect=e
            self.assertEqual(self.invoke(),dict(ok=True,radio='UNKNOWN',mic='UNKNOWN'))

    def test_fixed_args_only(self):
        for x in ({'name':'other'},{'ask':True},{'action':'scan'},{'toggle':1}):
            self.assertEqual(w.handle(dict(action='checkAccess',args=x)),
                             dict(ok=False,error='INVALID_ARGUMENTS'))
        self.run.assert_not_called()

    def test_native_api_is_read_only(self):
        helper=(self.native/'DockAccess.cs').read_text('utf-8-sig')
        for s in ('RequestAccess','RequestPermission','GetUserMedia','SetState','MediaCapture','StartCapture',
                  'EnumerateDevices','EnumerateAudio','Process.Start','BluetoothDevice.','MicrophoneAccessChanged',
                  'DeviceInformation','DockInput.','Registry','System.IO','Endpoint','DeviceId','Address','Settings.'):
            self.assertNotIn(s,helper)
        for s in ('Create("microphone")','.CheckAccess()','BluetoothAdapter.GetDefaultAsync()',
                  'GetRadioAsync()','IsClassicSupported','UserPromptRequired','DeniedBySystem','DeniedByUser'):
            self.assertIn(s,helper)
        main=(self.native/'DockWakeInput.cs').read_text('utf-8-sig').split('static int Main(',1)[1]
        self.assertLess(main.index('"--check-access"'),main.index('!DockTarget.Valid'))
        self.assertIn('DockAccess.cs',(self.native/'build_wake.ps1').read_text('utf-8-sig'))
        self.assertIn('"checkAccess"',(self.root/'OrbitDesk/Desk.cs').read_text('utf-8-sig'))

if __name__=='__main__':unittest.main()
