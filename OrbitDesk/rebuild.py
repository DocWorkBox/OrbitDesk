"""Build a clean Windows bundle offline, with explicit download-only preparation."""
import argparse
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory, mkdtemp
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
WORK = HERE / ".build"
CACHE = WORK / "wheelhouse-312"
LOCKS = [HERE / "windows-build.lock", HERE / "band/requirements-win312.lock"]
PROVIDER = HERE / "windows-provider.lock"
SDK_VERSION = "1.0.3719.77"
SDK = "microsoft.web.webview2"
NUGET_DIR = Path(".nuget") / "packages" / SDK / SDK_VERSION
NUGET_NAME = f"{SDK}.{SDK_VERSION}.nupkg"
NUGET_HASH = "2f6be3a10a1a8d6d1fde986af4131dab344f8181fffe75590824e0f4b037ed73"
NUGET_CONTENTS = ("lib/net462/Microsoft.Web.WebView2.Core.dll",
                  "lib/net462/Microsoft.Web.WebView2.WinForms.dll",
                  "runtimes/win-x64/native/WebView2Loader.dll",
                  "LICENSE.txt", "NOTICE.txt")
PHONE = "OrbitPhone-0.6.0-lab.apk"
PHONE_HASH = "a6d551e427f36eb591db26417f44383329d7005e41e32e9982be4ceaedc26746"
PIPE = [sys.executable, "-I", "-B", "-m", "pip", "--isolated",
        "--disable-pip-version-check", "--no-input", "--no-cache-dir"]
WHEEL_OPTS = ["--only-binary=:all:", "--require-hashes", "--no-deps", "--progress-bar", "off"]
HELPERS = ("build_wake.ps1", "build_meter.ps1", "build_keys.ps1", "build_reconnect.ps1",
           "webdot/build_meter.ps1", "webdot/build.ps1 -Target Setup", "webdot/build.ps1 -Target Voice")


def normal(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def pins(paths):
    locked = {}
    for path in paths:
        for line in path.read_text("utf8").splitlines():
            line = line.partition("#")[0].strip()
            if not line:continue
            match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9_.-]*)==(\d+(?:\.\d+)*) +--hash=sha256:([0-9a-f]{64})", line)
            if not match or normal(match[1]) in locked:
                raise ValueError("Invalid or repeated dependency in " + path.name)
            locked[normal(match[1])] = (match[2], match[3])
    if not locked:raise ValueError("Empty lock files")
    return locked


def relative_file(root, file):
    if (not file.is_file() or file.is_symlink() or file.is_junction() or
        ".." in file.parts or not file.is_relative_to(root) or file.resolve() != file):
        raise ValueError("Missing file or indirect path under source tree: " + file.name)
    return file.relative_to(root).as_posix()


def ordinary_folder(path):
    path.mkdir(exist_ok=True)
    if path.is_junction() or path.is_symlink() or path.resolve() != path:
        raise ValueError("Indirect working directory: " + path.name)
    return path


def stage_parent(root):
    # The Windows installer also stages its rollback fixture under TEMP.
    # Leave space for the versioned backup and the longest license directory.
    nested=root/"OrbitDesk"/".build"
    return nested if len(str(nested).encode("utf-16-le"))//2 <= 82 else root


def stage_wheels(cache, stage, required):
    verified = {}
    for file in cache.glob("*.whl"):
        fields = file.stem.split("-")
        if len(fields) < 5:continue
        name = normal(fields[0])
        if name not in required:continue
        version, digest = required[name]
        if fields[1] != version:continue
        relative_file(cache,file)
        if sha256(file.read_bytes()).hexdigest() != digest:continue
        if name in verified:raise ValueError("Duplicate cached wheel: " + name)
        verified[name] = file
    missing = sorted(required.keys()-verified.keys())
    if missing:raise ValueError("Missing or incorrect wheel hashes: "+", ".join(missing)+". Use --prepare.")
    stage.mkdir()
    for file in verified.values():
        shutil.copyfile(file,stage / file.name)


