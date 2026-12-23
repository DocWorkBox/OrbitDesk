"""Small, explicit media leases. Do not open audio devices or read media."""
import contextlib
import json
import queue
import tempfile
import threading
import time
from pathlib import Path
import unittest
from unittest.mock import patch

from OrbitDesk import worker as worker

web=worker.web
station=worker.station
real_stop=web.call.stop


class Device:
    def __init__(self):
        self.lines=queue.Queue()
        self.closed=threading.Event()
        self.stdin=self.stdout=self

    def send(self,line):
        self.lines.put(line+b"\r\n")

    def readline(self,cap=80):
        while not self.closed.is_set():
            try:return self.lines.get(timeout=.05)[:cap]
            except queue.Empty:pass
        return b""

    def poll(self):return 0 if self.closed.is_set() else None
    def close(self):
        self.closed.set()
        self.lines.put(b"")
    terminate=close


def wait_for(yes,limit=2):
    start=time.monotonic()
    while not yes():
        if time.monotonic()-start>limit:raise AssertionError("deadline")
        time.sleep(.005)


class Keys(unittest.TestCase):
    def setUp(self):
        self.devices=[]
        self.launches=[]
        def child(name,opt):
            assert name=="DockKeys.exe" and opt in ("--desk-key","--desk-return")
            self.launches.append(opt)
            unit=Device()
            self.devices.append(unit)
            return unit
        self.stack=contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(web.call,"child",side_effect=child))
        self.stack.enter_context(patch.object(web.call,"stop",side_effect=lambda p:p.close()))
        self.stack.enter_context(patch.object(web,"_KEY_RETRY",.01))
        path=Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.stack.enter_context(patch.object(station,"STATUS",path/"state.json"))

    def test_standby_player_pauses_only_for_this_ready_voice_lease(self):
        with web.key_listener("call") as key:
            wait_for(lambda:len(self.devices)==1)
            p=self.devices[0]
            writes=[]
            p.write=lambda data:writes.append(data) or len(data)
            p.flush=lambda:None
            key.idle_player(None)
            p.send(b"READY")
            wait_for(lambda:key.state=='READY')
            generation=key.ready_at
            key.idle_player(generation-1)
            self.assertFalse(writes)
            key.idle_player(generation)
            key.idle_player(generation)
            self.assertEqual(writes,[b'I'])
            self.assertFalse(key.is_set())
            p.send(b"IDLE_READY")
            wait_for(lambda:key.idle_at==generation)
            self.assertFalse(key.is_set())
            p.send(b"START_PLAY")
            wait_for(key.is_set)
            self.assertEqual(key.media[0],"PLAY")
        self.assertEqual(len(self.devices),1)

    def test_standby_pause_is_not_inherited_after_focus_loss_or_used_for_hangup(self):
        for role in ('call','hangup'):
            n=len(self.devices)
            with web.key_listener(role) as key:
                wait_for(lambda:len(self.devices)>n)
                p=self.devices[n]
                writes=[]
                p.write=lambda data:writes.append(data) or 1
                p.flush=lambda:None
                p.send(b"READY")
                wait_for(lambda:key.state=='READY')
                old=key.ready_at
                key.idle_player(old)
                if role=='hangup':
                    self.assertFalse(writes)
                    continue
                p.send(b'IDLE_READY');p.send(b'YIELD')
                wait_for(lambda:len(self.devices)>n+1)
                b=self.devices[n+1]
                b.write=p.write;b.flush=p.flush
                b.send(b'READY')
                wait_for(lambda:key.state=='READY' and key.ready_at!=old)
                self.assertIsNone(key.idle_at)
                key.idle_player(old)
                self.assertEqual(writes,[b'I'])
                key.idle_player(key.ready_at)
                self.assertEqual(writes,[b'I',b'I'])
                self.assertFalse(key.is_set())

    def test_older_helper_or_closed_pipe_does_not_create_an_input(self):
        with web.key_listener("face") as key:
            wait_for(lambda:len(self.devices)==1)
            p=self.devices[0]
            p.write=lambda data:(_ for _ in ()).throw(BrokenPipeError())
            p.send(b'READY')
            wait_for(lambda:key.state=='READY')
            key.idle_player(key.ready_at)
            self.assertIsNone(key.idle_at)
            self.assertFalse(key.is_set())

    def test_confirmed_play_and_pause_have_identical_one_shot_handling(self):
        count=0
        for first,last,kind in [(b"START_PLAY",b"START","PLAY"),(b"START",b"START_PLAY","PAUSE")]:
            with web.key_listener("call") as key:
                wait_for(lambda:len(self.devices)>count)
                p=self.devices[count];count+=1
                p.send(b"READY")
                p.send(first)
                p.send(last)
                wait_for(p.closed.is_set)
                self.assertTrue(web.fresh_key(key))
                self.assertEqual(key.media[0],kind)
                self.assertEqual(key.state,"PRESSED")
            self.assertEqual(len(self.devices),count)

    def test_startup_play_is_observable_but_not_a_press(self):
        with web.key_listener("call") as key:
            wait_for(lambda:self.devices)
            p=self.devices[0]
            p.send(b"READY")
            p.send(b"PLAY_ONLY")
            wait_for(lambda:key.state=="PLAY_ONLY")
            self.assertFalse(key.is_set())
            self.assertIsNone(key.at)
            self.assertEqual(station.key_summary(key.state,key.action)["key_status"],"PLAY_ONLY")
            self.assertEqual(key.media[0],"PLAY_ONLY")
            p.send(b"START")
            wait_for(key.is_set)
            self.assertEqual(key.state,"PRESSED")

    def test_receipt_is_diagnostic_only_until_the_action_is_accepted(self):
        report=station.Report()
        with web.key_listener("call") as key:
            report.key_source=key
            wait_for(lambda:self.devices)
            p=self.devices[0]
            p.send(b"READY")
            p.send(b"PAUSE_SEEN")
            wait_for(lambda:getattr(key,"media",None) or key.state=="UNAVAILABLE")
            self.assertFalse(key.is_set())
            self.assertEqual(key.media[0],"PAUSE_SEEN")
            report.mark("LOCAL_KEYWORD",True)
            self.assertEqual(json.loads(station.STATUS.read_text())["key_event"],"PAUSE_SEEN")
            p.send(b"START")
            wait_for(key.is_set)
            self.assertEqual(key.media[0],"PAUSE")
        report.mark("KEY",True)
        report.key_source=None
        report.mark("DIALING",True)
        data=json.loads(station.STATUS.read_text())
        self.assertEqual(data["key_event"],"PAUSE")
        self.assertIs(type(data["key_event_at"]),int)
        self.assertFalse(data["key_hits"])
        self.assertIsNone(data["last_trigger"])

    def test_unarmed_media_signal_cannot_trigger(self):
        with web.key_listener("call") as key:
            wait_for(lambda:self.devices)
            self.devices[-1].send(b"PAUSE_SEEN")
            wait_for(lambda:key.state=="UNAVAILABLE")
            self.assertIsNone(key.media)
            self.assertFalse(key.is_set())

    def test_busy_wait_reacquire_only_after_explicit_yield(self):
        with web.key_listener("call") as key:
            wait_for(lambda:self.devices)
            a=self.devices[0]
            a.send(b"WAIT_MEDIA")
            wait_for(lambda:key.state=="WAIT_MEDIA")
            self.assertFalse(key.is_set())
            a.send(b"ARMING");a.send(b"READY")
            wait_for(lambda:key.state=="READY")
            self.assertFalse(key.is_set())
            a.send(b"YIELD")
            a.send(b"START")
            wait_for(lambda:len(self.devices)==2)
            self.assertTrue(a.closed.is_set())
            b=self.devices[-1]
            b.send(b"WAIT_MEDIA")
            b.send(b"ARMING")
            b.send(b"READY")
            wait_for(lambda:key.state=="READY")
            self.assertFalse(key.is_set())
            b.send(b"START")
            wait_for(key.is_set)
            self.assertTrue(web.fresh_key(key))
            self.assertFalse(web.fresh_key(key,now=key.at+3.001))
            self.assertFalse(web.fresh_key(key,now=key.at-.01))
        self.assertEqual(self.launches,["--desk-key","--desk-return"])
        self.assertTrue(all(p.closed.is_set() for p in self.devices))

    def test_press_needs_a_live_ready_lease_cancel_is_terminal(self):
        for lines in ((b"START",),(b"START_PLAY",),(b"WAIT_MEDIA",b"START_PLAY"),(b"WAIT_MEDIA",b"START"),(b"READY",b"WAIT_MEDIA",b"START"),
                      (b"READY",b"CANCEL",b"START"),(b"junk",),(b"READY",b"READY",b"START")):
            with self.subTest(lines=lines),web.key_listener("face") as key:
                count=len(self.devices)
                wait_for(lambda:len(self.devices)>count or self.devices and not self.devices[-1].closed.is_set())
                proc=self.devices[-1]
                for line in lines:proc.send(line)
                wait_for(proc.closed.is_set)
                self.assertFalse(key.is_set())
                self.assertEqual(key.state,"UNAVAILABLE")
        self.assertNotIn("--desk-return",self.launches)

    def test_quiet_cancellation_releases_child_and_never_rearms(self):
        for state in (b"READY",b"WAIT_MEDIA"):
            n=len(self.devices)
            with web.key_listener("hangup") as key:
                wait_for(lambda:len(self.devices)>n)
                p=self.devices[-1];p.send(state)
                wait_for(lambda:key.state==state.decode())
            self.assertTrue(p.closed.is_set())
            self.assertFalse(key.is_set())
        with web.key_listener("none") as key:
            self.assertEqual(key.state,"OFF")
            self.assertFalse(key.is_set())
        self.assertEqual(len(self.devices),2)

    def test_child_failure_never_disables_voice_or_calls_anyone(self):
        with patch.object(web.call,"child",side_effect=OSError("private")),web.key_listener("call") as key:
            wait_for(lambda:key.state=="UNAVAILABLE")
            self.assertFalse(key.is_set())

    def test_real_anonymous_pipes_between_processes(self):
        import sys,subprocess
        calls=[]
        first="import sys;print('READY',flush=True);print('YIELD',flush=True);print('START',flush=True);sys.stdin.buffer.read()"
        again="import sys;print('WAIT_MEDIA',flush=True);print('ARMING',flush=True);print('READY',flush=True);print('START',flush=True);sys.stdin.buffer.read()"
        def launch(name,mode):
            self.assertEqual(name,"DockKeys.exe")
            source=first if mode=="--desk-key" else again
            proc=subprocess.Popen([sys.executable,"-I","-B","-c",source],stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=0,
                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            calls.append((proc,mode))
            return proc
        with patch.object(web.call,"stop",real_stop),patch.object(web.call,"child",side_effect=launch):
            with web.key_listener("call") as key:
                wait_for(key.is_set,6)
                self.assertTrue(web.fresh_key(key))
                self.assertEqual([opt for _,opt in calls],["--desk-key","--desk-return"])
            for p,_ in calls:
                self.assertIsNotNone(p.poll())
                self.assertTrue(p.stdout.closed)
                self.assertTrue(p.stderr.closed)
                self.assertTrue(p.stdin.closed)
            self.assertFalse(key._thread.is_alive())

    def test_stalled_or_stopped_station_never_claims_a_live_key(self):
        info=dict(state="BUTTON_READY",running=True,key_status="READY",key_action="call",at=9000)
        with patch.object(worker,"band_exec",return_value={"devices":[]}),patch.object(worker.audio,"snapshot",return_value={}),\
                patch.object(station,"status",return_value=info),patch.object(worker.time,"time",return_value=9000):
            for at,run,expected in ((8987,True,"READY"),(8999,False,"OFF"),(8900,True,"OFF"),
                                   (9010,True,"OFF"),(None,True,"OFF"),(True,True,"OFF")):
                info.update(at=at,running=run)
                out=worker.handle({"action":"status"})
                self.assertEqual(out["voice"]["key_status"],expected)

    def test_status_only_contains_receipt_and_action_not_session_metadata(self):
        r=station.Report()
        r.mark("BUTTON_READY")
        with web.key_listener("call") as key:
            wait_for(lambda:self.devices)
            p=self.devices[-1];p.send(b"WAIT_MEDIA")
            wait_for(lambda:key.state=="WAIT_MEDIA")
            r.key_source=key
            r.mark("BUTTON_READY")
            record=json.loads(station.STATUS.read_bytes())
            self.assertEqual(record["key_status"],"WAIT_MEDIA")
            self.assertEqual(record["key_action"],"call")
            p.send(b"ARMING");p.send(b"READY")
            wait_for(lambda:key.state=="READY")
            r.mark("BUTTON_READY")
            self.assertEqual(json.loads(station.STATUS.read_bytes())["key_status"],"READY")
        r.mark("BUTTON_READY")
        self.assertEqual(json.loads(station.STATUS.read_bytes())["key_status"],"OFF")
        with patch.object(worker,"band_exec",return_value={"devices":[]}),patch.object(worker.audio,"snapshot",return_value={}),\
             patch.object(worker.usbview,"snapshot",return_value={}),patch.object(station,"status",return_value={
                    "state":"BUTTON_READY","running":True,"key_status":"SECRET","key_action":"SECRET"}):
            out=worker.handle(dict(action="exportDiagnostics"))
            self.assertNotIn("SECRET",json.dumps(out))
            self.assertEqual(out["report"]["voice"]["key_status"],"OFF")


if __name__=="__main__":unittest.main()
