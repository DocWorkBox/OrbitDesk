"""Generate a fresh eye-only design. Python 3.12 and Node 22, no npm install."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

if __package__:
    from ..faces import facepacks as fp
else:
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import facepacks as fp

IDENT="peach-pulse"
TITLE="桃心脉冲"
AUTHOR="OrbitDesk"


def render(*args):
    return subprocess.run(["node",str(Path(__file__).with_name("example.cjs")),*args],
                          stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,check=True,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)).stdout


def draw(state,frame):
    """Optional test adapter returning the landscape pixels before export."""
    if state not in fp.STATES or type(frame) is not int or not 0<=frame<8:
        raise ValueError("invalid frame")
    from PIL import Image
    return Image.frombytes("RGB",(490,192),render("--upright",state,str(frame)))


def pack():
    with TemporaryDirectory(prefix="desk-example-") as work:
        root=Path(work)
        render(str(root/"frames"))
        images={name:(root/name).read_bytes() for name in fp.FILES}
    return fp.Pack.parse(fp.encode(dict(id=IDENT,name=TITLE,author=AUTHOR,schema=fp.SCHEMA),images))


def write_source(output,source):
    root=Path(output)
    root.mkdir(exist_ok=False)
    (root/"frames").mkdir()
    (root/"pack.json").write_bytes(json.dumps(source.meta,ensure_ascii=False,indent=2).encode())
    for name,blob in source.images.items():
        (root/name).write_bytes(blob)


if __name__=="__main__":
    if len(sys.argv)!=2:raise SystemExit("Usage: python sprout.py NEW_DIRECTORY")
    built=pack()
    write_source(sys.argv[1],built)
    print(json.dumps(built.describe(),ensure_ascii=True))
