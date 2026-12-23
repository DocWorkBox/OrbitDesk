"""Wall-clock idle rotation in an isolated, silent Windows WebView2.

Run with python -B -m OrbitDesk.qa.timed_idle --half-hour.
The real standby loop uses the real clock. Only its outputs, test event, local
binding and audio meter are simulated. No profile, microphone, remote call,
media-key subscription, actual device or system default is used.
"""
import contextlib
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest.mock import patch
from .session import IDLE, Desktop, Meter, Fixture
from ..voice import station as s, web as w


def run():
    if not __debug__:raise RuntimeError("Requires assertions")
    start=time.monotonic()
    def elapsed():return round((time.monotonic()-start)*1000)
    ready=[]
    steps=[]
    timer=[]
    options=dict(quietStandby=True,key="none",autostart=False,keyword="你好星眸")
    with contextlib.ExitStack() as stack:
        home=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        fixture=stack.enter_context(Fixture())
        desktop=Desktop(fixture,"PASS",rounds=2)
        def sub(obj,name,value):stack.enter_context(patch.object(obj,name,value))
        def reject(*args,**kwargs):raise AssertionError("Unexpected real I/O")
        def helper(path,*args):
            if path==w.HOST/"DotVoice.exe" and args==("--station",):
                assert not ready
                return desktop
            if path==w.HOST/"WebMeter.exe" and args==("--watch","1"):
                assert len(ready)==2 and desktop.renewals==1
                return Meter(desktop)
            return reject()
        class Observer(s.Report):
            def mark(self,state,force=False):
                super().mark(state,force)
                if steps and steps[-1]==state:return
                steps.append(state)
                print("PHASE",elapsed(),state,flush=True)
                if state=="ROTATE":
                    assert len(ready)==1 and not desktop.dials and not self.hits
                    timer.append(elapsed())
                    assert 1799000<=timer[0]-ready[0]<=1830000
                if state=="BUTTON_READY":
                    ready.append(elapsed())
                    if len(ready)<=2:
                        assert not self.hits and not self.key_hits and not self.prepared and not desktop.dials
                        fixture.expect("GATE_STATE","CLEAN")
                        fixture.expect("DORMANT","DORMANT")
                        fixture.expect("UNTOUCHED","UNTOUCHED")
                    if len(ready)==2:
                        assert desktop.renewals==1 and len(timer)==1
                        assert 200<=self.setup["page"]<=self.setup["ready"]<8000
                        print("ROTATION",timer[0]-ready[0],ready[1]-timer[0],"PAGE",self.setup["page"],flush=True)
                        # A local fixture event, strictly after the new standby verdict.
                        desktop.select("TRAY")
                    if len(ready)==3:
                        assert self.last_result=="ENDED" and self.ui_ok and self.tray_hits==1
                        assert self.duplex==self.heard==desktop.dials==self.prepared==1
                        assert self.hits==self.key_hits==self.panel_hits==self.reconnects==0
                        fixture.expect("GATE_STATE","REVOKED")
                        fixture.expect("ISOLATION","ISOLATED")
                        print("RETURN",self.setup["resume"],flush=True)
        report=Observer()
        @contextlib.contextmanager
        def keys(action):
            assert action=="none"
            yield threading.Event()
        class Sample:
            def get(self,timeout):
                time.sleep(timeout)
                return s.NOW(),dict(IDLE)
        @contextlib.contextmanager
        def readings(pid):
            assert pid is None
            yield Sample()
        for name in ("STATUS","END_CALL","HANDOFF","OFF"):sub(s,name,home/name)
        sub(s,"meter",readings)
        sub(s,"paused",lambda:len(ready)==3 or elapsed()>1875000)
        sub(s,"reconnect",reject)
        sub(w,"HOME",home)
        sub(w.BIND,"is_file",lambda:True)
        sub(w.BIND,"revision",lambda:("fixture",))
        sub(w,"settings",lambda:dict(options))
        sub(w,"Pipe",helper)
        sub(w,"key_listener",keys)
        sub(s.call,"child",reject)
        sub(s.call,"snapshot",lambda:dict(IDLE))
        report.begin_setup()
        verdict=s.web_round(None,report,options)
        assert verdict=="PAUSED" and len(ready)==3 and len(timer)==1
        assert desktop.released and steps.count("ENDED")==steps.count("ROTATE")==1
    print("PASS half hour. Synthetic fixture only. No real audio or dial.",flush=True)


if __name__=="__main__":
    if sys.argv[1:]!=["--half-hour"]:raise SystemExit("Supply --half-hour")
    run()
