"""Local-only Dot station QA, using the muted fixture and synthetic inputs.

The real station, keyword spotter, report writer and face selector remain in
the path. Radio and meter data are simulated. Never imports the user's profile.
"""
from contextlib import ExitStack, contextmanager
import io
import json
from pathlib import Path
import sys
import threading
import time
import tempfile
from unittest.mock import patch

from OrbitDesk.qa.dotlab import Fixture
from OrbitDesk.qa.call_trial import Trial
from OrbitDesk import worker as w
from OrbitDesk.voice import kws

PHRASE="你好青禾"
IDLE=dict(ok=True,dock_mics=1,dock_speakers=1,unlocked=True,dock_roles=0,
          foreign_capture=False,foreign_render=False,other_capture=False,other_render=False,
          dock_capture=False,dock_render=False,dock_audible=False)


def synth_model():
    import sherpa_onnx as s
    base=Path(__file__).resolve().parents[2]/"work"/"dotvoice"/"kokoro-int8-multi-lang-v1_1"
    if not (base/"model.int8.onnx").is_file():raise RuntimeError("Optional local Kokoro test model missing")
    model=s.OfflineTtsKokoroModelConfig(model=str(base/"model.int8.onnx"),voices=str(base/"voices.bin"),
            tokens=str(base/"tokens.txt"),lexicon=str(base/"lexicon-zh.txt"),data_dir=str(base/"espeak-ng-data"),
            dict_dir=str(base/"dict"),lang="zh")
    return s.OfflineTts(s.OfflineTtsConfig(model=s.OfflineTtsModelConfig(kokoro=model,num_threads=1,provider="cpu")))


def audio():
    import numpy as np
    from scipy.signal import resample_poly
    tts=synth_model()
    speech=tts.generate(PHRASE[:2]+"，"+PHRASE[2:]+"。",sid=0,speed=1)
    wave=resample_poly(np.array(speech.samples,dtype=np.float32),16000,speech.sample_rate)
    return bytes(6400)+(np.clip(wave,-1,.9999)*32768).astype("<i2").tobytes()+bytes(40000)


class Frames(io.BytesIO):
    def __init__(self,data,armed):
        super().__init__(data)
        self.armed=armed
    def read(self,size):
        # Accelerated speech starts only after the test station says it can
        # listen. Earlier PCM and the boundary read simulate helper silence.
        ready=self.armed.is_set()
        time.sleep(.012)
        return super().read(size) if ready else bytes(size)


class Input:
    def __init__(self,data,armed,expired=False):
        self.expired=expired
        self.stdout=Frames(bytes(32000) if expired else data,armed)
        self.stderr=io.BytesIO(b"READY\n")
        self.stdin=None
        self.pid=-1
        self.closed=False
    def poll(self):return 0 if self.closed else None
    def wait(self,timeout):self.closed=True;return 6 if self.expired else 0


def verify_turns(feed,changes,rounds,*,stopped=False):
    """Check the exact fixture choreography with only one optional gap.

    Returning to voice standby does not end the 2.8 second smile. A second
    trigger can supersede it before the next sample of idle.
    """
    assert changes and changes[0]=="idle",changes
    end=time.monotonic()+3.8
    while changes[-1]=="done" and time.monotonic()<end:
        # Some callers stop sending voice events as soon as standby resumes.
        # Read the actual, unchanged status until the expiry becomes visible.
        face,_=feed.current()
        if face!="done":changes.append(face)
        else:time.sleep(.045)
    assert changes[-1]=="idle",changes
    expected=["waiting","thinking","working"]
    if not stopped:expected.append("thinking")  # quiet capture release
    expected.append("done")
    cursor=1
    for _ in range(rounds):
        assert changes[cursor:cursor+len(expected)]==expected,changes
        cursor+=len(expected)
        if changes[cursor:cursor+1]==["idle"]:cursor+=1
    assert cursor==len(changes),changes


def watch_updates(trace):
    # The first sample is the initial screen, before the first trigger.
    assert len(trace)==7 and trace[0]=="idle" and trace[-1]=="idle",trace
    return tuple(trace[1:])


