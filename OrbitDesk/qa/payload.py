"""Release-time checks only. Reads our staged package, without running helpers."""
from pathlib import Path
from hashlib import sha256
import posixpath
import re

VOICE=frozenset({"OrbitDesk.voice",*("OrbitDesk.voice."+s for s in ("audio","kws","locks","station","web"))})
MUST={"DockWakeInput.exe":("--wake-frames","IInputFrames","DockTarget","--check-access","DockAccess","CheckAccess","GetDefaultAsync"),
      "DockKeys.exe":("--desk-key","--desk-return","--key-tone","START_PLAY","DockTarget"),
      "DotCallActivity.exe":("--watch","--wake-pid","DockTarget","--await-dock","RegisterEndpointNotificationCallback","DockArrival","ports_verified"),
      "DockReconnect.exe":("--list","--connect","DockTarget"),
      "webdot/WebMeter.exe":("--watch","ParentStopSignal","DockTarget","dock_zero"),
      "webdot/DotVoice.exe":("--verify-standby","--station","DotMediaGate","DockTarget","RELEASED","PARKED","CAPTURE_STATE","LOCAL_HOLD","LOCAL_RESUME","HandBack","RETURNED","RENEWED","RenewIdle","挂断当前 Dot 通话","星眸桌搭 · Dot 通话"),
      "webdot/DotSetup.exe":("--check-binding","--setup","DockTarget","返回 Dots","绑定 Dot","Dot 昵称")}
FORBID={"DockWakeInput.exe":("IAudioRenderClient","System.Speech","CaptureRequest","Smile","RecordBound",
                            "GetDefaultAudioEndpoint","System.Net.WebClient","RequestAccessAsync","SetStateAsync"),
        "DockKeys.exe":("TryPauseAsync","TryPlayAsync","--check-pair","--check-toggle",
                        "--arm","--standby","--toggle","--status"),
        "DotCallActivity.exe":("--routes",)}
EXECUTABLES=frozenset({"OrbitDesk.exe","engine/OrbitWorker.exe",*("engine/_internal/"+n for n in MUST)})
PRIVATE=("credentials","mimi.","mimivoice.exe","mimisetup.exe","choice.v2","choice.v3","dock.json",
         ".grant",".pending","bandgrants","session.json","settings.json","authkey","setup.status","binding.status",
         ".pcm",".wav","standby-state",".pem",".pfx","cookies","webview2/user","webview/","astrobox","release-channel.json")


def check_modules(names):
    names=set(names)
    if not VOICE<=names:raise ValueError("Incomplete voice runtime")
    if not {"OrbitDesk.dock_history","OrbitDesk.winlog"}<=names:raise ValueError("Missing desk audio history")
    if any(p.startswith("mimi_") or p in ("ptt","astrobox")
           for name in names for p in name.lower().split(".")):
        raise ValueError("Unexpected bridge code in executable")
    return len(names)


PUBLIC_CA = "engine/_internal/certifi/cacert.pem"
PUBLIC_CA_HASH = "bb92c6ac31c92f4f553bffd6bf093db02c858c23e111b0b4df9bafa3fdbe00d1"


def check_files(names):
    names=set(names)
    if {n for n in names if n.lower().endswith(".exe")}!=EXECUTABLES:
        raise ValueError("Unexpected executable set")
    for name in names:
        if name == PUBLIC_CA:
            continue
        if any(k in name.lower() for k in PRIVATE):
            raise ValueError("Private or legacy path in payload")


def check_helper(name,blob):
    def present(value):
        return value.encode("utf-8") in blob or value.encode("utf-16-le") in blob
    if not all(present(x) for x in MUST[name]) or any(present(x) for x in FORBID.get(name,())):
        raise ValueError("Stale or incomplete helper: "+name)


# Only static interface copy. Never apply these tests to a user's chosen
# nickname or to the private legacy binding format used during upgrades.
PUBLIC_FILES={
    "OrbitDesk/OwnerWindow.cs",
    "OrbitDesk/ui/index.html","OrbitDesk/ui/app.js",
    "OrbitDesk/phone/src/MainActivity.java","OrbitDesk/phone/src/RelayService.java",
    "work/ptt/webdot/Setup.cs","work/ptt/webdot/BindingHeader.cs",
    "work/ptt/webdot/CallPanel.cs","work/ptt/webdot/Voice.cs",
}
COPY={
    "index.html":("绑定 Dot","Dot 通话","Dot 昵称"),
    "app.js":("检查 Dot 绑定","Dot 通话"),
    "BindingHeader.cs":("绑定 Dot","返回 Dots","Dot 昵称"),
    "Voice.cs":("挂断当前 Dot 通话",),
    "CallPanel.cs":("Dot 通话",),
}


def check_copy(files):
    import unicodedata
    for name,body in files.items():
        text=unicodedata.normalize("NFKC",body)
        if re.search(r"mimi|咪咪|米米|小咪|(?<![0-9])8352(?![0-9])",text,re.IGNORECASE):
            raise ValueError("Personal label in public interface: "+name)
        for word in COPY.get(Path(name).name,()):
            if not re.search(re.escape(word)+r"(?![a-zA-Z])",text):
                raise ValueError("Missing Dot label in "+name+": "+word)


def check_source_copy(root,names):
    if not PUBLIC_FILES.issubset(set(names)):raise ValueError("Incomplete public interface")
    check_copy({n:(root/n).read_text("utf-8-sig") for n in PUBLIC_FILES})


