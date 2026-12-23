"""Pinned, local-only Android development dependencies. No system installation."""
from pathlib import Path
import hashlib
import io
import os
import shutil
import subprocess
import sys
import urllib.request
from zipfile import ZipFile

SRC=Path(__file__).resolve().parent
BASE=SRC.parent.parent
LAB=SRC.parent/".build"/"android-ref"
JDK=LAB/"jdk-17.0.21.1+2"
DEMO=LAB.parent/"vela-interop-sdk-reference.zip"
G="https://dl.google.com/dl/android/maven2/com/android/tools/"
FILES={
    LAB/"aapt2.jar":("9406af8e4742da01e4ce65773e23bda40ed5f599917b38cacc261c9ba0952331",
        G+"build/aapt2/8.7.3-12006047/aapt2-8.7.3-12006047-windows.jar"),
    LAB/"r8.jar":("58366f77067207c39a17d469de7b05701d2877212a9c55201bcb0af43e59e903",
        G+"r8/8.7.18/r8-8.7.18.jar"),
    LAB/"apksig.jar":("c070ed1394629d74641aa0906f60b2ffa1ee77e6366a1f93437f59717b1aeb89",
        G+"build/apksig/8.7.3/apksig-8.7.3.jar"),
    LAB/"android-all.jar":("6be2218c6a53fe3c57bc22ebdc723edcb7270a8a6f187545708aa5c0ed813977",
        "https://repo.maven.apache.org/maven2/org/robolectric/android-all/14-robolectric-10818077/android-all-14-robolectric-10818077.jar"),
    LAB/"temurin17.zip":("eafba0944f777abdc74d5aad16049c9b5a1275b6ce99e2939ba9f7f3e6f08c87",
        "https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.21.1%2B2/OpenJDK17U-jdk_x64_windows_hotspot_17.0.21.1_2.zip"),
    DEMO:("8e3d74eebda558e2bef45e32f0965c5b77ef939a06cdc55136929f9427a95ca7",
        "https://cdn.cnbj3-fusion.fds.api.mi-img.com/quickapp-vela/interconnect_dev_test_demo.zip"),
}
AAR="9c40fd1c5409bb948523d503af71e2978ae522c35636afe7d64f474c0f6bc195"


def sha(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source,"sha256").hexdigest()


def copy_verified(path,content):
    if not path.resolve().is_relative_to(LAB.resolve()) or path.is_symlink():
        raise ValueError("Unexpected file path")
    if path.is_file() and path.stat().st_size==len(content) and sha(path)==hashlib.sha256(content).hexdigest():return
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(content)


def prepare(fetch=False):
    LAB.mkdir(parents=True,exist_ok=True)
    if LAB.is_junction() or LAB.is_symlink():raise ValueError("Invalid lab area")
    for path,(expected,url) in FILES.items():
        if fetch and not path.exists():
            tmp=path.with_suffix(".download")
            with urllib.request.urlopen(url,timeout=150) as r,tmp.open("xb") as target:
                if not r.geturl().startswith("https://"):raise ValueError("HTTPS required")
                shutil.copyfileobj(r,target,1024*1024)
            if sha(tmp)!=expected:raise ValueError("Changed dependency: "+path.name)
            tmp.rename(path)
        if not path.exists():raise FileNotFoundError("Missing "+path.name+". Use toolchain.py --fetch after reviewing the listed sources.")
        if path.is_symlink() or sha(path)!=expected:raise ValueError("Unverified file: "+path.name)
    with ZipFile(LAB/"temurin17.zip") as jdk:
        for item in jdk.infolist():
            if item.is_dir():continue
            if not item.filename.startswith(JDK.name+"/"):raise ValueError("JDK layout")
            copy_verified(LAB/item.filename,jdk.read(item))
    with ZipFile(LAB/"aapt2.jar") as jar:
        copy_verified(LAB/"aapt2.exe",jar.read("aapt2.exe"))
    with ZipFile(DEMO) as z:
        data=z.read("interconnect_dev_test_demo/libs/xms-wearable-lib_1.4_release.aar")
        if hashlib.sha256(data).hexdigest()!=AAR:raise ValueError("Wearable SDK changed")
        with ZipFile(io.BytesIO(data)) as aar:
            copy_verified(LAB/"wearable.jar",aar.read("classes.jar"))


def run(*args,cwd=LAB,timeout=120,capture=False):
    cmd=[str(a) for a in args]
    if cmd[0] in ("java","javap","javac","jar"):cmd[0]=str(JDK/"bin"/(cmd[0]+".exe"))
    env=os.environ.copy()
    for key in ("JDK_JAVA_OPTIONS","JAVA_TOOL_OPTIONS","_JAVA_OPTIONS","CLASSPATH"):env.pop(key,None)
    env.update(JAVA_HOME=str(JDK),TEMP=str(LAB),TMP=str(LAB))
    return subprocess.run(cmd,check=True,timeout=timeout,cwd=cwd,env=env,
        stdin=subprocess.DEVNULL,capture_output=capture,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))


if __name__=="__main__":
    if sys.argv[1:] not in ([],["--fetch"]):raise SystemExit("usage: toolchain.py [--fetch]")
    prepare("--fetch" in sys.argv)
    run("java","-version")
    run(LAB/"aapt2.exe","version")
    run("java","-cp","r8.jar","com.android.tools.r8.D8","--version")