class Transcript(w.station.Report):
    def __init__(self,trigger,rounds=1):
        super().__init__()
        self.trial=Trial(trigger)
        self.feed=w.live.FaceFeed()
        self.changes=[]
        self.states=[]
        self.armed=threading.Event()
        self.rounds=rounds
        self.proofs=[]
        self.returns=[]
        self.finished=False

    def mark(self,state,force=False):
        super().mark(state,force)
        persisted=json.loads(w.station.STATUS.read_text(encoding="utf8"))
        assert persisted["state"]==state
        if state=="CONNECTING_DOT":self.armed.clear()
        if state=="LOCAL_KEYWORD":
            if not self.armed.is_set() and self.rounds>1 and self.trial.done:
                proof=self.trial.verdict()
                if not self.hits and self.states[-2:]==["ROTATE","CONNECTING_DOT"]:
                    # Rotation ends the old listening trial without a call.
                    assert proof["step"]=="INVALIDATED" and not proof["signal_confirmed"]
                    assert not self.prepared and not self.duplex and not self.heard
                    assert 0<=self.setup["page"]<=self.setup["ready"] and "resume" not in self.setup
                else:
                    assert proof["clean_end"] and proof["signal_confirmed"]
                    self.proofs.append(proof)
                    assert 0<=self.setup["page"]<=self.setup["ready"]<=self.setup["resume"]
                    self.returns.append(self.setup["resume"])
                self.trial=Trial("KEYWORD")
                if len(self.proofs)==self.rounds:self.finished=True
            if not self.finished:self.armed.set()
        self.trial.feed(persisted,int(time.time()))
        if not self.states or self.states[-1]!=state:self.states.append(state)
        face,_=self.feed.current()
        if not self.changes or self.changes[-1]!=face:self.changes.append(face)


class Desktop:
    def __init__(self,fixture,case,rounds=1):
        self.rounds=rounds
        self.returned=False
        self.fixture=fixture
        self.proc=fixture.process
        self.tray=threading.Event()
        self.case=case
        self.dials=0
        self.renewals=0
        self.armed=False
        self.started=self.failed_at=None
        self.released=False
    def receive(self,timeout):return "VIEW 1"
    def command(self,msg,timeout=4):
        if msg=="RENEW":
            assert not self.armed and not self.dials and not self.released
            self.fixture.expect("GATE_RENEW","RENEWED")
            self.fixture.expect("GATE_STATE","CLEAN")
            self.fixture.expect("DORMANT","DORMANT")
            self.fixture.expect("UNTOUCHED","UNTOUCHED")
            self.renewals+=1
            return "RENEWED"
        if msg=="RELEASE":
            assert self.rounds>1 and self.armed
            self.fixture.expect("GATE_HAND_BACK","REARMED")
            self.fixture.expect("GATE_STATE","REVOKED")
            self.fixture.wait("RELEASED","CLOSED",{"PENDING"})
            self.fixture.expect("STATUS","IDLE")
            self.fixture.expect("ISOLATION","ISOLATED")
            self.armed=False
            self.returned=True
            return "RELEASED"
        assert msg in ("STANDBY","PREPARE","PROBE","DIAL","LIVE")
        if msg=="DIAL" and self.case=="CHANGED":
            self.fixture.expect("SWAP","OK")
        reply=self.fixture.ask("GATE_"+msg,timeout)
        if msg=="STANDBY" and self.returned:
            self.fixture.expect("GATE_STATE","REVOKED")
            if reply=="READY":
                self.fixture.expect("FRESH_MEDIA","OK")
                self.fixture.expect("UNTOUCHED","UNTOUCHED")
                self.returned=False
        elif msg=="STANDBY":
            self.fixture.expect("DORMANT","DORMANT")
            self.fixture.expect("GATE_STATE","CLEAN")
        if msg=="DIAL" and reply=="DIALING":
            self.dials+=1
            assert self.dials<=self.rounds
            self.fixture.wait("RESULT","DUPLEX",{"START"})
            self.started=time.monotonic()
            self.armed=True
        return reply
    def select(self,trigger):
        self.control_source=trigger
        self.tray_at=time.monotonic()
        self.tray.set()
    def end_input(self):
        if self.released:return
        self.released=True
        self.fixture.expect("GATE_CLOSE","CLOSED")
        self.fixture.expect("GATE_STATE","REVOKED")
        if not self.armed:self.fixture.expect("UNTOUCHED","UNTOUCHED")
        self.fixture.expect("STOP","ENDED")
        if self.armed:self.fixture.wait("RELEASED","CLOSED",{"PENDING"})
        self.fixture.expect("ISOLATION","ISOLATED")
    def close(self):self.end_input()


