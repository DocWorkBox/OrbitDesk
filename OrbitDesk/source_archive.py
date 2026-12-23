"""Source allowlist. Regenerable files, KB, credentials and app data stay out."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
if __package__:
    from .repro import write_member
    from .qa.payload import check_guides,check_source_copy
else:
    from repro import write_member
    from qa.payload import check_guides,check_source_copy

p=Path(__file__).resolve().parent.parent
paths=set()
def add(subdir,*patterns):
    for pattern in patterns:
        paths.update(f for f in (p/subdir).glob(pattern) if f.is_file())

add("OrbitDesk","*.lock","*.py","*.ps1","*.cs","*.md","guides/*.md","Worker.version","ui/*.js","ui/*.cjs","ui/*.html","ui/icons.svg","ui/*.css",
    "brand/orbit.png","brand/orbit-128.png","brand/OrbitDesk.ico","brand/OrbitIconWriter.cs","brand/encode.ps1","brand/README.md",
    "ui/three/three.core.min.js","ui/three/three.module.min.js","ui/three/GLTFLoader.js","ui/three/BufferGeometryUtils.js","ui/three/LICENSE.txt",
    "model3d/README.md","model3d/OrbitDesk.glb","model3d/studio.py","model3d/export_model.py","model3d/verify_model.py",
    "ui/flash-yellow.png","ui/space-silver.png","model/studio.cpp","model/render.ps1","model/README.md",
    "faces/*.py","faces/*.cjs","faces/*.md","faces/refresh.png","faces/preview.html","faces/画廊.html","faces/design-sheet.png","faces/builtins/*.orbitface",
    "band/*.py","band/*.md","band/*.lock","band/assets/orbitpet-v8.rpk","band/assets/orbitpet-v9.rpk","band/assets/orbitpet-v10.rpk","band/assets/orbitpet-v11.rpk","band/assets/orbitpet-v12.rpk","band/assets/orbitpet-v13.rpk","band/assets/orbitpet-v14.rpk","band/assets/orbitpet-v15.rpk","band/assets/orbitpet-v16.rpk","band/assets/orbitpet-v17.rpk","band/assets/orbitpet-v18.rpk","band/assets/OrbitPet-V1.rpk","band/upstream/*",
    "watchNext/*.py","watchNext/*.js","watchNext/*.cjs","watchNext/*.md",
    "watch10/*.py","watch10/*.js","watch10/*.cjs","watch10/*.md")
add("OrbitDesk/phone","*.py","*.xml","*.md","src/*.java","tests/*.java","tests/*.cjs","tools/*.java","res/drawable/*.xml")
add("OrbitDesk/qa","*.cs","*.py","*.js","*.cjs","*.ps1","*.md")
add("OrbitDesk/creator","*.py","*.md","*.cjs")
for subdir in ("OrbitDesk/watch","work/vela-diag"):
    add(subdir,"package*.json","src/**/*.ux","src/**/*.js","src/**/*.json","src/**/*.png",
        "tests/*.cjs","tools/*.cjs")
add("OrbitDesk/voice","*.py","*.md","notices/ONNXRuntime-1.28.2-LICENSE.txt","notices/ONNXRuntime-1.28.2-ThirdPartyNotices.txt")
add("work/ptt","DotCallMeter.cs","DockArrival.cs","DockWakeInput.cs","DockAccess.cs",
    "DockKeys.cs","DockInput.cs","DockReconnect.cs","DockTarget.cs","build_reconnect.ps1","build_wake.ps1","build_keys.ps1","build_meter.ps1",
    "webdot/*.cs","webdot/*.ps1","webdot/*.js","webdot/*.cjs","kws-model/*.onnx","kws-model/legacy-keywords.txt",
    "kws-model/hello-xiaomi.txt","kws-model/xiaomi-hello.txt","kws-model/tokens.txt","kws-model/LICENSE",
    "kws-model/VERIFY.md","kws-model/hanzi.json","kws-model/pypinyin-LICENSE.txt","kws-model/base.txt",
    "kws-bilingual/*.onnx","kws-bilingual/tokens.txt","kws-bilingual/phones.txt","kws-bilingual/CMU-LICENSE.txt","kws-bilingual/VERIFY.md")

def main():
    (p/"outputs").mkdir(exist_ok=True)
    path=p/"outputs"/"OrbitDesk-1.0.1-source.zip"
    names={f.relative_to(p).as_posix() for f in paths}
    check_source_copy(p,names)
    check_guides({name:(p/name).read_text("utf8") for name in names
                  if name.endswith(".md") and "/upstream/" not in name},names)
    checks={}
    with ZipFile(path,"w",ZIP_DEFLATED) as z:
        for f in sorted(paths):
            name=f.relative_to(p).as_posix()
            assert not f.is_symlink() and not any(t in name.lower() for t in (".local/","credentials",".pending",".grant","bandgrants","binding.status","standby-state","node_modules",".pem",".pfx"))
            blob=f.read_bytes()
            checks[name]=sha256(blob).hexdigest()
            write_member(z,name,blob)
        write_member(z,"SHA256SUMS.txt","".join(f"{h}  {n}\n" for n,h in checks.items()))
    with ZipFile(path) as z:
        assert not z.testzip() and all(sha256(z.read(n)).hexdigest()==h for n,h in checks.items())
    print("verified source files",len(checks),path.stat().st_size)


if __name__ == "__main__":
    main()
