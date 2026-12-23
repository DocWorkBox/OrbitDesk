"""Create OrbitDesk's original animations or export pinned stock PNGs.
The Windows build only needs Python's standard library. Drawing from source
uses Node 22+ (zlib.crc32), without npm packages or image-processing tools.
"""
import argparse
from pathlib import Path
import subprocess
import tempfile
try:
    from . import facepacks as fp
except ImportError:
    import facepacks as fp


def export(root):
    root=Path(root)
    for index,(name,slot) in enumerate(fp.STOCK_SLOTS.items()):
        p=fp.Pack.parse(fp.read(fp.STOCK/(name+fp.SUFFIX)),stock=True)
        if p.meta["id"]!=name or not p.describe()["watch_ready"]:
            raise ValueError("invalid stock pack")
        dest=root/("frames" if not index else "theme"+str(index))
        dest.mkdir(exist_ok=True,parents=True)
        if dest.is_symlink() or dest.is_junction():raise ValueError("unexpected link")
        for filename,image in p.images.items():
            target=dest/Path(filename).name
            if target.is_symlink():raise ValueError("unexpected link")
            target.write_bytes(image)


def generate(out):
    out.mkdir(exist_ok=False,parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        raw=Path(tmp)/"stage"
        subprocess.run(["node",str(fp.HERE/"eye-motion.cjs"),str(raw)],check=True)
        all_art=[]
        for key in fp.STOCK_SLOTS:
            if key=="orbit-v8":pack=fp.Pack.parse(fp.read(fp.STOCK/(key+fp.SUFFIX)),True)
            else:pack=fp.bundle(raw/key)
            if pack.meta["id"]!=key or not pack.describe()["watch_ready"]:raise ValueError(key)
            blob=fp.encode(pack.meta,pack.images)
            fp.create(out/(key+fp.SUFFIX),blob)
            all_art.append(pack)
        fp.create(out/"画廊.html",fp.preview(*all_art))
        fp.create(out/"design-sheet.png",(raw/"new.png").read_bytes())
        fp.create(out/"refresh.png",(raw/"refresh.png").read_bytes())


if __name__=="__main__":
    args=argparse.ArgumentParser()
    group=args.add_mutually_exclusive_group(required=True)
    group.add_argument("--export",type=Path)
    group.add_argument("--draw",type=Path)
    options=args.parse_args()
    if options.export:export(options.export)
    else:generate(options.draw)
