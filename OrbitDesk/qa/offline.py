"""Reproducible offline checks of a trusted Orbit Desk development tree.

Run python -B -m OrbitDesk.qa.offline from the directory containing OrbitDesk.
Hardware, service, contact, pairing, call and account commands are not included.
The optional views create invisible WebView2 windows with local content only.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parents[2]
SUITES=("","voice","band","phone","faces","creator","qa")
NATIVE=tuple(("OrbitDesk/"+name+".ps1",) for name in (
    "test_binding","test_dot_gate","test_vault","test_share","test_panel","test_speaker","test_nearby","test_storage",
    "test_upload","test_voice_pulse","qa/test_dock_target","qa/test_meter_stop","qa/test_arrivals"))
VIEWS=(("OrbitDesk/qa/test_binding_flow.ps1",),("OrbitDesk/qa/test_voice_view.ps1",),
       ("OrbitDesk/qa/test_voice_view.ps1","-Small"))
NODE_FILES=("OrbitDesk/ui/test_ui.cjs","OrbitDesk/ui/test_model.cjs","OrbitDesk/faces/test_motion.cjs","work/ptt/webdot/test_session.cjs","work/ptt/webdot/test_dock.cjs")


def modules(base=ROOT/"OrbitDesk"):
    result=[]
    for suite in SUITES:
        folder=base/suite
        files=sorted(folder.glob("test_*.py"))
        if not files or folder.is_symlink() or folder.resolve().parent not in (base.resolve(),base.resolve().parent):
            raise ValueError("Missing or redirected suite: "+(suite or "desktop"))
        for path in files:
            if path.is_symlink() or not path.is_file() or not re.fullmatch("test_[a-z0-9_]+",path.stem):
                raise ValueError("Unexpected test file")
            result.append(".".join(filter(None,("OrbitDesk",suite,path.stem))))
    return result


def count_python(text):
    matches=re.findall(r"^Ran ([1-9]\d*) tests? in [0-9.]+s\s+OK\s*\Z",text,re.M)
    if len(matches)!=1:raise ValueError("Python summary incomplete or includes skipped tests")
    return int(matches[0])


def count_node(text):
    values={}
    for k in ("tests","pass","fail","cancelled","skipped","todo"):
        rows=re.findall(r"^# "+k+r" (\d+)$",text,re.M)
        if len(rows)!=1:raise ValueError("Incomplete TAP summary: "+k)
        values[k]=int(rows[0])
    if not values["tests"] or values["tests"]!=values["pass"] or any(
            values[k] for k in ("fail","cancelled","skipped","todo")):
        raise ValueError("JavaScript summary includes unfinished tests")
    return values["tests"]


def run(args,env,timeout=180):
    proc=subprocess.run(args,cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,timeout=timeout,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    text=proc.stdout.decode("utf-8",errors="replace").replace("\r\n","\n")
    if proc.returncode:
        print(text[-10000:],file=sys.stderr)
        raise RuntimeError("Offline check failed with exit code "+str(proc.returncode))
    return text


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native",action="store_true",help="Compile and run non-UI Windows test helpers")
    parser.add_argument("--views",action="store_true",help="Also exercise the local WebView2 fixtures")
    parser.add_argument("--phone",action="store_true",help="Check native APK export with the pinned optional phone kit")
    options=parser.parse_args()
    started=time.monotonic()
    scripts=list(NATIVE) if options.native else []
    if options.views:scripts+=VIEWS
    if options.phone:
        from OrbitDesk.rebuild import PHONE,PHONE_HASH
        apk=ROOT/"outputs"/PHONE
        if apk.is_symlink() or not apk.is_file() or hashlib.sha256(apk.read_bytes()).hexdigest()!=PHONE_HASH:
            raise ValueError("Missing or unexpected phone test APK")
        scripts.append(("OrbitDesk/test_phone_kit.ps1",))
    suites=modules()
    result={"mode":"offline","python_modules":len(suites),"native_checks":0,"webview_checks":0}
    with tempfile.TemporaryDirectory(prefix="orbit-check-") as sandbox:
        env=dict(os.environ,LOCALAPPDATA=sandbox,APPDATA=sandbox,PYTHONIOENCODING="utf-8",PYTHONUNBUFFERED="1",
                 PYTHONDONTWRITEBYTECODE="1",OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1")
        for field in ("PYTHONPATH","PYTHONHOME","NODE_OPTIONS","NODE_PATH","ORBIT_TEST_DIR","ORBIT_TEST_PAGES"):
            env.pop(field,None)
        print("Checking",len(suites),"Python modules",flush=True)
        result["python"]=count_python(run([sys.executable,"-B","-m","unittest",*suites,"-q"],env,360))
        print("Checking JavaScript and the simulated watch receiver",flush=True)
        result["javascript"]=count_node(run(["node","--test","--test-reporter=tap",*NODE_FILES],env))
        run(["node","OrbitDesk/watch10/test-receiver.cjs"],env)
        result["receiver"]=True
        print("Checking synthetic MCP status, work events and previews",flush=True)
        if "MCP_OK 5 " not in run([sys.executable,"-B","-m","OrbitDesk.qa.mcp_probe"],env):
            raise ValueError("Incomplete MCP validation")
        result["mcp"]=True
        for script in scripts:
            print("Checking"," ".join(script),flush=True)
            out=run(["powershell.exe","-NoLogo","-NonInteractive","-NoProfile","-File",*script],env)
            if "test_voice_view" in script[0] and any(x not in out for x in
                    ("VOICE_VIEW_OK 12","LOCAL_HINT_OK 4","SELECTION_VIEW_OK scans=2 states=6 real_devices=0","GUIDE_OK 4","NEARBY_OK 2 real_devices=0")):
                raise ValueError("Status fixture returned no complete sequence")
            result["webview_checks" if script in VIEWS else "native_checks"]+=1
    result["elapsed_seconds"]=round(time.monotonic()-started,2)
    print(json.dumps(result,sort_keys=True))


if __name__=="__main__":main()