def stage_sdk(blob, dst, digest=NUGET_HASH):
    if sha256(blob).hexdigest() != digest:raise ValueError("WebView2 SDK package hash mismatch")
    with ZipFile(BytesIO(blob)) as archive:
        if any(archive.namelist().count(name) != 1 for name in NUGET_CONTENTS):
            raise ValueError("Unexpected SDK entries")
        for name in NUGET_CONTENTS:
            f = dst / name
            f.parent.mkdir(parents=True,exist_ok=True)
            with f.open("xb") as handle:handle.write(archive.read(name))


def sdk_blob(download):
    package = CACHE / NUGET_NAME
    stock = Path.home() / NUGET_DIR / NUGET_NAME
    if package.is_file():
        relative_file(CACHE,package)
        data = package.read_bytes()
    elif stock.is_file():
        data = stock.read_bytes()
    elif download:
        from urllib.request import urlopen
        with urlopen(f"https://api.nuget.org/v3-flatcontainer/{SDK}/{SDK_VERSION}/{NUGET_NAME}", timeout=45) as res:
            if not res.geturl().startswith("https://"):raise ValueError("Invalid package origin")
            data = res.read(64*1024*1024)
    else:raise ValueError("Missing WebView2 SDK. Use --prepare.")
    if sha256(data).hexdigest() != NUGET_HASH:raise ValueError("Unexpected WebView2 SDK")
    if download and not package.exists():
        with package.open("xb") as out:out.write(data)
    return data


SHARE_VERSION = "0.16.11"
SHARE_NAME = f"zxing.net.{SHARE_VERSION}.nupkg"
SHARE_SHA = "7d39234d668e558b3d374d18116ed57021d7c0df482801f1e1db4f1db9314ec3"
SHARE_DIR = Path(".nuget/packages/zxing.net") / SHARE_VERSION


def stage_share(user,download=False):
    # Only an exact, pinned package can be staged. The build script independently
    # opens it read-only and verifies both this file and the single net48 binary.
    local=CACHE/SHARE_NAME
    global_copy=Path.home()/SHARE_DIR/SHARE_NAME
    url=f"https://api.nuget.org/v3-flatcontainer/zxing.net/{SHARE_VERSION}/{SHARE_NAME}"
    if local.is_file():
        relative_file(CACHE,local)
        blob=local.read_bytes()
    elif global_copy.is_file():blob=global_copy.read_bytes()
    elif download:
        from urllib.request import urlopen
        with urlopen(url,timeout=45) as res:
            if res.geturl() not in (url,url.replace("api.nuget.org","nuget.azure.cn")):
                raise ValueError("Unknown package origin")
            blob=res.read(32*1024*1024)
    else:raise ValueError("Missing ZXing.Net 0.16.11. Use --prepare.")
    if sha256(blob).hexdigest()!=SHARE_SHA:raise ValueError("Unexpected ZXing.Net package")
    if download and not local.exists():
        with local.open("xb") as out:out.write(blob)
    directory=user/SHARE_DIR
    directory.mkdir(parents=True,exist_ok=True)
    with (directory/SHARE_NAME).open("xb") as out:out.write(blob)


def make_env(stage, parent):
    win = Path(parent["WINDIR"])
    sys32 = win / "System32"
    ps = sys32 / "WindowsPowerShell/v1.0"
    user = stage / "u"
    hold = stage / "t"
    local, roaming = user/"AppData/Local", user/"AppData/Roaming"
    for folder in (local,roaming,hold):folder.mkdir(parents=True,exist_ok=True)
    env = {key:parent[key] for key in ("ProgramData","ProgramFiles","ProgramFiles(x86)",
           "ProgramW6432","SystemDrive","PROCESSOR_ARCHITECTURE","NUMBER_OF_PROCESSORS",
           "PATHEXT","COMSPEC","OS") if key in parent}
    env.update(WINDIR=str(win),SystemRoot=str(win),HOME=str(user),USERPROFILE=str(user),
               APPDATA=str(roaming),LOCALAPPDATA=str(local),TEMP=str(hold),TMP=str(hold),
               PSModulePath=str(ps/"Modules"),PIP_CONFIG_FILE="nul",PYTHONNOUSERSITE="1",
               PYTHONDONTWRITEBYTECODE="1",PYTHONUTF8="1",
               PATH=os.pathsep.join(map(str,(stage/"e/Scripts",sys32,win,ps,sys32/"Wbem"))))
    return env