class Meter:
    """Expose deterministic meter phases, never sample real endpoints."""
    def __init__(self,desktop):
        self.desktop=desktop
        self.finished=False
    def receive(self,*args):
        d=self.desktop
        if not d.armed:return json.dumps(dict(IDLE,dock_roles=7 if d.case=="DEFAULT" else 0))
        time.sleep(.085)
        age=time.monotonic()-d.started
        if d.case in ("STAGGER","ONE_PORT","FOREIGN_LATE") and age>=1.2:
            assert d.failed_at is None
            d.failed_at=time.monotonic()
            return json.dumps(dict(IDLE,dock_capture=True,dock_speakers=0))
        if d.case=="PORTS" and age>=1.2:
            return json.dumps(dict(IDLE,dock_mics=0,dock_speakers=0))
        if d.case=="LOST" and age>=1.2:
            d.fixture.expect("LOST","OK")
            d.fixture.wait("STATUS","OFFLINE",{"CAPTURE","ARMED"})
        if age>1.62:
            if not self.finished:
                d.fixture.expect("HANGUP","OK")
                d.fixture.expect("STATUS","ARMED")
                self.finished=True
            return json.dumps(dict(IDLE,dock_roles=7 if d.case=="DEFAULT" else 0))
        assert d.fixture.ask("RESULT")=="DUPLEX"
        return json.dumps(dict(IDLE,dock_capture=True,dock_render=age>.25,
               # Give the 650 ms in-call UI probe a distinct, silent listen interval.
               dock_audible=age>(1.02 if d.case in ("PASS","DEFAULT") else .76),
               unresolved_roles=7 if d.case=="DEFAULT" and age<.4 else 0,
               dock_roles=7 if d.case=="DEFAULT" and .4<=age<1.35 else 0,
               foreign_capture=d.case=="BUSY" and age>.9))
    def close(self):
        assert self.desktop.released or self.desktop.returned


