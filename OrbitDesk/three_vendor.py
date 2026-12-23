"""Lay out pinned Three.js sources. No package scripts or network access."""
import hashlib, tarfile, sys
from pathlib import Path
PIN="492c32ad1815b8ff261d398e0641e97df1f85fbc78cbc0a2d77bcf45de6e5cb0"
SOURCES={
    "build/three.core.min.js":"three.core.min.js",
    "build/three.module.min.js":"three.module.min.js",
    "examples/jsm/utils/BufferGeometryUtils.js":"BufferGeometryUtils.js",
    "examples/jsm/loaders/GLTFLoader.js":"GLTFLoader.js",
    "LICENSE":"LICENSE.txt",
}


def install(archive,folder):
    if hashlib.sha256(archive.read_bytes()).hexdigest()!=PIN:raise ValueError("three@0.181.2 SHA256")
    folder.mkdir(parents=True,exist_ok=True)
    with tarfile.open(archive,"r:gz") as source:
        for key,out in SOURCES.items():
            text=source.extractfile("package/"+key).read()
            if key.startswith("examples/"):
                # Relative module imports avoid a CDN, import map or permissive CSP.
                text=text.replace(b"from 'three';",b"from './three.module.min.js';")
                text=text.replace(b"from '../utils/BufferGeometryUtils.js';",b"from './BufferGeometryUtils.js';")
            target=folder/out
            if target.is_symlink():raise ValueError("symlink")
            if not target.exists():
                with target.open("xb") as handle:handle.write(text)
            if target.read_bytes()!=text:raise ValueError("local edits to "+out)
            print(hashlib.sha256(text).hexdigest(),out)


if __name__=="__main__":
    install(Path(sys.argv[1]),Path(__file__).resolve().parent/"ui"/"three")
