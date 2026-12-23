"""Replay the signed page's receipts through the workstation's actual recovery policy.
Neither authorization nor a real device is needed. Durations use simulated clocks.
"""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import subprocess
from zipfile import ZipFile

from OrbitDesk.band import link, health, recovery


HERE=Path(__file__).resolve().parent
PINS={
    8:'c51f31f3eae37b5a174e5f0a402cf0585224cebbe1d19ee3bd77ca25e6d1d7a0',
    11:'7f944aca4483011734080cc15fcebbd8dbe9bd716ff502b0c05f27b6767e7d97',
    12:'4f1dfcd7e32d7df3d833dce71f9b5d6d673ccfef8ff1acbd6dde90d91b096dd7',
    13:'50bfc87cb170b5f88a1b3e179ec32c89601ee23d3948927882232118264e2d52',
    14:'37090f76946cb88c0ea625e7d8fb83c95e6bcd1dad67be931d3c7a25488d7ddb',
    15:'bf384c861ead4ec2833348bfb77a1dfb239a9999eb315c218b6b5d7ad205b0ed',
    16:'d99e7da5d87a6f1afc9785b0f8f2726d74bea53254b79afab4ea2b7acb97f706',
    17:'4e9e26bd1e78f34133f56db1292fbf09056c465f23c8bd8179f1f56c1a2964ff',
    18:'d76cb4f3795e3c48adff10ff6596efcf6c7808d272b51e83d0efbe161de53ae3',
    19:'564f1be0c164819eb8429818cdbae79aca393e130ec2684ec8fbea72d2370a4a'
}


def current(build):
    if build==8:
        path=HERE.parent/'band'/'assets'/'orbitpet-v8.rpk'
        if not path.is_file():path=HERE.parents[1]/'outputs'/'com.local.orbitpet.debug.0.1.7.rpk'
    elif build==19:
        path=HERE.parent/'band'/'assets'/'OrbitPet-V1.rpk'
    elif build in (11,12,13,14,15,16,17,18):
        path=HERE.parent/'band'/'assets'/('orbitpet-v%d.rpk'%build)
    else:raise ValueError
    if path.stat().st_size>2_400_000:raise ValueError
    return path.read_bytes()


def parse(packet):
    if not isinstance(packet,dict):raise ValueError
    cleaned=link.diagnostics(json.dumps(packet,ensure_ascii=False).encode('utf-8'))
    if not cleaned:raise ValueError
    return cleaned


def join(failed,resumed):
    if not isinstance(failed,list) or len(failed)!=3 or not isinstance(resumed,list) or len(resumed)!=2:
        raise ValueError
    rows=list(map(parse,failed+resumed))
    # Each compiled-page reply goes through the regular whitelist and both
    # production observers. No launch operation is present in this program.
    log=[]
    policy=recovery.Recovery(lambda role,**kwargs:log.append(role))
    counters=health.Tracker()
    status={}
    for entry in rows[:3]:
        host=entry['ms']
        counters.note_ms(status,entry,host)
        if policy.observe(entry,host/1000) is not None:raise ValueError
    if log!=['recovery_wait']:raise ValueError
    t=host/1000
    if policy.reserve(t+14.999) or not policy.reserve(t+15.001) or policy.reserve(t+15.02):
        raise ValueError
    for receipt in rows[3:]:
        now=host+15100+receipt["ms"]
        if policy.observe(receipt,now/1000) is not None:raise ValueError
        counters.note_ms(status,receipt,now)
    summary=health.view(status,True,now/1000)
    if not summary["advancing"] or log!=['recovery_wait','recovered']:raise ValueError
    if summary['hides']!=1 or summary['failed_hides']!=1 or summary['failed_hide_ms']!=15:
        raise ValueError
    # The same first two messages followed by an explicit exit can never
    # reserve an automatic reopen.
    guard=recovery.Recovery(lambda role,**kwargs:log.append(role))
    for entry in rows[:2]:guard.observe(entry,entry['ms']/1000)
    if guard.observe(dict(rows[2],event="exit",reason=3),t)!="exit" or guard.reserve(t+15.1):raise ValueError
    if log!=['recovery_wait','recovered']:raise ValueError
    return dict(interruption_ms=summary["failed_hide_ms"],lamp_failures_observed=summary["failed_hides"],
                status='verified_replay',screen_observed=False)


