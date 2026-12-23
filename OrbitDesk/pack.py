"""Produce a staged, content-checked payload without any user's data."""
from pathlib import Path
from hashlib import sha256
from importlib.metadata import distribution, PackageNotFoundError
import sys
import os
from zipfile import ZipFile,ZIP_DEFLATED
from shutil import copyfile
if __package__:
    from .qa.payload import audit, PUBLIC_CA
    from .repro import prepare_payload, write_member
else:
    from qa.payload import audit, PUBLIC_CA
    from repro import prepare_payload, write_member

repo=Path(__file__).resolve().parent
out=repo.parent/"outputs"
root=out/"OrbitDesk-1.0.1-win64"
notices=root/"notices"
notices.mkdir(exist_ok=True)
license_pdf=repo/".build"/"type"/"MiSans-License.pdf"
if sha256(license_pdf.read_bytes()).hexdigest()!="4a93a27cd2bd81b3b5ecfd0a853144a876fa26938a93a68443c67d74172fcb86":raise ValueError("MiSans agreement missing")
copyfile(license_pdf,notices/license_pdf.name)
for path in (repo/"band"/"upstream").glob("*"):
    if path.is_file():copyfile(path,notices/path.name)
for name in ("LICENSE","ThirdPartyNotices"):
    path=repo/"voice"/"notices"/f"ONNXRuntime-1.28.2-{name}.txt"
    copyfile(path,notices/path.name)
for name in ("LICENSE.txt","NOTICE.txt"):
    item=Path.home()/".nuget"/"packages"/"microsoft.web.webview2"/"1.0.3719.77"/name
    copyfile(item,notices/("WebView2-"+name))
copyfile(repo.parent/"work"/"ptt"/"kws-model"/"pypinyin-LICENSE.txt",notices/"pypinyin-LICENSE.txt")
copyfile(repo.parent/"work"/"ptt"/"kws-bilingual"/"CMU-LICENSE.txt",notices/"CMUdict.txt")
copyfile(Path(sys.base_prefix)/"LICENSE.txt",notices/"Python.txt")
for n in ("LICENSE","THIRD_PARTY_NOTICES"):
    copyfile(repo.parent/"mifit"/(n+".txt"),notices/("mifit-"+n+".txt"))
for lib in ("numpy","pywin32","PyInstaller","psutil","sherpa-onnx","PyYAML","charset_normalizer","sentencepiece","requests","certifi","idna","urllib3"):
    try:dist=distribution(lib)
    except PackageNotFoundError:continue
    for index,file in enumerate(dist.files or []):
        if file.name.lower() not in ("license","license.txt","license.md","copying","copying.txt","notice","notice.txt"):continue
        source=Path(dist.locate_file(file))
        if source.is_file():copyfile(source,notices/f"{lib}-{index}.txt")
icons=(repo/"ui"/"icons.svg").read_text("utf8")
mit=icons[icons.index("MIT License"):icons.index("-->")].strip()
if "Copyright (c) 2020 Microsoft Corporation" not in mit or not mit.endswith("SOFTWARE."):
    raise ValueError("Fluent System Icons license is incomplete")
(notices/"Fluent-System-Icons.txt").write_text(mit+"\n",encoding="utf8",newline="\n")
for src,name in [(repo/"guides"/"Start.md","说明.md"),(repo/"faces"/"PROMPT.md","表情创作提示词.md"),
                 (repo/"guides"/"Connection.md","手环直连说明.md"),(repo/"guides"/"Restore.md","电脑绑定与恢复.md")]:
    copyfile(src,root/name)
if os.environ.get("ORBIT_REPRO_BUILD") == "1":
    prepare_payload(root)
print("Package checks",audit(root))
manifest=root/"OrbitDesk.package"
files=[]
for f in sorted(root.rglob("*")):
    if not f.is_file() or f==manifest:continue
    path=f.relative_to(root).as_posix()
    if f.is_symlink() or path!=PUBLIC_CA and any(k in path.lower() for k in
           ("credentials","mimi.v1","choice.v2","choice.v3","dock.json",".grant",".pending","bandgrants","mimivoice.exe","mimisetup.exe","session.json","settings.json","authkey","setup.status","binding.status",
            ".pcm",".wav","standby-state",".pem",".pfx","cookies","webview2/user","webview/")):
        raise ValueError("User data or keys cannot be included")
    files.append((path,f))
manifest.write_text("OrbitDesk-Windows-x64\n"+"".join(
    sha256(f.read_bytes()).hexdigest()+"  "+path+"\n" for path,f in files),encoding="utf8")
files.append((manifest.name,manifest))
dest=out/"OrbitDesk-1.0.1-win64.zip"
with ZipFile(dest,"w",compression=ZIP_DEFLATED,compresslevel=6) as writer:
    for name,f in files:write_member(writer,name,f.read_bytes())
with ZipFile(dest) as reader:
    assert reader.testzip() is None
    assert len(reader.namelist())==len(files)
    for name,f in files:assert reader.read(name)==f.read_bytes()
print("Validated ZIP",len(files),dest.stat().st_size)
