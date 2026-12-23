"""Cross-runtime test. Only the Bluetooth transport, Android SDK and Vela runtime are fakes."""
from pathlib import Path
import os
import queue
import subprocess
import sys
import threading
import time
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from OrbitDesk import worker  # set up the same dependencies as the Windows worker
from OrbitDesk.phone import relay
from OrbitDesk.phone.toolchain import prepare, run, JDK, LAB, SRC, BASE, sha

VERSIONS={
    8: (BASE/"outputs"/"com.local.orbitpet.debug.0.1.7.rpk","c51f31f3eae37b5a174e5f0a402cf0585224cebbe1d19ee3bd77ca25e6d1d7a0"),
    9: (SRC.parent/"band"/"assets"/"orbitpet-v9.rpk","f27ee32fd8ac3ffbc0e7a37b045ea057edda2a1fa0f250a455bdbf3755a60405"),
    10:(SRC.parent/"band"/"assets"/"orbitpet-v10.rpk","1243f4fe4f1b08832f3718c353260ae32d6490afeae8e36a28c3ccc5b4cab157"),
    11:(SRC.parent/"band"/"assets"/"orbitpet-v11.rpk","7f944aca4483011734080cc15fcebbd8dbe9bd716ff502b0c05f27b6767e7d97"),
    12:(SRC.parent/"band"/"assets"/"orbitpet-v12.rpk","4f1dfcd7e32d7df3d833dce71f9b5d6d673ccfef8ff1acbd6dde90d91b096dd7"),
    13:(SRC.parent/"band"/"assets"/"orbitpet-v13.rpk","50bfc87cb170b5f88a1b3e179ec32c89601ee23d3948927882232118264e2d52"),
    14:(SRC.parent/"band"/"assets"/"orbitpet-v14.rpk","37090f76946cb88c0ea625e7d8fb83c95e6bcd1dad67be931d3c7a25488d7ddb"),
    15:(SRC.parent/"band"/"assets"/"orbitpet-v15.rpk","bf384c861ead4ec2833348bfb77a1dfb239a9999eb315c218b6b5d7ad205b0ed")
}
MODES=("waiting","thinking","working","done","interrupted","idle")


class Pipe:
    def __init__(self,proc):
        self.proc=proc
        self.queue=queue.Queue()
        self.timeout=2
        self.reader=threading.Thread(target=self.pump,daemon=True)
        self.reader.start()

    def pump(self):
        try:
            for row in self.proc.stdout:self.queue.put(row)
        finally:self.queue.put(b"")

    def settimeout(self,seconds):self.timeout=seconds
    def sendall(self,data):
        self.proc.stdin.write(data)
        self.proc.stdin.flush()

    def recv(self,limit):
        try:row=self.queue.get(timeout=self.timeout)
        except queue.Empty:raise TimeoutError from None
        if len(row)>limit:raise ValueError("unexpected length")
        return row


def exercise(version,folder,modes=MODES,*,observe_only=False):
    if len(modes)!=6 or not all(mode in MODES for mode in modes):raise ValueError("Expected six face updates")
    rpk,digest=VERSIONS[version]
    if sha(rpk)!=digest:raise ValueError("unexpected RPK")
    page=folder/("v%d.js"%version)
    with ZipFile(rpk) as z:page.write_bytes(z.read("pages/Face/index.js"))
    env=os.environ.copy()
    for key in ("JDK_JAVA_OPTIONS","JAVA_TOOL_OPTIONS","_JAVA_OPTIONS","CLASSPATH","NODE_OPTIONS","NODE_PATH"):
        env.pop(key,None)
    env.update(JAVA_HOME=str(JDK),TEMP=str(folder),TMP=str(folder))
    env["NO_COLOR"]="1"
    with subprocess.Popen([JDK/"bin"/"java.exe","-cp",str(folder)+os.pathsep+str(LAB/"android-all.jar"),
            "com.local.orbitpet.WatchHarness",SRC/"tests"/"rpk.cjs",page,str(version),
            "observe" if observe_only else "standard"],
            cwd=folder,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as proc:
        stream=Pipe(proc)
        sent=[]
        received=[]
        timeline=[]
        def current():
            ix=min(len(received),len(modes)-1)
            return modes[ix],ix%3
        def emit(message):
            timeline.append(message["receipt"]["event"] if message["event"]=="ack" else message["event"])
            if message["event"]=="sent":sent.append(message["state"])
            if message["event"]!="ack":return
            doc=message["receipt"]
            assert doc["v"]==({11:9,12:10,13:9,14:10,15:10}.get(version,version))
            assert doc.get("build",doc["v"])==version
            if doc["event"]=="state":
                if version>10:assert doc.get("level")==148 and doc["levelAge"]>=0
                mode,slot=current()
                assert doc["state"]==mode and doc["frames"]>0 and doc["light"]=="held",doc
                assert doc.get("skin")== (slot if version>=9 else None)
                received.append(mode)
            if doc["event"]=="exit":assert doc["reason"]==3
        try:
            end=time.monotonic()+15
            result=relay.communicate(stream,current,emit,lambda:time.monotonic()>end,observe_only=observe_only)
            assert result=="exit" and tuple(sent)==tuple(received)==tuple(modes),(result,sent,received)
            if observe_only:
                assert timeline.count("hide")==2 and timeline.count("resume")==2,timeline
                assert timeline.count("returned")==1 and timeline.count("recovery_wait")==1,timeline
                assert "recovery_requested" not in timeline and "recovered" not in timeline,timeline
                assert "sent" not in timeline[timeline.index("hide"):timeline.index("returned")],timeline
            assert proc.wait(timeout=5)==0
            if observe_only:print("Two simulated page hides, passive return confirmed")
            print("Windows -> Android -> compiled RPK v%d -> Android -> Windows: 6/6, exit, simulated"%version)
        finally:
            if proc.poll() is None:
                proc.stdin.close()
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill()
            stream.reader.join(2)


def exercise_all(modes=MODES,include_prior=False,*,observe_only=False):
    if not __debug__:raise RuntimeError("Assertions required")
    prepare()
    with TemporaryDirectory(dir=LAB,prefix="roundtrip-") as place:
        folder=Path(place)
        run("javac","--release","8","-encoding","utf8","-proc:none","-d",folder,
            "-classpath",LAB/"android-all.jar",SRC/"src"/"Wire.java",SRC/"src"/"Exchange.java",
            SRC/"tests"/"WatchHarness.java")
        for v in VERSIONS:
            if v!=8 or include_prior:exercise(v,folder,modes,observe_only=observe_only)


if __name__=="__main__":
    if set(sys.argv[1:])-{"--v8","--observe"}:
        raise SystemExit("python -B -m OrbitDesk.phone.integration [--v8] [--observe]")
    exercise_all(include_prior="--v8" in sys.argv,observe_only="--observe" in sys.argv)