def check_guides(docs,names):
    """Public guides are self-contained in their own archive. Skip external sites."""
    for name,body in docs.items():
        if re.search(r"mimi|咪咪|米米|小咪",body,re.IGNORECASE):
            raise ValueError("Unexpected personal name in a generic guide: "+name)
        for url in re.findall(r"\]\(([^)]+)\)",body):
            if url.startswith(("https://","http://","#")):continue
            target=posixpath.normpath(posixpath.join(posixpath.dirname(name),url.split("#",1)[0]))
            if target not in names or target.startswith(("../","/")):
                raise ValueError("Unresolved guide link: "+name+" -> "+target)


# DLL in the locked sherpa-onnx-core Windows wheel. Notices from Microsoft
# https://github.com/microsoft/onnxruntime/tree/v1.28.2 (release 33ca962).
ORT_DLL="engine/_internal/sherpa_onnx/lib/onnxruntime.dll"
ORT_HASHES={
    ORT_DLL:"7f66f939a881baf4f46a2216496798edf4a1429878b646d12674aa62f27d8a25",
    "notices/ONNXRuntime-1.28.2-LICENSE.txt":"2f07c72751aed99790b8a4869cf2311df85a860b22ded05fa22803587a48922c",
    "notices/ONNXRuntime-1.28.2-ThirdPartyNotices.txt":"0e07b95f3a8d6230037707c5c4a2b554d12c4cb67369669ac255635528ffcee2",
}


def ort_hash(name,content):
    return sha256(content if name==ORT_DLL else content.replace(b"\r\n",b"\n")).hexdigest()


def check_ort(digests):
    if digests!=ORT_HASHES:raise ValueError("Missing or changed ONNX Runtime component or notices")


SHARE_HASHES={
    "zxing.dll":"52f00a43f9574a411009899a6236f3efb5b597fbae0f3163dfec9cbb0c1f4d38",
    "notices/ZXing.Net-0.16.11-LICENSE.txt":"c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4",
    "notices/ZXing.Net-0.16.11-CREDITS.txt":"e09f6ccc373781637432dcd9c7fd9cf323c5cf0ef539d016e15cb994958a41a4",
}


def check_share(root):
    for n,digest in SHARE_HASHES.items():
        f=root/n
        if f.is_symlink() or not f.is_file():raise ValueError("Missing QR dependency")
        data=f.read_bytes()
        if n.endswith(".txt"):data=data.replace(b"\r\n",b"\n")
        if sha256(data).hexdigest()!=digest:raise ValueError("Modified QR dependency")


def audit(root):
    from PyInstaller.archive.readers import CArchiveReader
    root=Path(root)
    ca=root/PUBLIC_CA
    if not ca.is_file() or ca.is_symlink() or sha256(ca.read_bytes()).hexdigest()!=PUBLIC_CA_HASH:
        raise ValueError("Unexpected or missing public CA bundle")
    walker=root.rglob("*")
    names=set()
    for f in walker:
        if f.is_symlink() or f.is_junction():raise ValueError("Payload link")
        if f.is_file():names.add(f.relative_to(root).as_posix())
    check_files(names)
    check_share(root)
    required={"notices/MiSans-License.pdf","notices/Fluent-System-Icons.txt",
              "ui/studio.js","ui/three/three.core.min.js","ui/three/three.module.min.js","ui/three/GLTFLoader.js",
              "ui/three/BufferGeometryUtils.js","ui/three/LICENSE.txt",
              "engine/_internal/OrbitDesk/band/assets/OrbitPet-V1.rpk",
              "notices/CMUdict.txt","engine/_internal/kws-bilingual/phones.txt",
              "engine/_internal/kws-bilingual/tokens.txt","engine/_internal/kws-bilingual/CMU-LICENSE.txt",
              "说明.md","手环直连说明.md","电脑绑定与恢复.md","表情创作提示词.md"}
    if not required<=names:raise ValueError("Missing retail files")
    for entry in ("说明.md","手环直连说明.md","电脑绑定与恢复.md","表情创作提示词.md","ui/index.html"):
        if re.search(r"(?i)\bv1[0-9]\b|0\.27\.[01]|开发测试|未附带字库|仅供开发|试验版",(root/entry).read_text("utf8")):
            raise ValueError("Pre-release labels: "+entry)
    check_copy({s:(root/s).read_text("utf-8-sig") for s in ("ui/index.html","ui/app.js")})
    check_ort({n:ort_hash(n,(root/n).read_bytes()) for n in ORT_HASHES if n in names})
    check_guides({name:(root/name).read_text("utf8") for name in names
                  if name.endswith(".md") and not name.startswith("notices/")},names)
    app=CArchiveReader(str(root/"engine/OrbitWorker.exe"))
    toc=app.open_embedded_archive("PYZ.pyz").toc
    if not {"OrbitDesk.releases","OrbitDesk.band.owner","OrbitDesk.band.owner_login","mifit.auth.qr","mifit.transport","requests"} <= set(toc):
        raise ValueError("Missing device owner login")
    if any(n.startswith(("mcp.", "mifit.mcp","mifit.cli","mifit.client")) for n in toc):
        raise ValueError("Unexpected service in owner login")
    if "OrbitDesk.publish_update" in toc or not {"OrbitDesk.desktop_update","OrbitDesk.update_feed",
        "OrbitDesk.delta","OrbitDesk.update_idle"}<=set(toc):
        raise ValueError("Invalid desktop update components")
    modules=check_modules(toc)
    for name in MUST:check_helper(name,(root/"engine/_internal"/name).read_bytes())
    return {"modules":modules,"voice_modules":len(VOICE),"helpers":len(MUST),"files":len(names)}


if __name__=="__main__":
    from OrbitDesk import VERSION
    print(audit(Path(__file__).resolve().parents[2]/"outputs"/f"OrbitDesk-{VERSION}-win64"))