def pending_test(events):
    if type(events) is not list or not 6<=len(events)<=30:raise ValueError
    items=[parse(e) for e in events]
    t=health.Tracker()
    d={}
    expired=False
    for row in items:
        t.note_ms(d,row,100000+row['ms'])
        if row["light"]=="pending" and row["pending"]==1:
            expired=True
            if "growth_ms" in d:raise AssertionError('stale hold counted')
    last=items[-1]
    info=health.view(d,True,100+last["ms"]/1000)
    if not expired or last["pending"]!=1 or last["ok"]<4 or last["light"]!="held":
        raise AssertionError("fixture did not reproduce the missed callback")
    if not info["advancing"] or not 0<info["frame_run_sec"]<6:
        raise AssertionError("lamp recovered with positive historical timeout count but frame tracker stayed stalled")
    return dict(recovered_after_timeout=True,timeout_count=last['pending'],
                holds_after_timeout=last['ok']-1,new_run_sec=info['frame_run_sec'])


def repair_test(events):
    if type(events) is not list or len(events)!=4:raise ValueError
    replies=[parse(e) for e in events]
    called=[]
    policy=recovery.Recovery(lambda tag,**kw:called.append(tag))
    tracker=health.Tracker()
    observed={}
    for row in replies:
        ms=100000+row["ms"]
        tracker.note_ms(observed,row,ms)
        if policy.observe(row,ms/1000) is not None:raise ValueError
    info=health.view(observed,True,ms/1000)
    wait=info["refresh_waits"]
    if not wait or wait["count"]!=1 or wait["settle_ms"]!=24 or not info["advancing"]:
        raise AssertionError("expected a transient and a new frame")
    if (called or policy.pending is not None or policy.reserve(ms/1000+15.1)
            or info["missed_callbacks"] or info["hides"] or info["incidents"]):
        raise AssertionError("a foreground refresh is not an outage")
    return dict(refresh_waits=wait,wait_reopens=len(called),wait_timeouts=info["missed_callbacks"])


def evaluate(build,data):
    if type(build) is not int or build not in PINS or hashlib.sha256(data).hexdigest()!=PINS[build]:
        raise ValueError("unrecognized bundle")
    with ZipFile(io.BytesIO(data)) as z:
        manifest=json.loads(z.read("manifest.json"))
        if manifest.get('package')!='com.local.orbitpet' or manifest.get('versionCode')!=build:raise ValueError
        source=z.read("pages/Face/index.js")
    proc=subprocess.run(["node",str(HERE/"soak.cjs"),str(build)],input=source,stdout=subprocess.PIPE,
                        timeout=45,check=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    result=json.loads(proc.stdout)
    if result.get('build')!=build:raise ValueError
    exit_row=parse(result.pop("exit"))
    if exit_row['reason']!=3 or exit_row['event']!='exit':raise ValueError
    status=join(result.pop('fault'),result.pop('resume'))
    result.update(status)
    result.update(pending_test(result.pop("timeoutEvents")))
    result.update(repair_test(result.pop("transient")))
    return result


if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser(description='Local Vela timer and recovery regression tests')
    ap.add_argument('--include-v8',action='store_true',help='Also check the original local build in outputs folder or band assets')
    args=ap.parse_args()
    for build in ((8,11,12,13,14,15,16,17,18,19) if args.include_v8 else (13,15,16,17,18,19)):
        print(json.dumps(evaluate(build,current(build)),separators=(',',':')))
