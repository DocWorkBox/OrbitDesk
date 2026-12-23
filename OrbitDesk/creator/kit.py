"""Build the standalone sample, validator, self-contained viewer and creator ZIP."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from . import sprout
from ..faces import facepacks as fp

HERE=Path(__file__).resolve().parent
FILES=("README.md","PROMPT.md","facepacks.py","preview.html","sprout.py","eye-motion.cjs","example.cjs",
       "peach-pulse.orbitface","preview-peach.html","sample/pack.json",
       *("sample/"+k for k in fp.FILES))


def create(out,pack):
    out.mkdir(exist_ok=False)
    for base,members in ((HERE,("sprout.py","README.md","example.cjs")),(fp.HERE,("facepacks.py","preview.html","PROMPT.md","eye-motion.cjs"))):
        for name in members:(out/name).write_bytes((base/name).read_bytes())
    sprout.write_source(out/"sample",pack)
    blob=fp.encode(pack.meta,pack.images)
    if not pack.describe()["watch_ready"] or fp.bundle(out/"sample").images!=pack.images:
        raise fp.Invalid("Unexpected template frames")
    (out/"peach-pulse.orbitface").write_bytes(blob)
    (out/"preview-peach.html").write_bytes(fp.preview(pack))


def archive(root):
    found=set()
    for item in root.rglob("*"):
        if item.is_symlink() or item.is_junction():raise ValueError("no links")
        if item.is_file():found.add(item.relative_to(root).as_posix())
    if found!=set(FILES):raise ValueError("unexpected files in starter kit")
    dst=BytesIO()
    with ZipFile(dst,"w",allowZip64=False) as z:
        digests=[]
        for rel in FILES:
            data=(root/rel).read_bytes()
            z.writestr(ZipInfo(rel),data,compress_type=ZIP_DEFLATED,compresslevel=9)
            digests.append(sha256(data).hexdigest()+"  "+rel)
        z.writestr(ZipInfo("SHA256SUMS.txt"),("\n".join(digests)+"\n").encode("ascii"))
    return dst.getvalue()


def deliver(destination):
    p=sprout.pack()
    with tempfile.TemporaryDirectory() as temp:
        root=Path(temp)/"sample-kit"
        create(root,p)
        pieces={"OrbitDesk-FaceKit-1.4.zip":archive(root),
                "peach-pulse.orbitface":(root/"peach-pulse.orbitface").read_bytes(),
                "桃心脉冲-表情预览.html":(root/"preview-peach.html").read_bytes(),
                "桃心脉冲-六种状态.png":sprout.render("--sheet")}
    for name,data in pieces.items():
        path=destination/name
        if path.exists() and path.read_bytes()!=data:
            raise FileExistsError("choose a new version or directory")
    for name,data in pieces.items():
        path=destination/name
        if not path.exists():fp.create(path,data)
        print(sha256(data).hexdigest(),name,len(data))
    return p.describe()


if __name__=="__main__":
    print(deliver(HERE.parents[1]/"outputs"))