def check_manifest(manifest, checks):
    if not manifest.exists():return
    lines = manifest.read_text("utf8").splitlines()
    expected = {v+"  "+k for k,v in checks.items()}
    if len(lines) != len(expected) or set(lines) != expected:
        raise ValueError("Sources differ from SHA256SUMS.txt. Check the source ZIP or use an explicit development checkout.")


def stage_sources(dst, phone):
    sys.path.insert(0,str(ROOT))
    from OrbitDesk.source_archive import paths
    from OrbitDesk.qa.payload import check_guides,check_source_copy
    from OrbitDesk import VERSION
    checks, docs = {}, {}
    for f in sorted(paths):
        name = relative_file(ROOT, f)
        blob = f.read_bytes()
        target = dst / name
        target.parent.mkdir(parents=True,exist_ok=True)
        with target.open("xb") as out:out.write(blob)
        checks[name]=sha256(blob).hexdigest()
        if name.endswith(".md") and "/upstream/" not in name:docs[name]=blob.decode("utf8")
    check_manifest(ROOT / "SHA256SUMS.txt",checks)
    check_source_copy(dst,checks)
    check_guides(docs,checks.keys())
    (dst / "outputs").mkdir()
    if phone:
        apk = ROOT / "outputs" / PHONE
        relative_file(ROOT,apk)
        data = apk.read_bytes()
        if sha256(data).hexdigest() != PHONE_HASH:raise ValueError("Unrecognized optional phone package")
        (dst / "outputs" / PHONE).write_bytes(data)
    print("Checked",len(checks),"source files. Phone test APK included:",phone,flush=True)
    return VERSION


def requirements(locked):
    return "".join(f"{name}=={v} --hash=sha256:{h}\n" for name,(v,h) in sorted(locked.items()))


