"""Timing benchmark. Simulated voice signals and app receipts. No hardware.
Runs the actual face selection, direct reader and update loop or phone relay on a local clock.
Run in a fresh interpreter: python -B -m OrbitDesk.qa.face_timing direct
Replace direct with phone to exercise the same inputs over the mock relay.
"""
import sys,os,tempfile,json,time,threading
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch
from types import SimpleNamespace

WINDOWS=(78,94,94,78,94,78,94,78,94,94,160,200,250,320,350,400,480,650,1200,2000)
OFFSETS=(57,211,169,129,43,17,338,282,104,235,59,202,77,41,189,13,92,246,435,94)

def trial(n,route):
    with ExitStack() as stack:
        root=Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="dummy-orbit-")))
        stack.enter_context(patch.dict(os.environ,{k:str(root)for k in ("LOCALAPPDATA","APPDATA","HOME")}))
        from OrbitDesk import live,VERSION
        from OrbitDesk.band import link
        from OrbitDesk.band.test_health import ack
        from OrbitDesk.voice import station as s,web
        def override(mod,k,value):stack.enter_context(patch.object(mod,k,value))
        override(web,"HOME",root)
        for k in ("FACE","WORK","STOP"):override(live,k,root/k)
        override(s,"STATUS",root/"voice.json")
        sequence=[];sent=[];read=[];pending=[];reply=[];events=[];ticks=[];problems=[]
        start=time.monotonic()
        def ms():return round((time.monotonic()-start)*1000)
        def until(target):
            while ms()<target:time.sleep(max(.001,(target-ms())/1000))
        def voice(phase,points):
            data=dict(state=phase,web=True,at=int(time.time()),attempt=points)
            assert live.save(s.STATUS,data)
            sequence.append([ms(),phase])
        voice("BUTTON_READY",{})
        class Watch:
            decoder=SimpleNamespace(buffer=bytearray())
            def open_pet(self):return object()
        class Feed(live.FaceFeed):
            read_power=False
            def current(self):
                v=super().current()
                if not read or v[0]!=read[-1][1]:
                    read.append([ms(),v[0]])
                return v
        client=Feed()
        def inbound(sock,deadline):
            ticks.append(ms())
            if pending:
                when,state=pending[0]
                if when<=deadline:
                    pending.pop(0)
                    time.sleep(max(0,when-time.monotonic()))
                    t=ms();reply.append([t,state])
                    return "ack",ack(orbit="ack",v=9,build=13,skin=0,seq=len(reply),state=state,ms=t,
                                      frames=max(1,t//100),ok=1+t//2500)
            time.sleep(max(0,deadline-time.monotonic()))
            raise TimeoutError
        def face(sock,target,state,skin):
            assert skin==0
            sent.append([ms(),state])
            pending.append([time.monotonic()+.028,state])
        class Phone:
            hello=None
            def settimeout(self,timeout):self.timeout=timeout
            def sendall(self,data):
                if data.startswith(b"ORBIT/1 "):
                    self.hello=b"READY "+data.split(b" ")[1]
                elif data==b"OPEN\n":return
                else:
                    cmd,state,skin=data.decode("ascii").split()
                    assert cmd=="FACE" and state in link.FACES
                    face(None,None,state,int(skin))
            def recv(self,n):
                if self.hello:
                    value,self.hello=self.hello,None
                    return value
                _,row=inbound(self,time.monotonic()+self.timeout)
                return b"ACK "+json.dumps(row,separators=(",",":")).encode()+b"\n"
        override(link,'_face',face)
        override(link,'_status',lambda *a:None)
        override(link,'_inbound',inbound)
        def emit(d):
            events.append(d["event"])
            assert d["event"] in ("requested","sent","ack")
        def worker():
            try:
                if route=="direct":
                    result=link.make_link("idle",client,emit)(Watch())
                    assert result["reason"]=="input_closed"
                else:
                    # A 0.24.1 checkout uses the original bound method.
                    current=client if callable(client) else client.current
                    assert live.relay.communicate(Phone(),current,emit,client.finished.is_set)=="input_closed"
            except BaseException as e:
                problems.append(repr(e))
        thread=threading.Thread(target=worker,daemon=True)
        thread.start()
        try:
            until(1480)
            for i,window in enumerate(WINDOWS[:n]):
                until(ms()+OFFSETS[i])
                if problems:raise AssertionError(problems)
                voice("KEY" if i%2==0 else "KEYWORD",{})
                cue=ms()
                until(cue+125);voice("DIALING",dict(dial=125))
                until(cue+220);voice("MIC_ONLY",dict(dial=125,capture=220))
                points=dict(dial=125,capture=220,duplex=391)
                until(cue+391);voice("LISTENING",dict(points))
                until(cue+828);points["ui"]=828;voice("LISTENING",dict(points))
                until(cue+828+window);points["signal"]=828+window;voice("SPEAKING",dict(points))
                until(cue+828+window+868);voice("RELEASING",dict(points))
                until(cue+828+window+1340);voice("BUTTON_READY",{})
            until(ms()+570)
        finally:
            client.finished.set()
            thread.join(3)
        assert not thread.is_alive() and not problems,problems
        assert [m for t,m in sent]==[m for t,m in reply]
        limit=250 if route=="direct" else 320
        min_gap=min(b-a for (a,_),(b,_) in zip(sent,sent[1:]))
        # Retain the older version's measured gaps for direct comparison.
        # Rounded millisecond ticks can differ by one at a boundary.
        if VERSION!="0.24.1":assert min_gap>=limit-1,(route,min_gap,limit)
        rows=[]
        for i in range(n):
            call=sequence[1+i*8:1+i*8+8]
            first,ready,speak,end=(call[j][0] for j in (0,4,5,7))
            def find(entries,state,since):
                return next((t-since for t,m in entries if since<=t<end and m==state),None)
            rows.append([ready-first,speak-ready,find(sent,"waiting",first),find(read,"thinking",ready),
                find(sent,"thinking",ready),find(sent,"working",speak),find(reply,"working",speak)])
        data=dict(duration=ms(),mock=True,route=route,version=VERSION,rows=rows,events=sequence,
                  output=sent,ack=reply,pc=read,checks=len(ticks),min_gap=min_gap)
        print(json.dumps(data,separators=(",",":")),flush=True)
if __name__=="__main__":
    if not __debug__ or len(sys.argv) not in (2,3) or sys.argv[1] not in ("direct","phone") or sys.argv[2:] not in ([],["--quick"]):
        raise SystemExit("Use direct or phone with optional --quick")
    trial(2 if len(sys.argv)==3 else 20,sys.argv[1])
