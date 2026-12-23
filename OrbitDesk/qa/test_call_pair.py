"""All samples are synthetic. No real status source or audio is used."""
import json,unittest
from OrbitDesk.qa.call_pair import Pair

def status(at=100, n=0, state='LOCAL_KEYWORD', **overrides):
    k=dict(at=at, state=state, panel_only=False, web=True, hits=n, key_hits=0, tray_hits=0, panel_hits=0,
           prepared=n,duplex=n,output_signal=n,call_ui_and_audio=bool(n),last_result="ENDED",
           last_trigger="KEYWORD", attempt=dict(dial=133,capture=222,ui=721,duplex=444,signal=902,
                                           finish=2013,result="ENDED") if n else {})
    k.update(overrides)
    return k

def started(at,n):
    v=status(at,n,"SPEAKING")
    v["attempt"].pop("finish");v["attempt"].pop("result");v["last_result"]=None
    return v

def rows():
    return [status(),started(102,1),status(103,1,"ENDED"),status(104,1,"CONNECTING_DOT"),
            status(106,1),started(108,2),status(110,2,"ENDED"),status(111,2),status(123,2)]

def apply(p,items):
    for row in items:p.feed(row,row['at'])
    return p.report()

class CheckPair(unittest.TestCase):
    def test_both_and_rearm(self):
        p=Pair()
        for x in rows()[:-1]:
            p.feed(x,x['at'])
            self.assertFalse(p.done)
        self.assertEqual(p.report()['step'],'HOLD')
        result=apply(p,rows()[-1:])
        self.assertTrue(p.done)
        self.assertEqual(result['step'],'PASSED')
        self.assertEqual(len(result['attempts']),2)
        self.assertEqual(len(result['resumes']),2)

    def test_stale_or_prior_cannot_pass(self):
        p=Pair()
        p.feed(status(93,4),200)
        p.feed(status(200,4),200)
        self.assertEqual(p.report()['completed'],0)
        self.assertEqual(p.expire()['step'],'NO_TRIGGER')

    def test_two_duplicates_and_one_call(self):
        x=rows()
        self.assertEqual(apply(Pair(),x[:5]+[x[4]]*6+[status(118,1)])["completed"],1)

    def test_offline_before_first(self):
        q=[status(20,0,"DOCK_OFFLINE"),status(91,0,"CONNECTING_DOT")]+rows()
        self.assertEqual(apply(Pair(),q)["step"],"PASSED")

    def test_no_ready_between(self):
        self.assertEqual(apply(Pair(),rows()[:4]+rows()[5:])["step"],"BROKEN")

    def test_no_output(self):
        x=rows()
        x[1]['call_ui_and_audio']=x[2]['call_ui_and_audio']=False
        self.assertEqual(apply(Pair(),x)['step'],'BROKEN')

    def test_lost_after_first(self):
        x=rows()
        x[4]["state"]='DOCK_OFFLINE'
        self.assertEqual(apply(Pair(),x)['step'],'BROKEN')

    def test_no_result_swap(self):
        x=rows()
        x[4]['attempt']['result']='ROUTE_CONFLICT'
        self.assertEqual(apply(Pair(),x)['step'],'BROKEN')

    def test_bad_or_different_trigger(self):
        for k,v in dict(hits=42,key_hits=1,last_trigger='PANEL',web=False,panel_only=True,at=310).items():
            x=rows();x[5][k]=v
            self.assertEqual(apply(Pair(),x)['step'],'BROKEN',k)

    def test_late_drop_caught(self):
        x=rows();x[-1]['state']='DOCK_OFFLINE'
        self.assertEqual(apply(Pair(),x)['step'],'BROKEN')

    def test_no_old_timings(self):
        x=rows()
        x[2]["attempt"]["finish"]=99010
        self.assertEqual(apply(Pair(),x)['step'],'BROKEN')

    def test_early_stop(self):
        x=rows();x[6]['attempt']['result']='STOPPED'
        self.assertEqual(apply(Pair(),x)['step'],'BROKEN')

    def test_interrupted_call(self):
        x=rows()
        x[2]['state']=x[2]['attempt']['result']=x[2]['last_result']='ROUTE_CONFLICT'
        self.assertEqual(apply(Pair(),x)['step'],'BROKEN')

    def test_gap_and_final_heartbeat(self):
        p=Pair()
        apply(p,rows()[:-1])
        p.feed(None,129)
        self.assertEqual(p.report()['step'],'BROKEN')
        p=Pair()
        apply(p,rows()[:-1])
        p.feed(rows()[-2],123)
        self.assertFalse(p.done)
        self.assertEqual(p.expire()['step'],'TIMEOUT')

    def test_after_too_many_calls(self):
        x=rows();x[-1]=status(120,3)
        self.assertEqual(apply(Pair(),x)['step'],'BROKEN')

    def test_wait_can_move_over_idle_renewal(self):
        x=[status(80),status(89,0,'ROTATE'),status(90,0,'CONNECTING_DOT')]+rows()
        self.assertEqual(apply(Pair(),x)['step'],'PASSED')

    def test_changed_but_ended_snapshot(self):
        x=rows();x[4]['attempt']['ui']+=2
        self.assertEqual(apply(Pair(),x)['step'],'BROKEN')

    def test_no_private_output(self):
        x=rows()
        for r in x:
            r.update(name='PrivateStuff',face='PrivateStuff',raw='PrivateStuff',micName='PrivateStuff')
            r["attempt"]["extra"]='PrivateStuff'
            r["setup"]=dict(page=245,ready=654,resume=800,internal="PrivateStuff")
        res=apply(Pair(),x)
        self.assertEqual(res['step'],'PASSED')
        self.assertNotIn("PrivateStuff",json.dumps(res))

    def test_key_mode(self):
        x=rows()
        for r in x:
            r.update(key_hits=r.pop('hits'),hits=0,last_trigger='KEY',
                     key_status='READY',key_action='call')
            if r["state"]=='LOCAL_KEYWORD':r["state"]='BUTTON_READY'
        self.assertEqual(apply(Pair('KEY'),x)['step'],'PASSED')

    def test_initially_offline(self):
        p=Pair()
        p.feed(status(state='DOCK_OFFLINE'),100)
        self.assertEqual(p.expire()['step'],'NOT_READY')

