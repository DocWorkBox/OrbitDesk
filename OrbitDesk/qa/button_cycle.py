"""Offline functional-button path. No real keys, microphones, player state or network.
Use a local compiled OrbitDesk/qa fixture. Only the test pipe at the Windows
audio and GSMTC boundary is simulated. Desktop controller, KeyLease parsing,
monotonic clocks, UI gating, expression mapping and reports run normally.
"""
from contextlib import ExitStack,nullcontext
from pathlib import Path
import sys,time,tempfile,json,queue
from unittest.mock import patch
from OrbitDesk import live,docks
from OrbitDesk.qa import session as q
from OrbitDesk.voice import web as w,station as s
from OrbitDesk.qa.call_pair import Pair
RealPipe=w.Pipe

class LabDesktop(q.Desktop):
    """Discriminate never-granted from granted-then-revoked on the final standby."""
    def end_input(self):
        if self.released:return
        if self.dials or self.armed or self.returned:return super().end_input()
        self.fixture.expect("GATE_STATE","CLEAN")
        self.fixture.expect("GATE_CLOSE","CLOSED")
        self.fixture.expect("GATE_STATE","CLEAN")
        self.fixture.expect("UNTOUCHED","UNTOUCHED")
        self.fixture.expect("DORMANT","DORMANT")
        self.fixture.expect("ISOLATION","ISOLATED")
        self.released=True

    def close(self):
        self.end_input()
        self.fixture.expect("ISOLATION","ISOLATED")
        self.proc.stdin.close()
        self.reader=self.fixture.thread
        RealPipe.close(self)
        assert self.clean_exit and self.proc.poll()==0

class KeyStream:
    def __init__(self,kind):
        self.kind=kind
        self.packets=queue.Queue()
        self.closed=False
        self.stderr=None
        self.stdin=self.stdout=self
    def emit(self,tag):
        assert not self.closed and tag in ("WAIT_MEDIA","ARMING","YIELD","READY","START")
        self.packets.put((tag+"\r\n").encode("ascii"))
    def close(self):
        if not self.closed:
            self.closed=True
            self.packets.put(b"")
    def readline(self,n):
        assert n==24
        return self.packets.get(timeout=16)
    def wait(self,timeout):
        assert self.closed
        return 0
    def poll(self):return 0 if self.closed else None
    def kill(self):self.close()
    def terminate(self):self.close()

