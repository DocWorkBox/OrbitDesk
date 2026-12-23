"""Windows snapshots and synthetic edge sequences only. No call, mixer or Bluetooth."""
from datetime import datetime,timedelta,timezone
import json
from unittest import TestCase
from unittest.mock import patch
from . import dock_history as h,worker,winlog,docks,usbview

NOW=datetime(2026,12,20,12,tzinfo=timezone.utc)
LABEL="小米手环多功能桌搭01AF"


def record(rid,ms,dev,state,*,name=None,channel="Microsoft-Windows-Audio/Operational",event=65):
    time=NOW+timedelta(milliseconds=ms)
    label=name if name is not None else LABEL+(" Hands-Free" if dev in ("headset","mic") else "")
    return f"""<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event">
    <System><Provider Name="Microsoft-Windows-Audio"/><EventID>{event}</EventID><EventRecordID>{rid}</EventRecordID>
    <Channel>{channel}</Channel><TimeCreated SystemTime="{time.isoformat()}"/></System>
    <EventData><Data Name="flow">{int(dev=="mic")}</Data><Data Name="DeviceName">{label}</Data>
    <Data Name="NewState">{state}</Data><Data Name="DeviceId">private-{dev}</Data></EventData></Event>"""


def run(rows):
    return h.reduce(rows,"01AF",NOW)


class USBTimeComparison(TestCase):
    def test_after_reconnection_the_pnp_event_can_replace_a_cleared_removal_time(self):
        example=r'USB\VID_3654&PID_4655\DESK_123'
        event=f"""<Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event">
        <System><Provider Name="Microsoft-Windows-Kernel-PnP"/><EventID>1010</EventID>
        <Channel>Microsoft-Windows-Kernel-PnP/Device Management</Channel>
        <TimeCreated SystemTime="{(NOW-timedelta(seconds=871)).isoformat()}"/></System>
        <EventData><Data Name="DeviceInstanceId">USB\\VID_3654&amp;PID_4655\\DESK_123</Data></EventData></Event>"""
        def pnp(*,identities):
            identities.append(example)
            return [(True,int(NOW.timestamp())-50,None)]
        with patch.object(usbview,'_read',side_effect=pnp),patch.object(winlog,'_read',return_value=[event]) as query:
            sample=dict(age_s=1000,back_ms=950000)
            self.assertEqual(h.removal_offset(sample,NOW),129)
            log,expression,cap=query.call_args.args
            self.assertEqual(log,'Microsoft-Windows-Kernel-PnP/Device Management')
            self.assertIn('EventID=1010',expression)
            self.assertIn('86400000',expression)
            self.assertIn(example,expression)
            self.assertLessEqual(cap,3)
            for bad in [event.replace('DESK_123','OTHER'),event.replace('1010','1000'),
                        event.replace('Kernel-PnP','Other'),event.replace('Device Management','Other'),
                        event.replace('+00:00',''),event.replace('DeviceInstanceId','Wrong'),None,'<!DOCTYPE xyz>']:
                query.return_value=[bad]
                self.assertIsNone(h.removal_offset(sample,NOW))
            query.side_effect=PermissionError('private')
            self.assertIsNone(h.removal_offset(sample,NOW))

    def test_pnp_query_rejects_untrusted_device_paths(self):
        with patch.object(winlog,'_read') as query:
            for name in [None,'',123,"USB\\VID_3654&PID_4655\\A' or true",
                         'USB\\VID_3654&PID_4655\\A\n','USB\\VID_3654&PID_4655&MI_00\\A',
                         'USB\\VID_3654&PID_4655\\AAA\\B','USB\\VID_0000&PID_4655\\A']:
                self.assertIsNone(winlog.usb_removal(name,int(NOW.timestamp())))
            query.assert_not_called()

    def test_only_one_recent_unambiguous_removal_close_to_the_last_audio_loss(self):
        second=int(NOW.timestamp())
        for offset in [-600,-133,-1,0,1,128,600]:
            when=second-1000+offset
            for row in [(True,second-10,when),(False,when-3000,when)]:
                with patch.object(usbview,'_read',return_value=[row]):
                    self.assertEqual(h.removal_offset(dict(age_s=1000,back_ms=None),NOW),offset)
            with patch.object(usbview,'_read',return_value=[(True,second-10,when)]):
                self.assertEqual(h.removal_offset(dict(age_s=1000,back_ms=990000),NOW),offset)

    def test_skip_stale_or_contradictory_power_evidence_and_ambiguous_hardware(self):
        second=int(NOW.timestamp())
        good=(True,second-10,second-880)
        for rows in [[],[good,good],[(False,None,second-880)],[(None,second-10,second-880)],
                     [(False,second-10,second-880)],[(True,second-900,second-880)],
                     [(True,second+5,second-880)],[(True,second-10,second-399)],
                     [(True,second-10,second-1601)],[(True,second-10,0)]]:
            with patch.object(usbview,'_read',return_value=rows):
                self.assertIsNone(h.removal_offset(dict(age_s=1000,back_ms=None),NOW))
        with patch.object(usbview,'_read',return_value=[good]):
            self.assertIsNone(h.removal_offset(dict(age_s=1000,back_ms=118000),NOW))
        with patch.object(usbview,'_read',side_effect=OSError('unavailable')):
            self.assertIsNone(h.removal_offset(dict(age_s=1000,back_ms=None),NOW))

    def test_no_usb_probe_for_empty_logs_or_partial_results(self):
        with patch.object(winlog,'dock_records',return_value=[]),patch.object(h,'removal_offset',return_value=129) as attempt:
            self.assertEqual(h.inspect('01AF')['count'],0)
            rows=first()+[record(i+200,-50,'mic',8) for i in range(h.MAX)]
            limited=h.reduce(rows,"01AF",NOW,include_usb=True)
            self.assertTrue(limited["limited"])
            self.assertNotIn('usb_offset_s',limited['episodes'][0])
            attempt.assert_not_called()
            self.assertEqual(h.reduce(first(),"01AF",NOW,include_usb=True)['episodes'][0]['usb_offset_s'],129)
            attempt.assert_called_once()

    def test_matching_is_stable_across_a_wall_clock_boundary(self):
        loss=[record(1,-500000,"stereo",1),record(2,-499900,"mic",1),
              record(3,-200667,"stereo",8),record(4,-200387,"mic",8)]
        with patch.object(usbview,"last_removal",return_value=NOW.timestamp()-71.818):
            for ms in (0,100,360,880,999,1356):
                report=h.reduce(loss,"01AF",NOW+timedelta(milliseconds=ms),include_usb=True)
                self.assertEqual(report["episodes"][0]["usb_offset_s"],129)


