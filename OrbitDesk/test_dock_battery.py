"""Test the Windows power hint without requesting radio or device access."""
import json
import os
from unittest import TestCase
from unittest.mock import patch
from uuid import UUID

from OrbitDesk import dock_battery as battery


GROUP = UUID('ae4fd08e-61d4-42c6-8706-14aed22b4729')
OTHER = UUID('ae4fd08e-61d4-42c6-8706-14aed22b472a')


class DockBattery(TestCase):
    def setUp(self):
        self.pin = battery.stamp(GROUP)
        self.env = patch.dict(os.environ, ORBIT_DOCK_PIN=self.pin, ORBIT_DOCK_SUFFIX='1234')
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_target_identity_and_hands_free_service_required_before_read(self):
        for group,service in [(OTHER,'BthHFEnum'),(None,'BthHFEnum'),(UUID(int=0),'BthHFEnum'),
                              (str(GROUP),'BthHFEnum'),(GROUP,'other'),(GROUP,None)]:
            def prop(key,kind):
                self.assertIsNot(key,battery.LEVEL)
                return group if key is battery.CONTAINER else service
            self.assertIsNone(battery.match(self.pin,prop))
        for n in (0,27,100):
            def prop(key,kind):
                if key is battery.CONTAINER:return GROUP
                if key is battery.SERVICE:return 'BthHFEnum'
                self.assertIs(key,battery.LEVEL)
                return n
            self.assertEqual(battery.match(self.pin,prop),(n,))

    def test_suppress_duplicates_malformed_numbers_missing_and_wrong_target(self):
        with patch.object(battery,'read') as read:
            for suffix in ('5678','1234 ',None,1234):
                self.assertIsNone(battery.percent(suffix))
            for invalid in ('0'*32,'invalid','ABCD'*8,''):
                with patch.dict(os.environ,ORBIT_DOCK_PIN=invalid):
                    self.assertIsNone(battery.percent('1234'))
            read.assert_not_called()
            for rows in ([],[(9,),(9,)],[(0,),(None,)],[(100,),(99,)]):
                read.return_value=rows
                self.assertIsNone(battery.percent('1234'))
            for n in (False,True,-1,101,255,'42',None,99.99):
                read.return_value=[(n,)]
                self.assertIsNone(battery.percent('1234'))
            for n in (0,1,98,100):
                read.return_value=[(n,)]
                self.assertEqual(battery.percent('1234'),n)
            for error in (OSError('private'),OverflowError(),AttributeError(),ValueError()):
                read.side_effect=error
                self.assertIsNone(battery.percent('1234'))

    def test_windows_property_types_and_sizes_are_checked(self):
        p=battery.pnp
        service='BthHFEnum'
        self.assertEqual(p.decode(GROUP.bytes_le,p.GUID),GROUP)
        self.assertEqual(p.decode((service+'\0').encode('utf-16-le'),p.STRING),service)
        self.assertEqual(p.decode(b'\x00',p.BYTE),0)
        self.assertEqual(p.decode(b'\xff',p.BYTE),255)
        self.assertIs(p.decode(b'\xff',p.BOOL),True)
        self.assertIs(p.decode(b'\x00',p.BOOL),False)
        self.assertEqual(p.decode((12345).to_bytes(8,'little'),p.FILETIME),12345)
        for data,kind in [(b'',p.BYTE),(b'00',p.BYTE),(b'0',p.GUID),(b'0',p.FILETIME),
                          (b'\x01',p.BOOL),(b'000',p.STRING),(b'00',p.STRING),
                          (b'\0'*4,p.STRING),(b'\0'*258,p.STRING)]:
            self.assertIsNone(p.decode(data,kind))
        for name,identity in [('USB',None),('BTHENUM',object()),('COM',None)]:
            with self.assertRaises(ValueError):p.collect(name,None,match_id=identity)

    def test_visible_online_only_not_used_for_audio_or_export(self):
        from OrbitDesk import worker as w
        sample=dict(ok=True,dock_mics=1,dock_speakers=1,dock_audible=False,
                    dock_capture=False,dock_render=False,other_capture=False,other_render=False,dock_roles=0)
        with patch.object(w,'band_exec',return_value={'devices':[]}),patch.object(w.audio,'snapshot',return_value=sample), \
             patch.object(w.docks,'chosen',return_value='1234'),patch.object(w.station,'status',return_value={}), \
             patch.object(w.docks,'configure',return_value='1234'),patch.object(w.usbview,'snapshot',return_value={'state':'unseen'}), \
             patch.object(battery,'percent',return_value=0) as read:
            self.assertNotIn('battery',w.status()['dock'])
            self.assertNotIn('battery',w.status(detail=True,export=True)['dock'])
            self.assertNotIn('battery',w.handle({'action':'exportDiagnostics'})['report']['dock'])
            sample['dock_mics']=0
            self.assertNotIn('battery',w.status(detail=True)['dock'])
            read.assert_not_called()
            sample['dock_mics']=1
            d=w.status(detail=True)['dock']
            read.assert_called_once_with('1234')
            self.assertEqual(d['battery'],0)
            self.assertTrue(d['safe'])
            self.assertNotIn(self.pin,json.dumps(d))
            for invalid in (True,101,-1,None,'private'):
                read.return_value=invalid
                self.assertNotIn('battery',w.status(detail=True)['dock'])