def turn(fixture,trigger,case,data=None,rounds=1,rotations=0):
    assert not rotations or rounds>1 and 0<rotations<=7-rounds
    assert rounds==1 or (trigger=="KEYWORD" and data and case=="PASS" and 1<rounds<=6)
    desktop=Desktop(fixture,case,rounds)
    options={"key":"toggle" if trigger=="KEY" else "none","keyword":PHRASE,
             "quietStandby":trigger!="KEYWORD","autostart":False}
    streams=[]
    report=Transcript(trigger,rounds)
    buttons=threading.Event()
    buttons.action="call"
    buttons.state="READY"
    setup_times=[]
    split=case in ("STAGGER","ONE_PORT","FOREIGN_LATE")
    after=[]
    class Accelerated(w.web.Session):
        def open(self,**kwargs):
            state=super().open(**kwargs)
            if state=="READY" and self.repeats<rotations:
                self.ready_at-=1800
            return state
    def snapshot():
        if not split or desktop.failed_at is None:return dict(IDLE)
        assert desktop.released and desktop.dials==1
        elapsed=time.monotonic()-desktop.failed_at
        assert .26<=elapsed<=3 and not after
        after.append(round(elapsed*1000))
        return dict(IDLE,dock_speakers=0,dock_mics=int(case=="ONE_PORT"),foreign_render=case=="FOREIGN_LATE")
    def process(program,*opts):
        if program==w.web.HOST/"DotVoice.exe" and opts==("--station",):return desktop
        if program==w.web.HOST/"WebMeter.exe" and opts==("--watch","1"):
            assert all(f.closed for f in streams)
            return Meter(desktop)
        raise AssertionError("unexpected helper")
    def frames(program,opt):
        assert program=="DockWakeInput.exe" and opt=="--wake-frames" and data and trigger=="KEYWORD"
        assert all(s.closed for s in streams)
        if len(streams)<rotations:
            assert not desktop.armed and not desktop.dials and not report.hits and not report.prepared
            assert len(streams)==desktop.renewals
        if 0<len(streams)<=rotations:setup_times.append(report.setup_page)
        stream=Input(data,report.armed,len(streams)<rotations)
        streams.append(stream)
        return stream
    @contextmanager
    def keys(action):
        assert action in ("call","none","hangup")
        yield buttons if action=="call" else threading.Event()
    class Readings:
        def get(self,timeout):
            time.sleep(.02)
            if trigger=="KEY":
                buttons.at=time.monotonic()
                buttons.set()
            if trigger in ("TRAY","PANEL"):desktop.select(trigger)
            return w.station.NOW(),dict(IDLE)
    @contextmanager
    def readings(pid):
        assert pid==(-1 if trigger=="KEYWORD" else None)
        yield Readings()
    with ExitStack() as stack:
        home=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        def sub(obj,name,value):stack.enter_context(patch.object(obj,name,value,create=True))
        sub(sys,"frozen",True)  # same local face feed path as the Windows package
        sub(w.web,"HOME",home)
        sub(w.web.BIND,"is_file",lambda:True)
        sub(w.web.BIND,"revision",lambda:("fixture",) if rounds>1 or split else None)
        sub(w.web,"settings",lambda:dict(options))
        if rotations:sub(w.web,"Session",Accelerated)
        sub(w.web,"Pipe",process)
        sub(w.web,"key_listener",keys)
        sub(w.audio,"snapshot",snapshot)
        sub(w.station.local,"native_busy",lambda:False)
        sub(w.audio,"child",frames)
        sub(w.station,"meter",readings)
        sub(w.station,"paused",lambda:report.finished)
        for name in ("STATUS","END_CALL"):sub(w.station,name,home/name)
        for name in ("WORK","FACE","STOP"):sub(w.live,name,home/name)
        detector=kws.Detector(PHRASE) if data else None
        signal=w.station.web_round(detector,report,options)
        if rounds>1:
            assert signal=="PAUSED" and report.finished,(signal,report.states)
            assert all(stream.closed for stream in streams) and len(streams)==rounds+1+rotations
            assert report.hits==report.prepared==report.heard==report.duplex==desktop.dials==rounds
            assert len(report.proofs)==rounds and report.trial.baseline is not None
            assert report.states.count("LOCAL_KEYWORD")==rounds+1+rotations and report.states.count("ENDED")==rounds
            assert desktop.released
            verify_turns(report.feed,report.changes,rounds)
            if rotations:
                assert len(setup_times)==desktop.renewals==report.states.count("ROTATE")==rotations
                assert all(200<=t<=3000 for t in setup_times)
                print("IDLE_ROTATIONS",rotations,"RECHECK_MS",setup_times,flush=True)
            print("REPEAT",rounds,"WAITS",rounds+1,"RETURN_MS",report.returns,flush=True)
            return tuple(report.changes)
        assert signal=="KEYWORD",(signal,report.states)
        assert len(streams)==(1 if data else 0)
        assert report.last_trigger==trigger
        expected={"PASS":"ENDED","DEFAULT":"ENDED","BUSY":"ROUTE_CONFLICT",
                  "CHANGED":"DIAL_REFUSED","LOST":"MEDIA_LOST","PORTS":"ROUTE_CONFLICT",
                  "STAGGER":"ROUTE_CONFLICT","ONE_PORT":"ROUTE_CONFLICT","FOREIGN_LATE":"ROUTE_CONFLICT"}[case]
        assert report.last_result==expected,(report.last_result,expected,report.states)
        assert desktop.dials==(0 if case=="CHANGED" else 1)
        if case in ("PASS","DEFAULT"):
            assert report.prepared==report.heard==report.duplex==1 and report.ui_ok
            verify_turns(report.feed,report.changes,1)
        if case=="CHANGED":
            assert not report.ui_ok and not report.duplex and not report.heard
        if split or case in ("BUSY","LOST","CHANGED","PORTS"):
            assert report.changes[-1]=="interrupted",report.changes
        assert report.attempt["result"]==expected
        if case in ("PASS","DEFAULT"):
            assert 0<=report.attempt["dial"]<=report.attempt["capture"]<=report.attempt["duplex"]<=report.attempt["signal"]<=report.attempt["finish"]
            assert 0<=report.attempt["ui"]<=report.attempt["finish"]
        proof=report.trial.verdict()
        assert report.trial.done and proof["result"]==expected,(proof,report.states)
        assert proof["timing_ms"]=={k:v for k,v in report.attempt.items() if k in w.station.CALL_POINTS}
        expected_issue={"BUSY":"INPUT_BUSY","PORTS":"PORTS_LOST"}.get(case)
        if split:
            assert len(after)==1 and report.duplex==report.heard==1 and desktop.released
            expected_issue="PORTS_LOST" if case=="STAGGER" else "SPEAKER_LOST"
            assert report.attempt.get("first_issue")==("SPEAKER_LOST" if case=="STAGGER" else None)
            assert not report.reconnects
            print("POST_RELEASE_MS",case,after[0],expected_issue,flush=True)
        assert report.attempt.get("issue")==expected_issue
        assert set(report.attempt)==set(proof["timing_ms"])|{"result"}|({"issue"} if expected_issue else set())|({"first_issue"} if case=="STAGGER" else set())
        if case=="PORTS":assert report.heard and report.ui_ok and report.duplex==1
        assert proof["clean_end"]==(case in ("PASS","DEFAULT"))
        assert proof["signal_confirmed"]==report.ui_ok
        print(trigger,case,expected,proof["step"],",".join(report.changes),flush=True)
        return tuple(report.changes)