def connected():
    return [record(1,-120000,"mic",8),record(2,-119900,"stereo",8),
            record(3,-119800,"headset",1),record(4,-119700,"stereo",1),record(5,-119600,"mic",1)]


def first():
    return connected()+[record(6,-80651,"stereo",8),record(7,-80516,"headset",8),record(8,-80391,"mic",8)]


def recovered():
    return first()+[record(9,-42300,"headset",8),record(10,-40900,"mic",8),
                    record(11,-40500,"headset",1),record(12,-40300,"stereo",1),record(13,-40000,"mic",1)]


class AudioHistory(TestCase):
    def test_match_real_stagger_and_collapse_multiple_outputs(self):
        rows=recovered()+[record(14,-10302,"stereo",8),record(15,-10127,"mic",8),record(16,-10000,"headset",8)]
        r=run(rows[::-1]+rows)
        self.assertEqual(r,dict(result="found",count=2,limited=False,episodes=[
            dict(age_s=10,spread_ms=302,before_s=29,first="speaker",back_ms=None),
            dict(age_s=80,spread_ms=260,before_s=38,first="speaker",back_ms=40391)]))
        for tag in ("2026","01AF","private","TimeCreated","Device","Hands-Free"):self.assertNotIn(tag,json.dumps(r))

    def test_history_intervals_do_not_shift_with_query_time(self):
        # The same Windows event pair must give the same duration when
        # requested at a different sub-millisecond phase.
        rows=connected()+[record(6,-80651.409,"stereo",8),record(7,-80516.111,"headset",8),
              record(8,-80391.025,"mic",8),record(9,-40100.911,"stereo",1),
              record(10,-40000.413,"mic",1)]
        expected=[dict(age_s=80,spread_ms=260,before_s=38,first="speaker",back_ms=40391)]
        for micros in (0,100,225,401,470,499,500,501,600,800,999):
            with self.subTest(microseconds=micros):
                self.assertEqual(h.reduce(rows,"01AF",NOW+timedelta(microseconds=micros))["episodes"],expected)

    def test_durations_are_compared_before_display_rounding(self):
        # Exactly two seconds is accepted. A missing microsecond of
        # stability, or an extra microsecond of separation, is not.
        pair=[record(1,-3000,"mic",1),record(2,-3000,"stereo",1)]
        lost=[record(3,-1000,"mic",8),record(4,-800,"stereo",8)]
        self.assertEqual(run(pair+lost)["count"],1)
        self.assertEqual(run([pair[0],record(2,-2999.999,"stereo",1)]+lost)["count"],0)
        exact=connected()+[record(6,-12000,"stereo",8),record(7,-11500,"mic",8)]
        self.assertEqual(run(exact+[record(8,-10000,"headset",8)])["count"],1)
        self.assertEqual(run(exact+[record(8,-9999.999,"headset",8)])["count"],0)
        back=first()+[record(9,-2000,"stereo",1),record(10,-1999.999,"mic",1)]
        self.assertIsNone(run(back)["episodes"][0]["back_ms"])

    def test_timestamp_order_and_subsecond_age(self):
        rows=connected()+[record(6,-1009,"stereo",8),record(7,-999.997,"mic",8),
                          record(8,-999.999,"headset",8)]
        self.assertEqual(run(rows)["result"],"unavailable")
        rows[-1]=record(8,-999.992,"headset",8)
        self.assertEqual(run(rows)["episodes"][0]["age_s"],0)

    def test_available_duration_stops_at_first_port_and_resets_after_partial(self):
        # Partial loss, then an early recovery. The next event starts a
        # new uninterrupted observation even when an extra output exists.
        rows=connected()+[record(6,-80403,"mic",8),record(7,-80001,"mic",1),
                          record(8,-70020,"stereo",8),record(9,-68100,"mic",8),
                          record(10,-68020,"headset",8)]
        self.assertEqual(run(rows)["episodes"],[
            dict(age_s=68,spread_ms=2000,before_s=9,first="speaker",back_ms=None)])
        self.assertEqual(run(rows[6:])["count"],0)
        # The previous failed stop does not contribute time to the new interval.
        self.assertEqual(run(rows[:7]+[record(8,-78500,"mic",8),record(9,-78400,"stereo",8),
            record(10,-78200,"headset",8)])["count"],0)

    def test_missing_arrivals_preserve_exact_loss_edges_without_inventing_a_restart(self):
        events=[record(1,-400249,"stereo",8),record(2,-400126,"headset",8),record(3,-400000,"mic",8)]
        with patch.object(usbview,'last_removal',return_value=NOW.timestamp()-265):
            report=h.reduce(events,"01AF",NOW,include_usb=True)
        self.assertEqual(report,{"result":"partial","limited":False,"count":0,"episodes":[],
            "ports":{"age_s":400,"first":"speaker","spread_ms":249,"usb_offset_s":135}})
        self.assertNotIn("private",json.dumps(report))
        for incomplete in (events[:2],events[2:],events[:2]+[record(4,-397100,"mic",8)],
                           events+[record(4,-330000,"stereo",2)]):
            self.assertNotIn("ports",run(incomplete))
        self.assertNotIn("ports",run(connected()+[record(6,-30000,"headset",8),record(7,-29900,"mic",8)]))
        restarted=events+[record(4,-97000,"stereo",8),record(5,-96300,"mic",8),
                          record(6,-96000,"stereo",1),record(7,-95500,"mic",1)]
        self.assertEqual(run(restarted)["ports"]["spread_ms"],249)

    def test_unconfirmed_or_partial_edges_are_not_a_complete_outage(self):
        for a in ([],connected(),connected()[:2],connected()+[record(6,-90000,"mic",8)],
                  connected()+[record(6,-70000,"stereo",8),record(7,-69900,"mic",8)],
                  connected()+[record(6,-90000,"mic",8),record(7,-81000,"stereo",8),record(8,-80000,"headset",8)],
                  [record(1,-3000,"mic",1),record(2,-2800,"stereo",1),record(3,-2500,"mic",8),record(4,-2222,"stereo",8)],
                  connected()+[record(6,-82000,"mic",2)]+first()[5:],
                  connected()+[record(6,-82000,"mic",4)]+first()[5:]):
            self.assertFalse(run(a)["episodes"])
        rows=first()+[record(9,-800,"stereo",1),record(10,-700,"mic",1)]
        self.assertIsNone(run(rows)["episodes"][0]["back_ms"])

    def test_mic_before_speaker_and_same_tick(self):
        for offset,kind in ((0,"same"),(225,"mic")):
            data=connected()+[record(6,-90000-offset,"mic",8),record(7,-90000,"stereo",8),record(8,-90000,"headset",8)]
            self.assertEqual(run(data)["episodes"],[dict(age_s=90,spread_ms=offset,before_s=29,first=kind,back_ms=None)])

    def test_excludes_lookalikes_other_channels_future_and_bad_events(self):
        for changed in (dict(name=LABEL+"1"),dict(name="other "+LABEL),dict(name=LABEL.lower()),
                        dict(channel="System"),dict(event=66)):
            rows=first()[:7]+[record(8,-80391,"mic",8,**changed)]
            self.assertEqual(run(rows)["count"],0)
        for stamp in (800,-86401000):
            self.assertEqual(run(first()[:7]+[record(8,stamp,"mic",8)])["count"],0)
        for a in (None,"private",b"<Event/>","<!DOCTYPE event>"+first()[-1],
                  first()[-1].replace("flow","DeviceId"),first()[-1].replace("+00:00",""),
                  first()[-1].replace('SystemTime=', 'Private='),record(8,-80391,"mic",20)):
            r=run(first()[:7]+[a])
            self.assertTrue(r["limited"])
            self.assertEqual(r["count"],0)
            self.assertNotIn("private",str(r))

    def test_bounds_and_collision(self):
        r=run([record(i+1,-30000,"stereo",8) for i in range(h.MAX+10)])
        self.assertEqual(r,dict(result="unavailable",limited=True,episodes=[],count=0))
        self.assertEqual(run(first()+[record(8,-80000,"mic",1)])["result"],"unavailable")

    def test_no_arbitrary_filter_no_leaks(self):
        with patch.object(winlog,"_read",return_value=[]) as f:
            for bad in (None,"","AB2","12345","cafe","ABCD' or true","１２３４","A00A\n",42):
                with self.assertRaises(ValueError):winlog.dock_records(bad)
            f.assert_not_called()
            winlog.dock_records("01AF")
            channel,q,limit=f.call_args.args
            self.assertEqual((channel,limit),("Microsoft-Windows-Audio/Operational",h.MAX))
            for txt in ["EventID=65","86400000",LABEL+" Hands-Free","DeviceName"]:self.assertIn(txt,q)

    def test_only_explicit_current_unique_selection(self):
        with patch.object(docks,"configure",return_value="01AF") as config,patch.object(docks,"chosen",return_value="01AF") as choice,patch.object(winlog,"dock_records",return_value=[]) as read:
            def req(args):return worker.handle(dict(action="dockHistory",args=args))
            for args in ({},{"suffix":"ab12"},{"suffix":"01AF","hours":48},{"suffix":1}):
                self.assertFalse(req(args)["ok"])
            config.assert_not_called()
            self.assertFalse(req({"suffix":"0123"})["ok"])
            config.return_value=None
            self.assertFalse(req({"suffix":"01AF"})["ok"])
            read.assert_not_called()
            config.return_value="01AF"
            self.assertEqual(req({"suffix":"01AF"})["result"],"none")
            read.assert_called_once_with("01AF")
            read.side_effect=PermissionError("private")
            failed=req({"suffix":"01AF"})
            self.assertEqual(failed["result"],"unavailable")
            self.assertNotIn("private",str(failed))
            choice.return_value="2222"
            self.assertFalse(req({"suffix":"01AF"})["ok"])
