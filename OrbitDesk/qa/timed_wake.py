"""Timed replay of three local synthetic wake turns across an idle rollover.
Reuses the isolated test WebView and real local spotter. No real audio, account or call.
Run via python -B -m OrbitDesk.qa.timed_wake --smoke or --wall.
Add --linger to simulate a delayed zero indication on a spent renderer.
"""
from pathlib import Path
import contextlib, io, sys, tempfile, time, threading, json
from unittest.mock import patch
from OrbitDesk.qa import session as q
from OrbitDesk.voice import station as s, web as w
from OrbitDesk.qa.call_trial import Trial
from OrbitDesk.voice.kws import Detector
from OrbitDesk import live
from contextlib import contextmanager
WORD=q.PHRASE

def run(quick,*,linger=False):
    # A single generated cue per intended call. A hangup alone must not redial.
    cue=q.audio()
    with patch.object(q,"PHRASE","结束通话"):
        end=q.audio()
    detector=Detector(WORD)
    opts=dict(keyword=WORD,quietStandby=False,key="none",autostart=False)
    observed=[];ready=[];calls=[];sounds=[];devices=[];faces=[]
    t0=time.monotonic()
    def now():return round((time.monotonic()-t0)*1000)
    def note(*msg):print(now(),*msg,flush=True)
    wait=4.8 if quick else 1150.0
    rotation=3.8 if quick else 1800.0
    timeline=[(.45,cue),(wait,cue),(rotation,None),(.45,cue),(None,None)]
    with contextlib.ExitStack()as stack:
        home=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        fixture=stack.enter_context(q.Fixture())
        class TestHost(q.Desktop):
            def command(self,msg,timeout=4):
                if msg=='RENEW':
                    assert not self.armed and not self.released and self.dials==2 and not self.returned
                    self.fixture.expect('GATE_RENEW','RENEWED')
                    self.fixture.expect('GATE_STATE','REVOKED')
                    self.fixture.expect('DORMANT','DORMANT')
                    self.fixture.expect('UNTOUCHED','UNTOUCHED')
                    self.renewals+=1
                    return 'RENEWED'
                if msg=='STANDBY' and not self.returned and self.renewals and self.dials==2:
                    response=self.fixture.ask('GATE_STANDBY',timeout)
                    self.fixture.expect("GATE_STATE","REVOKED")
                    self.fixture.expect("DORMANT","DORMANT")
                    self.fixture.expect("UNTOUCHED","UNTOUCHED")
                    return response
                return super().command(msg,timeout)
        desk=TestHost(fixture,"PASS",rounds=3)
        def hook(obj,k,v):stack.enter_context(patch.object(obj,k,v,create=True))
        for key in ("STATUS","END_CALL","OFF","HANDOFF","LOCK"):hook(s,key,home/key)
        for key in ("STOP","LOCK"):hook(s.call,key,home/('call-'+key))
        for key in ("WORK","FACE","STOP"):hook(live,key,home/key)
        hook(sys,"frozen",True)
        hook(w,"HOME",home)
        hook(w.BIND,"is_file",lambda:True)
        hook(w.BIND,"revision",lambda:("fixture",))
        hook(w,"settings",lambda:dict(opts))
        def forbid(*a,**kw):raise AssertionError('Unexpected system resource')
        hook(s,'reconnect',forbid)
        hook(s.local,'native_busy',lambda:False)
        hook(s.call,'snapshot',lambda:dict(q.IDLE))
        class TailMeter(q.Meter):
            """Match the production 250 ms reporting period. No real WASAPI."""
            def receive(self,*args):
                if self.desktop.armed:time.sleep(.165)
                finished=self.finished
                result=json.loads(super().receive(*args))
                if not self.desktop.armed:return json.dumps(result)
                if self.finished:
                    # The first quiet boundary still carries a previous peak.
                    # Silence requires a full interval after that boundary.
                    result.update(dock_render=True,dock_zero=finished,dock_audible=not finished)
                elif time.monotonic()-self.desktop.started<1.36:
                    result['dock_audible']=False
                return json.dumps(result)
        def pipe(path,*args):
            if path==w.HOST/'DotVoice.exe' and args==('--station',):return desk
            if path==w.HOST/'WebMeter.exe' and args==('--watch','1'):
                assert all(t.closed for t in devices)
                return (TailMeter if linger else q.Meter)(desk)
            forbid()
        hook(w,'Pipe',pipe)
        if quick:
            class Fast(w.Session):
                def open(self,**kwargs):
                    result=super().open(**kwargs)
                    if result=='READY' and len(devices)==2:self.ready_at-=1800
                    return result
            hook(w,'Session',Fast)
        class Trace(s.Report):
            def __init__(self):
                super().__init__()
                self.trial=None;self.done=False
                self.feed=live.FaceFeed()
                self.since=-1
            def mark(self,st,*a,**kw):
                super().mark(st,*a,**kw)
                if self.last==self.since:return
                self.since=self.last
                item=json.loads(s.STATUS.read_text("utf-8"))
                assert item['state']==st
                if not observed or observed[-1]!=st:
                    observed.append(st)
                    note("STATE",st)
                    if st=='LOCAL_KEYWORD':
                        ready.append([now(),dict(self.setup)])
                        assert not desk.armed
                        fixture.expect('UNTOUCHED','UNTOUCHED')
                        if len(ready)>1:fixture.expect('GATE_STATE','REVOKED')
                        self.trial=Trial('KEYWORD')
                        if len(ready)==5:self.done=True
                        else:devices[-1].arm()
                    elif st=='KEYWORD':
                        assert len(sounds)==self.hits and 0<=now()-sounds[-1]<5000
                    elif st=='ROTATE':
                        assert self.hits==2 and len(ready)==3 and not desk.armed
                if self.trial:
                    verdict=self.trial.feed(item,int(time.time()))
                    if st=="ENDED":
                        assert verdict['signal_confirmed'] and verdict['clean_end'],verdict
                        calls.append(verdict['timing_ms']);self.trial=None
                    if st=="ROTATE":self.trial=None
                face,_=self.feed.current()
                if not faces or faces[-1]!=face:faces.append(face)
        trace=Trace()
        class FakeMic:
            def __init__(self):
                self.at=len(devices);self.pid=-1;self.closed=False;self.expired=False
                self.stderr=io.BytesIO(b'READY\n');self.stdin=None
                self.start=time.monotonic();self.next=self.start;self.epoch=None
                self.frames=0;self.buffer=io.BytesIO();self.stdout=self
                self.start_at,self.sample=timeline[self.at]
                self.said=False;self.negative=False
            def arm(self):self.epoch=time.monotonic()
            def poll(self):return 0 if self.closed else None
            def wait(self,timeout):self.closed=True;return 6 if self.expired else 0
            def close(self):self.closed=True
            def read(self,n):
                assert n==3200
                self.next+=.1
                time.sleep(max(.002,self.next-time.monotonic()))
                if self.closed:return b''
                self.frames+=1
                if self.frames%3000==0:note("QUIET",self.at,self.frames)
                if self.epoch is None or self.start_at is None:return bytes(n)
                t=time.monotonic()-self.epoch
                if self.at==1 and not self.negative and t>=.6:
                    self.negative=True;self.buffer=io.BytesIO(end);note("END_WORD_ONLY")
                if self.at==2 and time.monotonic()-self.start>=rotation:
                    self.expired=True
                    return b''
                if self.sample and not self.said and t>=self.start_at:
                    sounds.append(now());self.buffer=io.BytesIO(self.sample);self.said=True
                    note("CUE",self.at)
                if self.sample and t>self.start_at+5.0:return b''
                return self.buffer.read(n).ljust(n,b'\0')
        def child(name,argument):
            assert name=="DockWakeInput.exe" and argument=="--wake-frames"
            assert len(devices)<5 and all(d.closed for d in devices)
            m=FakeMic();devices.append(m);return m
        hook(s.call,'child',child)
        class Readings:
            def get(self,timeout):
                time.sleep(.08)
                return s.NOW(),dict(q.IDLE)
        @contextmanager
        def sample(pid):
            assert pid==-1
            yield Readings()
        hook(s,'meter',sample)
        @contextmanager
        def no_key(action):
            assert action=='none'
            yield threading.Event()
        hook(w,'key_listener',no_key)
        hook(s,'paused',lambda:trace.done or now()>(wait+rotation+55)*1000)
        trace.begin_setup()
        reason=s.web_round(detector,trace,opts)
        assert reason=='PAUSED' and trace.done,(reason,observed)
        assert len(ready)==len(devices)==5 and len(calls)==len(sounds)==desk.dials==trace.hits==trace.heard==trace.duplex==3
        assert desk.released and desk.renewals==1 and devices[1].negative and devices[2].expired
        assert not any((trace.key_hits,trace.tray_hits,trace.panel_hits,trace.reconnects))
        assert all(m.closed for m in devices) and observed.count("ENDED")==3
        q.verify_turns(trace.feed,faces,3)
        for i,(_,setup) in enumerate(ready):
            if i in (0,3):
                assert "resume" not in setup and "handoff" not in setup,setup
            else:
                assert setup.get("handoff")==("ZERO" if linger else "IDLE"),setup
                assert setup["ready"]<=setup["resume"]<4500,setup
        fixture.expect("ISOLATION","ISOLATED")
        print("PASS",json.dumps(dict(mode="smoke" if quick else "wall",linger=linger,elapsed=now(),phases=observed,ready=ready,frames=[m.frames for m in devices],alerts=sounds,calls=calls,faces=faces)),flush=True)
if __name__=="__main__":
    assert __debug__ and sys.argv[1:2] in (["--smoke"],["--wall"]) and sys.argv[2:] in ([],["--linger"])
    run(sys.argv[1]=='--smoke',linger=bool(sys.argv[2:]))
