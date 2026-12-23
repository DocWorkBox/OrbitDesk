"""User-selected return policy. Only local in-memory streams and temporary files."""
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from OrbitDesk import worker,live
from OrbitDesk.band import BandError
from OrbitDesk.band.test_passive import trace


class PassiveContract(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env=patch.multiple(live,HOME=Path(temp.name),**{k:Path(temp.name)/k for k in
              ("LOCK","STOP","WORK","ORDER","FACE","CANCEL","STATUS","MOTION")})
        env.start()
        self.addCleanup(env.stop)
        self.sample={"auth_key":"a"*32,"device_id":"c"*16}
        self.mobile={"phone_id":"b"*16}

    def test_no_scoped_cleanup_outside_the_link_root(self):
        self.assertEqual(live.MOTION.parent,live.HOME)
        guard=live.HOME/"other"/"motion.json"
        guard.parent.mkdir()
        guard.write_bytes(b'{"enabled":true,"level":2}')
        with patch.object(live,"MOTION",guard),patch.object(live,"execute") as invoke:
            with self.assertRaises(BandError):
                live.serve(BytesIO(json.dumps(self.sample).encode()))
            invoke.assert_not_called()
        self.assertEqual(guard.read_bytes(),b'{"enabled":true,"level":2}')

    def test_control_rebuild_uses_current_receipt_same_band_and_saved_switch(self):
        ident=self.sample['device_id']
        saved=live.motion_file(ident)
        live.save(saved,dict(enabled=True,level=2))
        live.save(live.motion_file("d"*16),dict(enabled=False,level=0))
        observed=[]
        def band(action,query,*,stream,emit):
            emit(dict(event="requested",authenticated=True,open_requested=True))
            for i,(_,raw) in enumerate(trace()):
                if i>4:break
                if i==1:live.MOTION.unlink(missing_ok=True)
                if i==2:
                    live.MOTION.unlink(missing_ok=True)
                    live.save(saved,dict(enabled=False,level=1))
                emit(dict(event="ack",receipt=dict(raw,build=19,sense="off",state="idle",prev=0)))
                observed.append(live.motion_selection(stream.motion_marker))
            return dict(reason="exit")
        with patch.object(live,"execute",side_effect=band),patch.object(live.DockSignal,"start"):
            live.serve(BytesIO(json.dumps(self.sample).encode()))
        self.assertEqual(observed[:2],[dict(enabled=True,level=2)]*2)
        self.assertEqual(observed[2:],[dict(enabled=False,level=1)]*3)
        self.assertFalse(live.MOTION.exists())
        self.assertEqual(live.load(saved),dict(enabled=False,level=1))

    def test_scope_only_on_two_confirmed_actions(self):
        for data in [self.mobile,self.sample]:
            for field in (False,1,None,"yes",[],{"seconds":3}):
                with patch.object(live.subprocess,"Popen") as proc, self.assertRaises(BandError):
                    live.start(dict(data,confirmed=True,observe_only=field),phone=data is self.mobile)
                proc.assert_not_called()
            with patch.object(live.subprocess,"Popen") as proc,patch.object(live.relay,"selected"),patch.object(
                    live,"info",return_value=dict(running=True,route="phone" if data is self.mobile else "direct",
                                                  state="LINKED")):
                proc.return_value.stdout.read.return_value=b"Y"
                proc.return_value.poll.return_value=None
                live.start(dict(data,confirmed=True,observe_only=True),phone=data is self.mobile)
                args=json.loads(proc.return_value.stdin.write.call_args.args[0])
                self.assertEqual(args,dict(data,observe_only=True))
                self.assertNotIn("observe_only",str(proc.call_args))
            with self.assertRaises(BandError):
                live.start(dict(data,confirmed=False,observe_only=True),phone=data is self.mobile)

    def test_only_the_current_direct_child_can_attest_the_attempt(self):
        for reply,verified in [(b"Y",True),(b"",False),(b"N",False),(b"YY",False)]:
            ticks=iter([0,1,18])
            with patch.object(live.subprocess,"Popen") as proc,patch.object(
                    live,"info",return_value=dict(running=True,route="direct",state="ACK",ack=131)),patch.object(
                    live.time,"monotonic",side_effect=lambda:next(ticks)),patch.object(live.time,"sleep"):
                def signal(n):
                    self.assertEqual(n,1)
                    return reply
                proc.return_value.stdout.read.side_effect=signal
                proc.return_value.poll.return_value=None
                answer=live.start(dict(self.sample,confirmed=True))
                self.assertIs(answer.get("authenticated",False),verified)
                self.assertIs(answer.get("installed",False),verified)
                self.assertNotIn(self.sample["auth_key"],str(answer)+str(proc.call_args))
                self.assertEqual(proc.call_args.kwargs['stdout'],live.subprocess.PIPE)

    def test_receipt_pipe_proves_launch_only_once_after_authenticated_app_lookup(self):
        valid=dict(event='requested',authenticated=True,open_requested=True,screen_verified=False)
        for row,expected in [(valid,b"Y"),(dict(valid,event="sent"),b""),
                (dict(valid,authenticated=1),b""),(dict(valid,open_requested=False),b""),
                (dict(event="requested"),b"")]:
            proof=BytesIO()
            def band(action,query,*,stream,emit):
                emit(row);emit(row)
                return dict(reason="exit")
            with patch.object(live,"execute",side_effect=band):
                live.serve(BytesIO(json.dumps(self.sample).encode()),proof)
            self.assertEqual(proof.getvalue(),expected)
            self.assertNotIn(self.sample['auth_key'],live.STATUS.read_text())
        proof=BytesIO()
        with patch.object(live.relay,'run',side_effect=lambda phone,stream,emit,stop:emit(valid)):
            live.serve(BytesIO(json.dumps(self.mobile).encode()),proof)
        self.assertEqual(proof.getvalue(),b"")

    def test_late_proof_does_not_break_the_link_if_the_ui_has_stopped_waiting(self):
        closed=BytesIO();closed.close()
        def band(action,query,*,stream,emit):
            emit(dict(event="requested",authenticated=True,open_requested=True))
            return dict(reason="exit")
        with patch.object(live,"execute",side_effect=band):
            live.serve(BytesIO(json.dumps(self.sample).encode()),closed)
        self.assertEqual(live.info()["state"],"OFF")

    def test_no_command_or_implicit_downgrade_after_bad_mode(self):
        for args in (dict(self.mobile,observe_only=False),dict(self.sample,observe_only="yes"),
                     dict(self.sample,observe_only=True,autostart=True)):
            with patch.object(live,"execute") as direct,patch.object(live.relay,"run") as phone:
                live.serve(BytesIO(json.dumps(args).encode()))
                self.assertEqual(live.info()["error"],"INVALID_INPUT")
                direct.assert_not_called()
                phone.assert_not_called()

    def test_windows_distribution_cannot_enumerate_or_use_phone_even_through_worker(self):
        with patch.object(live,"relay",None),patch.object(live.subprocess,"Popen") as process:
            for action,args in (("listPhones",{}),("linkPhone",dict(self.mobile,confirmed=True))):
                self.assertEqual(worker.handle(dict(action=action,args=args)),dict(ok=False,error="UNKNOWN_ACTION"))
            live.serve(BytesIO(json.dumps(self.mobile).encode()))
            self.assertEqual(live.info()["error"],"INVALID_INPUT")
            with self.assertRaises(BandError):
                live.start(dict(self.mobile,confirmed=True),phone=True)
            process.assert_not_called()

    def test_connect_private_reply_only_for_authentic_absence(self):
        for command,signal,expected in [
            (True,dict(event="no_pet",authenticated=True,installed=False),b"N"),
            (False,dict(event="no_pet",authenticated=True,installed=False),b""),
            (True,dict(event="no_pet",authenticated=1,installed=False),b""),
            (True,dict(event="no_pet",authenticated=True,installed=True),b""),
            (True,dict(event="requested",authenticated=True,open_requested=True,installed_version=8),b"Y")]:
            proof=BytesIO()
            def band(action,query,*,stream,emit):
                self.assertIs(stream.join,command)
                self.assertNotIn("join",query)
                emit(signal);emit(signal)
                return {"reason":"exit"}
            request=dict(self.sample)
            if command:request["join"]=True
            with patch.object(live,"execute",side_effect=band):
                live.serve(BytesIO(json.dumps(request).encode()),proof)
            self.assertEqual(proof.getvalue(),expected)
            self.assertNotIn(request["auth_key"],live.STATUS.read_text())

    def test_join_child_missing_means_no_upload_and_no_second_session(self):
        with patch.object(live.subprocess,"Popen") as proc,patch.object(live,"info",
                return_value=dict(running=False,state="OFF",route="direct")):
            proc.return_value.stdout.read.return_value=b"N"
            proc.return_value.poll.return_value=0
            r=live.start(dict(self.sample,confirmed=True),join=True)
            self.assertTrue(r["authenticated"])
            self.assertIs(r["installed"],False)
            self.assertNotIn("link",r)
            proc.assert_called_once()
            self.assertTrue(json.loads(proc.return_value.stdin.write.call_args.args[0])["join"])

    def test_live_state_is_unconfirmed_until_a_passive_return_is_proven(self):
        for data in (self.mobile,self.sample):
            states=[]
            def exercise(emit,observe_only):
                self.assertIs(observe_only,True)
                emit(dict(event='requested'))
                for i,(t,raw) in enumerate(trace()):
                    now.return_value=200+t
                    emit(dict(event='ack',receipt=dict(raw,state="idle",prev=0)))
                    if i==1:emit(dict(event="recovery_wait",seconds=90))
                    states.append(live.info())
                emit(dict(event="returned",screen_verified=False))
                states.append(live.info())
            def relay(ident,read,emit,cancel,*,observe_only):
                exercise(emit,observe_only)
                return 'exit'
            def band(action,query,*,stream,emit):
                self.assertNotIn("observe_only",query)
                exercise(emit,stream.observe_only)
                return dict(reason="exit")
            with patch.object(live,"execute",side_effect=band),patch.object(live.relay,"run",side_effect=relay),patch.object(
                        live.time,"monotonic") as now:
                live.serve(BytesIO(json.dumps(dict(data,observe_only=True)).encode()))
            self.assertEqual(len(states),8)
            self.assertTrue(all(x['observe_only'] for x in states))
            self.assertTrue(all(x['state']=='RECOVERING' for x in states[1:-1]))
            self.assertEqual((states[-1]['state'],states[-1]['returns']),('ACK',1))
            self.assertEqual((states[-1]['recoveries'],states[-1]['reopen_attempts']),(0,0))
            self.assertIs(states[-1]['screen_verified'],False)
            self.assertTrue(states[-1]['advancing'])
            self.assertFalse(live.info()['running'])
            self.assertEqual(live.info()['returns'],1)
            self.assertNotIn("a"*32,live.STATUS.read_text())
            self.assertNotIn("b"*16,live.STATUS.read_text())

    def test_report_rejects_invalid_or_impossible_counts(self):
        for val,accepted in ((1,1),(True,0),(-1,0),("0",0),(4,0)):
            live.save(live.STATUS,dict(observe_only=True,hides=2,returns=val))
            self.assertEqual(live.info()['returns'],accepted)
        live.save(live.STATUS,dict(observe_only="yes",hides=2,returns=1))
        self.assertFalse(live.info()['observe_only'])
        self.assertEqual(live.info()['returns'],0)
