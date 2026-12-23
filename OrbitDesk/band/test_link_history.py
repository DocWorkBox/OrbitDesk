"""Selected-band Windows history must never leak a device address."""
import json
import unittest
from unittest.mock import patch
from datetime import datetime,timezone,timedelta
from OrbitDesk.band import windows,BandError
from OrbitDesk.band import link_history as h

T=datetime(2026,12,19,12,45,0,tzinfo=timezone.utc)
D=windows.Device(0x010203040506,False,True,False)
def xml(age=32,value='(01:02:03:04:05:06)',eid='16',provider='BTHUSB',rid=5):
    stamp=(T-timedelta(seconds=age)).isoformat()
    return f"""<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event"><System>
    <Provider Name="{provider}"/><EventID Qualifiers="123">{eid}</EventID><TimeCreated SystemTime="{stamp}"/>
    <EventRecordID>{rid}</EventRecordID><Channel>System</Channel></System><EventData><Data></Data><Data>{value}</Data><Binary>1234</Binary></EventData></Event>"""


class HistoryTests(unittest.TestCase):
    def test_only_selected_and_aggregate(self):
        sample=h.reduce([xml(65,rid=1),xml(50,rid=2),xml(936,rid=3),xml(-18,rid=4),xml(10),xml(10),
                         xml(3,'(11:22:33:44:55:66)',rid=6),xml(eid='18'),xml(provider='Test')],D.address,T)
        self.assertEqual(sample,{'result':'recent','failures':3,'age_s':10,'limited':False})
        self.assertNotIn('01:02',json.dumps(sample))
        self.assertNotIn('1234',json.dumps(sample))

    def test_other_band_bad_shape_and_time(self):
        self.assertEqual(h.reduce([xml(value='(11:22:33:44:55:66)')],D.address,T)['result'],'none')
        for item in ('wrong','<Event/>','<!DOCTYPE x>'+xml(),xml(value='test'),xml(value='prefix (01:02:03:04:05:06) suffix'),
                xml().replace('SystemTime=','Other='),xml().replace('+00:00',''),xml().replace('</EventData>','<Data>(10:20:30:40:50:60)</Data></EventData>')):
            self.assertEqual(h.reduce([item],D.address,T)['result'],'unavailable')
        sample=h.reduce([xml(age=900),xml(age=901,rid=6),xml(age=-1,rid=7)],D.address,T)
        self.assertEqual(sample['failures'],1)
        self.assertEqual(sample['age_s'],900)

    def test_capped_reads_do_not_claim_clear(self):
        result=h.reduce([xml(value='(11:22:33:44:55:66)',rid=i+1) for i in range(75)],D.address,T)
        self.assertTrue(result['limited'])
        self.assertEqual(result['result'],'unavailable')
        result=h.reduce([xml(rid=i+1) for i in range(70)],D.address,T)
        self.assertTrue(result['limited'])
        self.assertEqual(result['failures'],h.MAX)
        self.assertEqual(result['result'],'recent')
        partial=h.reduce([xml(),'bad'],D.address,T)
        self.assertEqual(partial,dict(result='recent',age_s=32,limited=True,failures=1))

    def test_device_validation_before_query(self):
        with patch.object(h,'events') as query,patch.object(h,'paired_devices',return_value=[D]) as enum:
            for x in ('','1234',False,'F'*16,None):
                with self.assertRaisesRegex(BandError,'SELECT_DEVICE'):h.inspect(x)
            enum.assert_not_called()
            with self.assertRaisesRegex(BandError,'DEVICE_NOT_FOUND'):h.inspect('a'*16)
            enum.return_value=[D,D]
            with self.assertRaisesRegex(BandError,'DEVICE_NOT_FOUND'):h.inspect(D.identifier)
            query.assert_not_called()

    def test_local_no_address_output(self):
        with patch.object(h,'events',return_value=[]) as ev,patch.object(h,'paired_devices',return_value=[D]) as enum:
            r=h.inspect(D.identifier)
            self.assertEqual(r,dict(result='none',age_s=None,failures=0,limited=False))
            enum.assert_called_once_with()
            ev.assert_called_once_with()
            ev.side_effect=PermissionError('private')
            self.assertEqual(h.inspect(D.identifier),dict(result='unavailable',age_s=None,failures=0,limited=True))

    def test_worker_only_deliberate_call(self):
        from OrbitDesk import worker
        with patch.object(h,'inspect',return_value={'result':'none'}) as f:
            for args in ({},{'device_id':'0000111122223333','provider':'any'},{'device_id':0}):
                self.assertFalse(worker.handle(dict(action='bandHistory',args=args))['ok'])
            f.assert_not_called()
            self.assertEqual(worker.handle(dict(action='bandHistory',args={'device_id':D.identifier}))['result'],'none')
            f.assert_called_once_with(D.identifier)

if __name__=='__main__':unittest.main()
