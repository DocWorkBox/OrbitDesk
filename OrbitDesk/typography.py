"""Verify unmodified Xiaomi fonts for embedding. Never install fonts in Windows.
Only --prepare may contact the official Xiaomi download service. Project source
contains this recipe and the digest list, not a redistributable font archive.
"""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
import sys

ROOT=Path(__file__).resolve().parent
CACHE=ROOT/'.build'/'wheelhouse-312'
ORIGIN="https://hyperos.mi.com/font-download/"
PDF='MiSans字体知识产权许可协议.pdf'
TOS="MiSans-License.pdf"
PINS={
    TOS:"4a93a27cd2bd81b3b5ecfd0a853144a876fa26938a93a68443c67d74172fcb86",
    "MiSans-Regular.ttf":"9c120f0a849bc0aa5048daae2a3c0f6eecd828b5b33fce682a9622833f5feea6",
    "MiSansVF.ttf":"0ddef90648998900175cfdca9a6f087a2544c182f130b0ad4f7e94a03a115e79",
}
ARCHIVE="b6aa1fc827035922612df8edf36e5609bca1c5441e25cd57572204569b7b81d9"

def safe(folder):
    folder.mkdir(exist_ok=True,parents=True)
    if folder.resolve()!=folder or folder.is_junction() or folder.is_symlink():
        raise ValueError("Indirect font directory")

def verify(data,pin):
    if sha256(data).hexdigest()!=pin:
        raise ValueError("Xiaomi distribution changed. Review license and hashes before upgrading.")
    return data

def save(folder,name,data):
    verify(data,PINS[name])
    path=folder/name
    if path.is_symlink() or path.resolve()!=path:raise ValueError("Indirect font resource")
    if path.exists():verify(path.read_bytes(),PINS[name])
    else:
        with path.open('xb') as f:f.write(data)

def prepare(cache, source=None):
    safe(cache)
    def read(name,limit):
        if source:
            return (source/name).read_bytes()
        from urllib.parse import quote
        from urllib.request import urlopen
        with urlopen(ORIGIN+quote(name),timeout=90) as response:
            if not response.geturl().startswith(ORIGIN):raise ValueError("Unexpected font source")
            return response.read(limit+1)
    if not (cache/TOS).exists():save(cache,TOS,read(PDF,200000))
    if not all((cache/name).is_file() for name in PINS):
        source_zip=verify(read("MiSans.zip",240000000),ARCHIVE)
        with ZipFile(BytesIO(source_zip)) as z:
            for name in PINS:
                if name==TOS:continue
                info,=[i for i in z.infolist() if i.filename.startswith("MiSans/") and i.filename.endswith("/"+name)]
                if info.file_size>22000000:raise ValueError(name)
                save(cache,name,z.read(info))
    check(cache)

def check(cache):
    for name,pin in PINS.items():
        p=cache/name
        if not p.is_file() or p.is_symlink() or p.resolve()!=p or p.stat().st_size>22000000:
            raise ValueError('Missing original MiSans resource. See BUILD.md before running --prepare.')
        verify(p.read_bytes(),pin)

def stage(cache,repo):
    check(cache)
    out=repo/'.build'/'type'
    safe(out)
    for name in PINS:save(out,name,(cache/name).read_bytes())
    with ZipFile(repo/'band'/'assets'/'OrbitPet-V1.rpk') as z:
        for mood in ('idle','thinking','working','done','interrupted'):
            frame=z.read('common/frames/'+mood+'-0.png')
            dst=out/(mood+'.png')
            if dst.is_symlink() or dst.resolve()!=dst:raise ValueError("Indirect frame")
            if dst.exists():
                if dst.read_bytes()!=frame:raise ValueError("Stale setup image")
            else:
                with dst.open("xb") as f:f.write(frame)

if __name__=='__main__':
    args=sys.argv[1:]
    if args==['--prepare']:prepare(CACHE)
    elif len(args)==2 and args[0]=='--import-dir':prepare(CACHE,Path(args[1]).resolve(strict=True))
    elif args:raise SystemExit("Use --prepare, --import-dir DIRECTORY or no arguments to verify local files.")
    stage(CACHE,ROOT)
    print("MiSans original files and agreement verified. No changes to system fonts.")