def run(case):
    assert case in ("normal","yield","toggle","busy","competing")
    switch=case in ("toggle","busy","competing")
    options=dict(keyword=q.PHRASE,quietStandby=True,autostart=False,
        key="toggle" if switch else "call",reconnect=False)
    def fail(*args,**kw):raise AssertionError("unexpected hardware request")
    with ExitStack() as stack:
        root=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        hosts=[];inputs=[];pages=[];history=[];touches=[];faces=[];ready=[];ended=[];reports=[]
        for i in range(3 if switch else 1):
            f=stack.enter_context(q.Fixture())
            f.expect("ISOLATION","ISOLATED")
            hosts.append(LabDesktop(f,"PASS",3))
        def sub(o,a,v): stack.enter_context(patch.object(o,a,v,create=True))
        for k in ("ROOT","OFF","HANDOFF","END_CALL","LOCK","STATUS"):sub(s,k,root/k)
        for k in ("STOP","LOCK"):sub(s.call,k,root/("call_"+k))
        for k in ("FACE","STOP","WORK"):sub(live,k,root/k)
        sub(sys,"frozen",True)
        sub(w,"HOME",root)
        sub(w.BIND,"is_file",lambda:True)
        sub(w.BIND,"revision",lambda:("fixture",))
        sub(w,"settings",lambda:dict(options))
        sub(docks,"configure",lambda *a,**kw:True)
        sub(docks,"same_target",fail)
        sub(docks,"same_selection",lambda folder:folder==root)
        sub(s.local,"native_busy",lambda:False)
        sub(s,"reconnect",fail);sub(s,"listen",fail)
        probes=[]
        def sample(*,timeout=None):
            if timeout is not None:
                assert timeout==.75 and pages[-1].clean_exit and pages[-1].proc.poll()==0
                assert all(x.closed for x in inputs)
                probes.append(ms())
                if case=="busy" and len(probes)%2==0:return dict(q.IDLE,foreign_render=True)
            return dict(q.IDLE)
        sub(s.call,"snapshot",sample)
        sub(s.subprocess,"Popen",fail)
        t0=time.monotonic()
        def ms():return round(1000*(time.monotonic()-t0))
        def child(name,arg):
            assert name=="DockKeys.exe" and arg in ("--desk-key","--desk-return")
            assert all(x.closed for x in inputs)
            k=KeyStream(arg);inputs.append(k)
            k.emit("WAIT_MEDIA" if len(inputs)==1 or arg=="--desk-return" else "ARMING")
            if len(inputs)>1 and arg!="--desk-return":k.emit("READY")
            return k
        sub(s.call,"child",child)
        def pipe(program,*args):
            if program==w.HOST/"DotVoice.exe" and args==("--station",):
                assert len(pages)<len(hosts) and all(x.released for x in pages)
                pages.append(hosts[len(pages)])
                return pages[-1]
            if program==w.HOST/"WebMeter.exe" and args==("--watch","1"):
                assert all(x.closed for x in inputs) or switch
                return q.Meter(pages[-1])
            fail()
        sub(w,"Pipe",pipe)
        class Idle:
            def get(self,timeout):
                time.sleep(.068)
                return time.monotonic(),dict(q.IDLE)
        sub(s,"meter",lambda pid:nullcontext(Idle()) if pid is None else fail())
        feed=live.FaceFeed()
        check=Pair("KEY")
        class Log(s.Report):
            def __init__(self):
                super().__init__()
                self.wait_at=None
                self.hold_at=None
                self.sent=set()
                self.did_yield=False
                self.seen=set()
            def mark(self,state,*args,**kw):
                assert ms()<60000,history
                super().mark(state,*args,**kw)
                row=json.loads(s.STATUS.read_text('utf8'))
                stage=(row['state'],row['key_action'],row['key_status'])
                assert state==row["state"]
                if not reports or reports[-1]!=row:reports.append(row)
                review=check.feed(row,int(time.time()))
                if not history or history[-1][1:]!=list(stage):
                    history.append([ms(),*stage])
                    print(history[-1],flush=True)
                face,_=feed.current()
                if not faces or faces[-1]!=face:faces.append(face)
                if state=="BUTTON_READY":
                    assert not pages[-1].armed
                    if row['key_status']=="WAIT_MEDIA":
                        if not inputs or inputs[-1].closed:return
                        if inputs[-1] not in self.sent:
                            if self.wait_at is None:self.wait_at=ms()
                            if ms()-self.wait_at>=2140:
                                self.sent.add(inputs[-1]);self.wait_at=None
                                inputs[-1].emit("ARMING");inputs[-1].emit("READY")
                    elif row['key_status']=="READY":
                        assert row['key_action']=="call"
                        if self.key_hits==2:
                            if self.hold_at is None:
                                self.hold_at=ms();ready.append(ms())
                            if row["at"]-reports[0]["at"]>=10 and ms()-self.hold_at>=12350:s.OFF.touch()
                        elif inputs[-1] not in self.seen:
                            if self.wait_at is None:self.wait_at=ms()
                            if ms()-self.wait_at>=360:
                                self.seen.add(inputs[-1]);self.wait_at=None
                                if case=="yield" and not self.did_yield:
                                    inputs[-1].emit("YIELD");self.did_yield=True
                                else:
                                    ready.append(ms());touches.append([ms(),"call"]);inputs[-1].emit("START")
                                    if case=="yield":
                                        # Exercise the scheduler interleaving where a status
                                        # heartbeat precedes consumption of the new press.
                                        until=ms()+900
                                        while not self.key_source.is_set() and ms()<until:time.sleep(.002)
                                        assert self.key_source.state=="PRESSED"
                                        self.mark(state,True)
                                        assert check.step=="KEY_PENDING",check.report()
                if switch and state=="SPEAKING" and row.get("call_ui_and_audio") and row["key_status"]=="READY" and len(ended)==self.key_hits-1:
                    if inputs[-1] not in self.seen:
                        assert row["key_action"]=="hangup"
                        self.seen.add(inputs[-1]);touches.append([ms(),"hangup"])
                        if case=="competing":s.END_CALL.touch()
                        inputs[-1].emit("START")
                if state in ("ENDED","STOPPED"):
                    assert "signal" in self.attempt and self.duplex==self.heard==len(ended)+1
                    ended.append([ms(),dict(self.attempt)])
                if state in ("RETRY","NOT_READY","WEB_RETRY","CHECK_REQUIRED","MIC_ERROR","HOST_TIMEOUT","NO_METER","ROUTE_CONFLICT"):
                    raise AssertionError((state,history))
        log=Log()
        s.standby(log)
        assert all(k.closed for k in inputs) and all(x.released for x in pages)
        assert sum(x.dials for x in pages)==2
        assert log.hits==log.reconnects==0 and log.key_hits==log.prepared==log.heard==log.duplex==2
        assert len(ready)==3 and len(ended)==2
        assert [d['result'] for _,d in ended]==(["STOPPED"]if switch else ["ENDED"])*2
        assert len(touches)==(4 if switch else 2)
        assert len(pages)==(3 if switch else 1)
        assert sum(p.kind=="--desk-return"for p in inputs)==int(case=="yield")
        if switch:
            assert check.step=="BROKEN" and check.cause=="STOPPED",check.report()
            assert [a for _,a in touches]==["call","hangup"]*2
            assert all(0<=t-touches[i*2+1][0]<1000 for i,(t,_) in enumerate(ended))
        else:
            assert check.step=="PASSED",check.report()
        resumes=[next(t-a for t,phase,action,state in history if t>a and
            (phase,action,state)==("BUTTON_READY","call","READY"))for a,_ in ended]
        assert all(0<=v<=9000 for v in resumes),resumes
        assert all(history[i][0]<=history[i+1][0] for i in range(len(history)-1))
        if case=="yield":assert log.did_yield
        assert ms()-ready[-1]>=12000
        assert all(t.clean_exit and t.proc.poll()==0 for t in hosts)
        assert len(probes)==(4 if case in ("toggle","busy") else 0),probes
        if case=="toggle":
            assert all(1100<=t<4000 for t in resumes),resumes
        if case in ("busy","competing"):
            assert all(4350<=t for t in resumes),resumes
        for i in range(0,len(probes),2):assert 190<=probes[i+1]-probes[i]<=1000
        for t,d in ended:
            assert d.get("end_source")==("KEY" if case in ("toggle","busy") else None),d
        q.verify_turns(feed,faces,2,stopped=switch)
        print("PASS",json.dumps(dict(scenario=case,duration=ms(),calls=ended,ready=ready,actions=touches,probes=probes,
            review="LOCAL_STOP_REARM" if switch else "TWO_NORMAL_ENDS",rearm_ms=resumes,status=check.report(),phases=history,faces=faces,hosts=len(pages),helpers=len(inputs)),separators=(',',':')),flush=True)

if __name__=='__main__':
    if not __debug__ or len(sys.argv)!=2 or sys.argv[1] not in ("normal","yield","toggle","busy","competing"):raise SystemExit(2)
    run(sys.argv[1])
