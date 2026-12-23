"""Exercise local media policy and Dot controls in the actual muted Windows WebView2.
No user profile, application process, permission, device, external document or audio.
"""
from pathlib import Path
import os
import queue
import subprocess
import time
from threading import Thread

QA=Path(__file__).resolve().parent
HERE=QA.parent/".build"/"dot-lab"
PROGRAM=HERE/"DotLab.exe"
WEB=QA.parent.parent/"work"/"ptt"/"webdot"


class Fixture:
    def __init__(self):
        if os.name!="nt":
            raise RuntimeError("Windows WebView2 is required")
        for src in [QA/"dot-fixture.js",WEB/"dock.js",WEB/"identity.js",WEB/"dot-session.js"]:
            if src.read_bytes()!=(HERE/src.name).read_bytes():
                raise RuntimeError("Run OrbitDesk/qa/build.ps1 first")
        self.messages=queue.Queue()
        self.process=subprocess.Popen([str(PROGRAM),"--fixture"],cwd=HERE,
                creationflags=subprocess.CREATE_NO_WINDOW,stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,bufsize=0)
        def read():
            for line in self.process.stdout:
                self.messages.put(line.decode("ascii").strip())
            self.messages.put(None)
        self.thread=Thread(target=read,daemon=True)
        self.thread.start()
        try:self.expect(None,"FIXTURE",timeout=18)
        except Exception:
            self.close(False)
            raise

    def ask(self,cmd,timeout=4):
        if cmd is not None:
            self.process.stdin.write((cmd+"\n").encode("ascii"))
            self.process.stdin.flush()
        try:answer=self.messages.get(timeout=timeout)
        except queue.Empty:raise TimeoutError("Fixture stalled on "+str(cmd)) from None
        if answer is None:raise RuntimeError("Fixture closed on "+str(cmd))
        return answer

    def expect(self,cmd,want,timeout=4):
        answer=self.ask(cmd,timeout)
        if answer!=want:raise AssertionError((cmd,want,answer))

    def wait(self,cmd,want,transient,timeout=5):
        deadline=time.monotonic()+timeout
        while True:
            answer=self.ask(cmd)
            if answer==want:return
            if answer not in transient or time.monotonic()>deadline:
                raise AssertionError((cmd,want,answer))
            time.sleep(.035)

    def close(self,verify=True):
        try:self.process.stdin.close()
        except OSError:pass
        try:code=self.process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            code=self.process.wait(timeout=3)
        self.thread.join(.75)
        self.process.stdout.close()
        if verify and code:raise AssertionError(("Unexpected exit",code))

    def __enter__(self):return self

    def __exit__(self,kind,value,trace):self.close(not kind)

    def reset(self):
        self.expect("ISOLATION","ISOLATED")
        self.expect("RESET","IDLE",8)
        self.expect("IDENTITY","VERIFIED")
        self.expect("UNTOUCHED","UNTOUCHED")

    def prepare(self):
        self.expect("IDENTITY","VERIFIED")
        self.expect("PREPARE","PREPARING")
        self.wait("PROBE","READY",{"BUSY","PREPARING"})
        self.expect("UNTOUCHED","UNTOUCHED")

    def start(self):
        self.prepare()
        self.expect("DIAL","DIALING")
        self.wait("RESULT","DUPLEX",{"START"})
        self.expect("LIVE","CALL_UI")
        self.expect("STATUS","CAPTURE")


