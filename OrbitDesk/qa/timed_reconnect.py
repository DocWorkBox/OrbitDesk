"""Wall-clock replay. No devices, profiles, microphone, login or actual reconnect.
Run one case with python -B -m OrbitDesk.qa.timed_reconnect normal.
"""
from contextlib import ExitStack,nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from types import SimpleNamespace
import json,subprocess,sys,threading,time

CASES=('disabled','normal','partial','foreign','locked','switched','cold')

def run(case):
 assert case in CASES
 enabled=case!='disabled'
 # Artificial test schedule. The two durations deliberately combine
 # separate scenarios. Do not present them as a recording of a call.
 span=40.391
 skew=.302
 from OrbitDesk.voice import station as s
 from OrbitDesk.voice.test_station import sample
 from OrbitDesk import docks
 assert s.NOW is time.monotonic or s.NOW is time.perf_counter
 options=dict(keyword='你好星眸',quietStandby=True,key='none',autostart=False,reconnect=enabled)
 active=0 if case=='cold' else 46.2
 epoch=s.NOW()
 def since():return s.NOW()-epoch
 def lost():return since()-active-skew
 events=[]
 requests=[]
 checks=[]
 def fail(*a,**kw):raise AssertionError('forbidden system interface')
 with ExitStack()as stack:
  home=Path(stack.enter_context(TemporaryDirectory(prefix='orbit-reconnect-')))
  def sub(obj,name,val):stack.enter_context(patch.object(obj,name,val))
  for name in ('ROOT','OFF','END_CALL','HANDOFF','STATUS','LOCK'):sub(s,name,home/name)
  for name in ('STOP','LOCK'):sub(s.call,name,home/('call_'+name))
  sub(s.web,'HOME',home)
  sub(s.web,'BIND',home/'binding')
  s.web.BIND.touch()
  def same(_):return case!='switched' or lost()<9
  sub(s.web,'settings',lambda:dict(options))
  sub(s.web,'key_listener',lambda _:nullcontext(threading.Event()))
  sub(docks,'configure',lambda *a,**k:True)
  sub(docks,'same_target',same)
  sub(s.local,'native_busy',lambda:False)
  sub(s.web,'dial',fail);sub(s,'listen',fail);sub(s.call,'child',fail)
  def reconnect():
   requests.append(round(lost(),3))
   if case not in ('normal','partial') or len(requests)!=1:fail()
   return 'DOCK_OFFLINE'
  sub(s,'reconnect',reconnect)
  class Session:
   def __init__(self):
    self.pipe=SimpleNamespace(tray=threading.Event(),proc=SimpleNamespace(poll=lambda:None))
   def open(self):return 'READY'
   def close(self):pass
  sub(s.web,'Session',Session)
  def read():
   if since()>98:fail()
   t=lost()
   if t>=span or t< -skew:return sample()
   if t<0:return sample(dock_speakers=0)
   if 7<=t<=12:
    if case=='locked':return sample(dock_speakers=0,dock_mics=0,unlocked=False)
    if case=='foreign':return sample(dock_speakers=0,dock_mics=0,foreign_capture=True)
    if case=='partial':return sample(dock_speakers=0)
   checks.append(round(t,3))
   return sample(dock_speakers=0,dock_mics=0)
  sub(s.call,'snapshot',read)
  class Meter:
   def get(self,timeout):time.sleep(timeout);return s.NOW(),read()
  sub(s,'meter',lambda pid:nullcontext(Meter()))
  class Watch:
   stdout=stderr=None
   def __init__(self,args,**kwargs):
    from io import BytesIO
    assert Path(args[0]).name=='DotCallActivity.exe' and args[1:]==['--await-dock']
    self.stdin=BytesIO()
   def wait(self,timeout):
    if self.stdin.closed:return 5
    time.sleep(timeout)
    if lost()>=span:return 0
    if since()>98:fail()
    raise subprocess.TimeoutExpired('watch',timeout)
  sub(s.subprocess,'Popen',Watch)
  class Observer(s.Report):
   def mark(self,state,*a,**kw):
    super().mark(state,*a,**kw)
    if not events or events[-1][0]!=state:events.append((state,round(since(),3)))
    if since()>98:fail()
    if state=='BUTTON_READY' and lost()>=span:s.OFF.touch()
  report=Observer()
  s.standby(report)
  assert report.state=='OFF' and [e[0] for e in events[-3:]]==['BUTTON_READY','PAUSED','OFF'],events
  assert report.hits==report.key_hits==report.tray_hits==report.panel_hits==report.duplex==0
  assert len(requests)==report.reconnects
  if case in ('normal','partial'):
   assert len(requests)==1,events
   anchor=next(t for t in checks if t>(12 if case=='partial' else -1))
   assert 14.995<=requests[0]-anchor<21,(events,checks)
  else:assert not requests,events
  print(json.dumps(dict(case=case,events=events,requests_after_both_absent_s=requests,full_checks=checks[:19],duration_s=round(since(),3),calls=0)))
if __name__=='__main__':
 if not __debug__ or len(sys.argv)!=2 or sys.argv[1] not in (*CASES,'--all'):
  raise SystemExit("Use --all or one case: "+", ".join(CASES))
 for test in CASES if sys.argv[1]=='--all' else [sys.argv[1]]:
  run(test)