def replay_v1(trace):
    """Send the station trace over the Windows path to the shipping page.

    The only peer, identity and device are the same in-memory fixtures as
    the installer tests. Reject repeated receipts or a non-advancing frame.
    """
    import os
    from zipfile import ZipFile
    from OrbitDesk.band import __main__ as cli,link,transport,verified_bundle
    from OrbitDesk.band.test_band import D,REQ,PACKAGE
    from OrbitDesk.creator.loopback import PagePeer
    from OrbitDesk.creator.test_compiled import Feed

    if not __debug__ or not trace or trace[0]!="idle":raise ValueError("Need an initial idle frame")
    with tempfile.TemporaryDirectory() as temp,ExitStack() as guards:
        root=Path(temp)
        guards.enter_context(patch.dict(os.environ,{"LOCALAPPDATA":temp}))
        page=root/"watch.js"
        with ZipFile(io.BytesIO(verified_bundle())) as bundle:
            page.write_bytes(bundle.read("pages/Face/index.js"))
        peer=PagePeer(page)
        for module,name,value in ((transport.socket,"socket",lambda *a,**kw:peer),
                                  (cli,"paired_devices",lambda:[D]),(link,"time",peer.clock),
                                  (w.live,"ORDER",root/"order"),(w.live,"CANCEL",root/"cancel"),
                                  (w.live.web,"HOME",root)):
            guards.enter_context(patch.object(module,name,value))
        guards.enter_context(patch.object(transport._Session,"_pace"))
        stream=Feed()
        confirmed=[]
        def observe(row):
            if row["event"]!="ack":return
            receipt=row["receipt"]
            assert receipt["v"]==10 and receipt["build"]==19 and receipt["fail"]==0
            if peer.finish or receipt["event"]=="exit" or receipt["light"]!="held":return
            previous=confirmed[-1]["frames"] if confirmed else 0
            if receipt["frames"]<=previous or receipt["state"]!=trace[len(confirmed)]:return
            assert receipt["skin"]==0
            confirmed.append(receipt)
            if len(confirmed)==len(trace):
                peer.finish=True
            else:
                cmd=dict(state=trace[len(confirmed)],skin=0)
                stream.commands.put(json.dumps(cmd).encode("ascii")+b"\n")

        try:result=cli.execute("link",dict(REQ,confirm=PACKAGE),stream=stream,emit=observe)
        finally:stream.commands.put(b'{"stop":"yes"}\n')
        assert result["reason"]=="exit" and result["screen_verified"] is False
        assert peer.closed and peer.last["ended"] and not peer.last["timers"] and not peer.last["writes"]
        assert [ack["state"] for ack in confirmed]==list(trace)
        return confirmed


def run():
    if not __debug__ or any(a not in ("--wake","--prior") for a in sys.argv[1:]):raise SystemExit(2)
    wake="--wake" in sys.argv
    data=audio() if wake else None
    with Fixture() as fixture:
        trace=turn(fixture,"KEYWORD" if wake else "KEY","PASS",data)
        turns=[trace]
        for trigger,case in (("KEY","DEFAULT"),("TRAY","CHANGED"),("PANEL","BUSY"),("KEY","LOST"),("KEY","PORTS"),
                             ("KEY","STAGGER"),("KEY","ONE_PORT"),("KEY","FOREIGN_LATE")):
            fixture.reset()
            turns.append(turn(fixture,trigger,case))
        if wake:
            fixture.reset()
            turns.append(turn(fixture,"KEYWORD","PASS",data,rounds=3,rotations=3))
    count=sum(len(replay_v1(turn)) for turn in turns)
    print("WINDOWS_V1",len(turns),"turns",count,"receipts")
    if "--prior" in sys.argv:
        from OrbitDesk.phone.integration import exercise_all
        exercise_all(watch_updates(trace),include_prior=True)
    print("PASS isolated station to compiled watch replay. No live device or call.")


if __name__=="__main__":run()