def verify():
    with Fixture() as t:
        t.expect("ISOLATION","ISOLATED")
        t.start()
        t.expect("STOP","ENDED")
        t.wait("RELEASED","CLOSED",{"PENDING"})
        print("OK 01  no early I/O, header, routed media, clones, disarm",flush=True)
        for i,(mode,answer) in enumerate([("SWAP","NO_DOT_CALL"),("OTHER","NO_DOT_CALL"),
                ("SIDEBAR","NO_DOT_CALL"),("DISABLED","NO_DOT_CALL"),
                ("AMBIGUOUS","AMBIGUOUS"),("PUSH","DIFFERENT_PAGE")],2):
            t.reset()
            t.prepare()
            t.expect(mode,"OK")
            t.expect("DIAL",answer)
            t.expect("UNTOUCHED","UNTOUCHED")
            print(f"OK {i:02}  {mode} refused",flush=True)
        for i,(mode,reason) in enumerate([("MISSING","OFFLINE"),("DUPLICATE","OFFLINE"),("BLOCK","ERROR")],8):
            t.reset()
            t.expect(mode,"OK")
            t.expect("PREPARE","PREPARING")
            t.wait("STATUS",reason,{"BUSY"})
            t.expect("DIAL",reason)
            t.expect("UNTOUCHED","UNTOUCHED")
            print(f"OK {i:02}  {mode} before dial",flush=True)
        t.reset()
        t.prepare()
        t.expect("FALLBACK","OK")
        t.expect("DIAL","DIALING")
        t.wait("RESULT","REFUSED",{"START"})
        t.expect("LIVE","MEDIA_LOST")
        print("OK 11  wrong capture device stopped",flush=True)
        t.reset()
        t.start()
        t.expect("LOST","OK")
        t.wait("STATUS","OFFLINE",{"CAPTURE","ARMED"})
        t.expect("LIVE","MEDIA_LOST")
        t.wait("RELEASED","CLOSED",{"PENDING"})
        t.expect("ISOLATION","ISOLATED")
        print("OK 12  endpoint loss released all media",flush=True)
        def cold():
            t.reset()
            t.expect("GATE_STANDBY","CHECKING")
            t.wait("GATE_STANDBY","READY",{"CHECKING"})
            t.expect("DORMANT","DORMANT")
            t.expect("GATE_STATE","CLEAN")

        cold()
        t.expect("GATE_CLOSE","CLOSED")
        t.expect("GATE_STATE","CLEAN")
        t.expect("DORMANT","DORMANT")
        print("OK 13  standby, no permission or device labels",flush=True)
        cold()
        t.expect("SWAP","OK")
        t.expect("GATE_PREPARE","NO_DOT_CALL")
        t.expect("GATE_STATE","CLEAN")
        t.expect("DORMANT","DORMANT")
        print("OK 14  identity mismatch before audio permission",flush=True)
        cold()
        t.expect("GATE_PREPARE","PREPARING")
        t.wait("GATE_PROBE","READY",{"BUSY"})
        t.expect("GATE_STATE","OPEN")
        t.expect("GATE_CLOSE","CLOSED")
        t.expect("GATE_STATE","REVOKED")
        t.expect("GATE_DIAL","INVALID_STATE")
        t.expect("UNTOUCHED","UNTOUCHED")
        print("OK 15  cancel between selection and dial",flush=True)
        cold()
        t.expect("MISSING","OK")
        t.expect("GATE_PREPARE","PREPARING")
        t.wait("GATE_PROBE","DOCK_ABSENT_ABSENT",{"BUSY"})
        t.expect("GATE_STATE","REVOKED")
        t.expect("UNTOUCHED","UNTOUCHED")
        t.expect("ISOLATION","ISOLATED")
        print("OK 16  missing endpoint revoked before dial",flush=True)
        for i,mode in enumerate(("FADED","GHOST","WRAPPER","DIM_CALL"),17):
            t.reset()
            t.prepare()
            t.expect(mode,"OK")
            t.expect("IDENTITY","NAME_ONLY" if mode=="DIM_CALL" else "PHONE_ONLY")
            t.expect("DIAL","NO_DOT_CALL")
            t.expect("UNTOUCHED","UNTOUCHED")
            t.expect("ISOLATION","ISOLATED")
            print(f"OK {i:02}  {mode} refused",flush=True)
        t.reset()
        t.expect("SPLIT","OK")
        t.expect("IDENTITY","VERIFIED")
        t.expect("UNTOUCHED","UNTOUCHED")
        t.expect("ISOLATION","ISOLATED")
        print("OK 21  visible split nickname",flush=True)
        cold()
        for count in range(3):
            if count:
                t.expect("GATE_STANDBY","CHECKING")
                t.wait("GATE_STANDBY","READY",{"CHECKING"})
                t.expect("STATUS","IDLE")
                t.expect("GATE_STATE","REVOKED")
                t.expect("FRESH_MEDIA","OK")
                t.expect("UNTOUCHED","UNTOUCHED")
            t.expect("GATE_PREPARE","PREPARING")
            t.wait("GATE_PROBE","READY",{"BUSY"})
            t.expect("GATE_DIAL","DIALING")
            t.wait("RESULT","DUPLEX",{"START"})
            t.expect("GATE_LIVE","CALL_UI")
            t.expect("HANGUP","OK")
            t.expect("STATUS","ARMED")
            t.expect("GATE_LIVE","RETURNED")
            t.expect("CAPTURE_STATE","OPENED")
            t.expect("PARKED","BUSY")
            t.expect("GATE_HAND_BACK","REARMED")
            t.expect("PARKED","CLEAN")
            t.expect("GATE_STATE","REVOKED")
            t.expect("STATUS","IDLE")
            t.wait("RELEASED","CLOSED",{"PENDING"})
            t.expect("ISOLATION","ISOLATED")
        t.expect("GATE_DIAL","INVALID_STATE")
        print("OK 22  same page, three complete calls with three grants and revocations",flush=True)
        cold()
        t.expect("GATE_PREPARE","PREPARING")
        t.wait("GATE_PROBE","READY",{"BUSY"})
        t.expect("GATE_DIAL","DIALING")
        t.wait("RESULT","DUPLEX",{"START"})
        t.expect("GATE_LIVE","CALL_UI")
        t.expect("HANGUP","OK")
        t.expect("GATE_LIVE","RETURNED")
        t.expect("SWAP","OK")
        t.expect("GATE_HAND_BACK","REJECTED")
        t.expect("GATE_STATE","REVOKED")
        t.expect("STATUS","IDLE")
        t.expect("GATE_STANDBY","INVALID_STATE")
        t.expect("ISOLATION","ISOLATED")
        print("OK 23  cannot rearm a different Dot",flush=True)
        cold()
        for _ in range(3):
            t.expect("GATE_RENEW","RENEWED")
            t.expect("GATE_STATE","CLEAN")
            t.expect("DORMANT","DORMANT")
            t.expect("GATE_STANDBY","CHECKING")
            t.wait("GATE_STANDBY","READY",{"CHECKING"})
            t.expect("UNTOUCHED","UNTOUCHED")
        print("OK 24  three idle rotations, same dormant page, no media",flush=True)
        t.expect("SWAP","OK")
        t.expect("GATE_RENEW","REJECTED")
        t.expect("GATE_STATE","CLEAN")
        print("OK 25  reject a changed idle target",flush=True)
        cold()
        t.expect("GATE_PREPARE","PREPARING")
        t.expect("GATE_RENEW","REJECTED")
        t.expect("GATE_STATE","REVOKED")
        t.expect("UNTOUCHED","UNTOUCHED")
        print("OK 26  reject activated idle renewal and revoke",flush=True)
        # A fresh document must replace page-owned media state. Never replay
        # a click while navigating or allow a grant before the second check.
        cold()
        for cycle in range(3):
            t.expect("GATE_PREPARE","PREPARING")
            t.wait("GATE_PROBE","READY",{"BUSY"})
            t.expect("GATE_DIAL","DIALING")
            t.wait("RESULT","DUPLEX",{"START"})
            t.expect("GATE_LIVE","CALL_UI")
            t.expect("HANGUP","OK")
            t.expect("GATE_LIVE","RETURNED")
            t.expect("GATE_NEW_DOCUMENT","RELOADED")
            t.expect("ISOLATION","ISOLATED")
            t.expect("GATE_STATE","REVOKED")
            t.expect("DORMANT","DORMANT")
            t.expect("UNTOUCHED","UNTOUCHED")
            t.expect("GATE_STANDBY","CHECKING")
            t.wait("GATE_STANDBY","READY",{"CHECKING"})
            t.expect("GATE_STATE","REVOKED")
        print("OK 27  three calls, isolated fresh documents and no extra dial",flush=True)
        t.expect("GATE_NEW_DOCUMENT","REJECTED")
        t.expect("GATE_STATE","REVOKED")
        print("OK 28  no document refresh from an unspent gate",flush=True)
        cold()
        for cycle in range(6):
            t.expect("GATE_PREPARE","PREPARING")
            t.wait("GATE_PROBE","READY",{"BUSY"})
            t.expect("GATE_DIAL","DIALING")
            t.wait("RESULT","DUPLEX",{"START"})
            t.expect("GATE_LIVE","CALL_UI")
            t.expect("HANGUP","OK")
            t.expect("GATE_LIVE","RETURNED")
            t.expect("GATE_PARK","REARMED")
            t.expect("PARKED","CLEAN")
            t.expect("GATE_STATE","REVOKED")
            t.expect("ISOLATION","ISOLATED")
            t.expect("SAME_GRAPH","OK")
            t.expect("GATE_STANDBY","CHECKING")
            t.wait("GATE_STANDBY","READY",{"CHECKING"})
            t.expect("DORMANT","DORMANT")
        print("OK 29  six user triggers, one audio graph, silent between calls, no retained track",flush=True)
        print("PASS 29 cases, 0 permissions requested, local fixture only")


if __name__=="__main__":
    verify()
