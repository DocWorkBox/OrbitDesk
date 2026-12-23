"""Validate the isolated render profile and missing Windows user directories.

Run only on trusted, freshly built Windows artifacts (no installed copy).
The synthetic profile has no account, authorizations, or voice preferences.
"""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile

from OrbitDesk import VERSION

BASE=Path(__file__).resolve().parents[2]
BUILD=BASE/"OrbitDesk"/".build"


def shell(exe,mode,env,folder,code=0,data=None):
    info=subprocess.STARTUPINFO()
    info.dwFlags|=subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow=subprocess.SW_HIDE
    result=subprocess.run([str(exe),mode],cwd=folder,input=data or b"",stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,env=env,timeout=65,startupinfo=info,creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode!=code:raise ValueError(f"{exe.name} {mode} exit {result.returncode} expected {code}")
    return result.stdout


def check(release):
    if os.name!="nt":raise ValueError("Requires Windows")
    if release.resolve()!=release or not release.is_relative_to(BASE) or release.is_symlink():
        raise ValueError("Use a local build output")
    bundle=release/f"OrbitDesk-{VERSION}-win64"
    setup=release/f"OrbitDesk-Setup-{VERSION}-x64.exe"
    worker=bundle/"engine"/"OrbitWorker.exe"
    binary=bundle/"OrbitDesk.exe"
    dot=worker.parent/"_internal"/"webdot"
    tools=[setup,binary,dot/"DotSetup.exe",dot/"DotVoice.exe"]
    if not all(p.resolve()==p and p.is_file() for p in [*tools,worker]):raise ValueError("Build required")
    BUILD.mkdir(exist_ok=True)
    temp=Path(tempfile.mkdtemp(dir=BUILD,prefix="local-storage-"))
    fixtures=temp/"first"
    dump=temp/"screens"
    scratch=temp/"temp"
    for p in (fixtures,dump,scratch):p.mkdir()
    env=dict(os.environ,TEMP=str(scratch),TMP=str(scratch),LOCALAPPDATA=str(fixtures),
             USERPROFILE=str(fixtures),APPDATA=str(fixtures),HOME=str(fixtures),
             ORBIT_TEST_DIR=str(dump),ORBIT_TEST_PAGES="1")
    env.pop("WEBVIEW2_USER_DATA_FOLDER",None)

    def request(action,profile):
        raw=json.dumps(dict(action=action)).encode("ascii")+b"\n"
        return json.loads(shell(worker,"--request",profile,bundle,data=raw))

    def verify():
        r=request("verifyDesktop",env)
        if not r.get("ok") or r.get("files",0)<100:raise ValueError("Package changed")
        return r["files"]

    count=verify()
    shell(binary,"--self-test",env,bundle)
    negative=0
    for value in (None,"Relative",str(temp/"missing")):
        bad=env.copy()
        if value is None:del bad["LOCALAPPDATA"]
        else:bad["LOCALAPPDATA"]=value
        for exe in tools:
            shell(exe,"--verify-only" if exe==setup else "--self-test",bad,bundle,17)
            negative+=1
        reply=request("verifyPackage",bad)
        if reply!=dict(ok=False,error="LOCAL_STORAGE"):raise ValueError("Storage not rejected")
        negative+=1

    # Reproduce the empty .NET known-folder condition. A render must have
    # its own temp directory, even if the caller supplies no user data path.
    if (temp/"missing").exists():raise ValueError("Created an unintended profile")
    shell(binary,"--render-test",bad,bundle)
    shots=list(dump.glob("OrbitDesk-*.png"))
    runs=list(scratch.glob("OrbitDesk-render-*"))
    if len(shots)!=16 or len(runs)!=1 or not (runs[0]/"OrbitDesk/Interface").is_dir():
        raise ValueError("Incomplete or misplaced fixture data")
    if (temp/"missing").exists() or (bundle/"OrbitDesk").exists() or verify()!=count:
        raise ValueError("Unexpected profile or application data")
    print("STORAGE_OK",count,"files",negative,"refusals",len(shots),"screens",temp.name)


if __name__=="__main__":
    if sys.argv[1:]:raise SystemExit("No arguments. Requires trusted outputs.")
    check(BASE/"outputs")