def save_packages(source, version, phone):
    names = [f"OrbitDesk-Setup-{version}-x64.exe", f"OrbitDesk-{version}-win64.zip"]
    folder = ordinary_folder(ROOT/"outputs")
    out = Path(mkdtemp(dir=folder, prefix="rebuild-phone-" if phone else "rebuild-"))
    manifest = []
    for name in names:
        original = source / "outputs" / name
        target = out / name
        digest = sha256(original.read_bytes()).hexdigest()
        shutil.copyfile(original,target)
        if sha256(target.read_bytes()).hexdigest() != digest:raise ValueError("Release copy mismatch")
        manifest.append(f"{digest}  {name}\n")
    (out / "SHA256SUMS.txt").write_text("".join(manifest),"ascii")
    print("Verified build in outputs/"+out.name,flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--reproducible",action="store_true",
                     help="Pin Roslyn SDK 8.0.420, the build timestamp and Python module order")
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--prepare",action="store_true",help="Only fill and verify the package cache (PyPI and NuGet)")
    group.add_argument("--with-phone",action="store_true",help="Also bundle the SHA-checked local Android lab APK")
    args=cli.parse_args()
    if os.name!="nt" or sys.version_info[:2] != (3,12) or sys.maxsize<2**32 or sys.implementation.name!="cpython":
        cli.error("Use 64-bit Windows CPython 3.12 with pip")
    ordinary_folder(WORK)
    ordinary_folder(CACHE)
    sys.path.insert(0,str(ROOT))
    from OrbitDesk import typography
    with TemporaryDirectory(dir=ordinary_folder(stage_parent(ROOT)),prefix=".r") as folder:
        stage=Path(folder)
        env=make_env(stage,os.environ)
        if args.reproducible:
            env.update(ORBIT_REPRO_BUILD="1", PYTHONHASHSEED="0", SOURCE_DATE_EPOCH="1704067200",
                       DOTNET_NOLOGO="1", DOTNET_CLI_TELEMETRY_OPTOUT="1",
                       DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1", DOTNET_CLI_HOME=str(stage/"u"))
        src=stage/"s"
        src.mkdir()
        def run(caption, *cmd):
            print("> "+caption,flush=True)
            sp.run(cmd,check=True,env=env,cwd=src,stdin=sp.DEVNULL,creationflags=sp.CREATE_NO_WINDOW)
        wheels = stage/"w"
        locked=pins(LOCKS)
        all_locked=pins([*LOCKS, PROVIDER])
        req=stage/"requirements.txt"
        req.write_text(requirements(all_locked if args.prepare else locked),"ascii")
        if args.prepare:
            run("Download locked wheels",*PIPE,"download",*WHEEL_OPTS,"--dest",str(stage/"d"),
                "--index-url","https://pypi.org/simple","--retries","2","--timeout","30","-r",req)
            stage_wheels(stage/"d",wheels,all_locked)
            stage_sdk(sdk_blob(True),stage/"u"/NUGET_DIR)
            stage_share(stage/"u",True)
            typography.prepare(CACHE)
            for f in wheels.iterdir():
                dst=CACHE/f.name
                if dst.exists():
                    relative_file(CACHE,dst)
                    if dst.read_bytes()!=f.read_bytes():raise ValueError("Conflicting cached wheel: "+f.name)
                else:
                    with dst.open("xb") as out:out.write(f.read_bytes())
            print("Cache ready:",len(all_locked),"wheels, WebView2 SDK, ZXing.Net and licensed MiSans resources",flush=True)
            return
        version=stage_sources(src,args.with_phone)
        typography.stage(CACHE,src/"OrbitDesk")
        if pins([src/file.relative_to(ROOT) for file in LOCKS]) != locked:raise ValueError("Lock changed")
        if pins([src/file.relative_to(ROOT) for file in [*LOCKS, PROVIDER]]) != all_locked:
            raise ValueError("Source dependency pins changed")
        stage_wheels(CACHE,wheels,all_locked)
        from OrbitDesk.stage_provider import stage as prepare_account
        prepare_account(wheels,src)
        stage_sdk(sdk_blob(False),stage/"u"/NUGET_DIR)
        stage_share(stage/"u")
        py=stage/"e/Scripts/python.exe"
        run("Create temporary Python environment",sys.executable,"-I","-B","-m","venv","--without-pip",stage/"e")
        run("Install verified local wheels",*PIPE,"--python",py,"install","--no-index","--find-links",wheels,
            "--no-compile",*WHEEL_OPTS,"-r",req)
        run("Check all dependencies",*PIPE,"--python",py,"check")
        env["ORBIT_SDK_REQUIRED"]="1"
        run("Test owner provider with simulated HTTP and a temporary user",py,"-B","-m","unittest",
            "OrbitDesk.qa.test_owner_sdk","OrbitDesk.band.test_owner","OrbitDesk.band.test_owner_login",
            "OrbitDesk.band.test_enroll")
        del env["ORBIT_SDK_REQUIRED"]
        # The existing build script includes this source-mode optional search path.
        # All direct-mode wheels are already in our new virtual environment.
        (src/"OrbitDesk/band/.deps").mkdir()
        ps=Path(env["WINDIR"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
        opts=[ps,"-NoProfile","-NonInteractive","-File"]
        for line in HELPERS:
            name,*arguments=line.split()
            run(line,*opts,src/"work/ptt"/name,*arguments)
        run("Compile and test worker + window",*opts,src/"OrbitDesk/build.ps1",
            *(["-WithPhone"] if args.with_phone else []))
        run("Check frozen owner IPC without consent or network",py,"-B","-m","OrbitDesk.qa.owner_probe",
            src/"outputs"/f"OrbitDesk-{version}-win64"/"engine"/"OrbitWorker.exe")
        # pack.py stages notices and runs the full audit before packing.
        run("Create and verify installer",*opts,src/"OrbitDesk/installer.ps1")
        run("Audit packaged modules",py,"-B","-m","OrbitDesk.qa.payload")
        setup=src/"outputs"/f"OrbitDesk-Setup-{version}-x64.exe"
        run("Verify upgrade, retained backup and integrity checks",setup,"--verify-update")
        harness=stage/"upgrade.exe"
        compiler=Path(env["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        run("Compile the isolated upgrade test",compiler,"/nologo","/platform:x64","/target:exe",
            "/r:System.IO.Compression.dll","/r:System.IO.Compression.FileSystem.dll",
            "/out:"+str(harness),src/"OrbitDesk/qa/TestUpgrade.cs")
        run("Interrupt each installer phase and check cleanup",harness,setup,
            src/"outputs"/f"OrbitDesk-{version}-win64.zip")
        save_packages(src,version,args.with_phone)


if __name__=="__main__":main()