def keyed():
    x=rows()
    for r in x:
        r.update(key_hits=r.pop("hits"),hits=0,last_trigger="KEY",key_status="READY",key_action="call")
        if r["state"]=="LOCAL_KEYWORD":r["state"]="BUTTON_READY"
    return x

def media(r,at,state="WAIT_MEDIA",**kw):
    return dict(r,at=at,key_status=state,**kw)

class KeyYield(unittest.TestCase):
    def test_pressed_before_actual_trigger_on_either_call(self):
        x=keyed()
        p=Pair("KEY")
        first=media(x[0],101,"PRESSED")
        second=media(x[4],107,"PRESSED")
        self.assertEqual(apply(p,[x[0],first,first])["step"],"KEY_PENDING")
        self.assertEqual(apply(p,x[1:5]+[second])["step"],"KEY_PENDING")
        self.assertEqual(apply(p,x[5:])["step"],"PASSED")

    def test_pressed_is_not_a_call(self):
        x=keyed()
        p=Pair("KEY")
        apply(p,[x[0],media(x[0],101,"PRESSED")])
        self.assertEqual((p.expire()["step"],p.report()["completed"]),("TIMEOUT",0))
        for status in ("READY","WAIT_MEDIA","ARMING","OFF"):
            v=apply(Pair("KEY"),[x[0],media(x[0],101,"PRESSED"),media(x[0],102,status)])
            self.assertEqual(v["step"],"BROKEN")

    def test_stale_pending_or_changed_action(self):
        x=keyed()
        for event in (dict(x[1],at=105),media(x[0],105,"PRESSED"),media(x[0],102,"PRESSED",key_action="hangup"),
                      media(x[0],102,"PRESSED",last_trigger="TRAY"),dict(x[1],hits=1,key_hits=0)):
            q=apply(Pair("KEY"),[x[0],media(x[0],101,"PRESSED"),event])
            self.assertEqual(q["step"],"BROKEN")

    def test_presses_must_not_hide_an_extra_call_in_hold(self):
        x=keyed()
        self.assertEqual(apply(Pair("KEY"),x[:-1]+[media(x[7],112,"PRESSED"),x[-1]])["cause"],"LOST_STANDBY")

    def test_passive_until_ready(self):
        x=keyed()
        p=Pair("KEY")
        self.assertEqual(apply(p,[x[0],media(x[0],100)])["step"],"WAIT_MEDIA")
        self.assertEqual(apply(p,[media(x[0],101,"ARMING")])["step"],"WAIT_MEDIA")
        self.assertEqual(apply(p,[dict(x[0],at=101)])["step"],"READY")
        self.assertEqual(apply(p,x[1:])["step"],"PASSED")

    def test_both_windows(self):
        x=keyed()
        p=Pair("KEY")
        mid=[media(x[4],106),media(x[4],107,"ARMING"),dict(x[4],at=107)]
        r=apply(p,x[:5]+mid+x[5:])
        self.assertEqual((r["step"],len(r["resumes"])),("PASSED",2))

    def test_concurrent_keyword_allowed_for_standby(self):
        x=keyed()
        for i in (0,4,7,8):x[i]["state"]="LOCAL_KEYWORD"
        r=apply(Pair("KEY"),[x[0],media(x[0],101),dict(x[0],at=101)]+x[1:])
        self.assertEqual(r["step"],"PASSED")

    def test_renew_idle_heartbeat(self):
        x=keyed()
        p=Pair("KEY")
        for n in range(5,99,9):
            p.feed(dict(x[0],at=n,key_status="WAIT_MEDIA" if n!=5 else "READY"),n)
        self.assertEqual(apply(p,x)["step"],"PASSED")

    def test_unknown_and_loss(self):
        x=keyed()
        for k,v in [("key_status","PRESSED"),("key_status","OFF"),("key_action","face"),("state","DOCK_OFFLINE"),("state","ROTATE"),("web",False),("panel_only",True)]:
            q=media(x[0],101)
            q[k]=v
            self.assertEqual(apply(Pair("KEY"),[x[0],media(x[0],100),q])["step"],"BROKEN",k)

    def test_hidden_activation(self):
        x=keyed()
        for k in ("key_hits","hits","prepared","duplex","output_signal","tray_hits","panel_hits"):
            for st in ("READY","WAIT_MEDIA"):
                q=media(x[0],101,st)
                q[k]+=1
                self.assertEqual(apply(Pair("KEY"),[x[0],media(x[0],100),q])["step"],"BROKEN",k)
        self.assertEqual(apply(Pair("KEY"),[x[0],media(x[0],101),x[1]])["step"],"BROKEN")

    def test_new_result_not_accepted(self):
        x=keyed()
        a=media(x[4],107,attempt=dict(x[4]["attempt"],ui=333))
        self.assertEqual(apply(Pair("KEY"),x[:5]+[a]+x[5:])["step"],"BROKEN")
        a=media(x[0],101,last_trigger="PANEL")
        self.assertEqual(apply(Pair("KEY"),[x[0],a,dict(x[0],at=101)])["step"],"BROKEN")

    def test_still_waiting_timeout(self):
        p=Pair("KEY")
        x=keyed()
        apply(p,[x[0],media(x[0],101)])
        self.assertEqual(p.expire()["step"],"NOT_READY")
        p=Pair("KEY");apply(p,x[:5]+[media(x[4],107)])
        self.assertEqual(p.expire()["step"],"TIMEOUT")

    def test_gap(self):
        x=keyed()
        q=apply(Pair("KEY"),[x[0],media(x[0],101),dict(x[0],at=118)])
        self.assertEqual(q["cause"],"GAP")

    def test_retain_strict_hold(self):
        x=keyed()
        self.assertEqual(apply(Pair("KEY"),x[:-1]+[media(x[7],113),x[8]])["cause"],"LOST_STANDBY")

    def test_stopped_is_not_normal(self):
        x=keyed()
        x[2]["attempt"]["result"]=x[2]["last_result"]=x[2]["state"]="STOPPED"
        self.assertEqual(apply(Pair("KEY"),x)["cause"],"STOPPED")

    def test_different_time_or_state(self):
        x=keyed()
        for state in ("CALL_LIMIT","MIC_ONLY","DOCK_CHANGED","CHECK_REQUIRED"):
            self.assertEqual(apply(Pair("KEY"),[x[0],dict(media(x[0],101),state=state)])["step"],"BROKEN")
        self.assertEqual(apply(Pair("KEY"),[x[0],media(x[0],101),dict(x[0],at=100)])["cause"],"GAP")

if __name__=='__main__':unittest.main()
