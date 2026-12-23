"""Build a multi-skin watch app from immutable v8 code and validated frame packs.

No provisioning files, private signing material or other apps are copied.
"""
import os
import json
from pathlib import Path
import shutil
import sys
import subprocess
import tempfile
import zipfile
from hashlib import sha256
from faces import facepacks

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
ORIGINAL=BASE/"work"/"vela-diag"
BUILD=HERE/".build"
WATCH=HERE/"watch"
PALETTE=("orbit-v8","amber-cat","tidal-byte")


def render(target,library=None,choices=PALETTE):
    target.mkdir(exist_ok=True)
    for name in ("tests","tools","src/common","src/pages/Face"):
        (target/name).mkdir(parents=True,exist_ok=True)
    for path in ["tools/build.cjs","src/app.ux","src/common/icon.png","package-lock.json"]:
        shutil.copyfile(ORIGINAL/path,target/path)
    for path in ("src/manifest.json","package.json"):
        data=json.loads((ORIGINAL/path).read_text("utf8"))
        if path.startswith("src"):
            data.update(versionName="0.1.8",versionCode=9)
        else:
            data.update(version="0.1.8")
            data["scripts"].pop("assets",None)
        (target/path).write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n","utf8")
    slot=("frames","theme1","theme2")
    lib=facepacks.Library(library)
    for idx,name in enumerate(choices):
        dest=target/"src"/"common"/slot[idx]
        if dest.exists():
            assert not dest.is_symlink() and not dest.is_junction()
            for f in dest.iterdir():
                if not f.is_file() or f.suffix!=".png":raise ValueError("unexpected asset")
        # Export to a fresh private staging area. Only the validated pictures
        # are ever used by the SDK; a pack never supplies code or scripts.
        with tempfile.TemporaryDirectory(dir=BUILD) as temp:
            files=Path(temp)/"frames"
            lib.export(name,files)
            if len(list(files.glob("*.png")))!=48:raise ValueError("expected 48 frames per skin")
            dest.mkdir(exist_ok=True)
            for f in files.glob("*.png"):shutil.copyfile(f,dest/f.name)
    seq=(ORIGINAL/"src/common/sequence.js").read_text("utf8")
    seq=seq.replace("framePath(index, frame)","framePath(index, frame, skin)").replace(
        "return '/common/frames/' +", "const base = skin === 1 ? 'theme1' : skin === 2 ? 'theme2' : 'frames'\n  return '/common/' + base + '/' +")
    seq+="""
export function skinIndex(data) {
  for(let i=0;i<5;i++) {
    if(typeof data==='string') {
      if(data.length>256)return -1
      try {data=JSON.parse(data)} catch (e) {return -1}
    } else if(data && typeof data==='object') {
      if(data.orbit==='ack')return -1
      if(data.skin===0 || data.skin===1 || data.skin===2)return data.skin
      data=data.data
    } else return -1
  }
  return -1
}
"""
    (target/"src/common/sequence.js").write_text(seq,"utf8")
    path="src/pages/Face/index.ux"
    source=(ORIGINAL/path).read_text("utf8")
    transitions=[
       ("stateIndex, framePath }","stateIndex, framePath, skinIndex }"),
       ("let mode = 0","let mode = 0\nlet skin = 0"),
       ("v:8, seq:","v:9, skin:skin, seq:"),
       ("      view.change(next)\n      ack('state')","""      const pack = skinIndex(event)
      if (pack >= 0 && pack !== skin) {
        skin = pack
        frame = 0
        if (next === mode) view.drawFrame()
      }
      view.change(next)
      ack('state')"""),
       ("framePath(mode, frame)","framePath(mode, frame, skin)")]
    for old,new in transitions:
        assert source.count(old)==1,old
        source=source.replace(old,new)
    (target/path).write_text(source,"utf8")
    test=(ORIGINAL/"tests/check.cjs").read_text("utf8")
    test=test.replace("manifest.versionCode,8","manifest.versionCode,9").replace("messages[0].v,8","messages[0].v,9")
    test=test.replace("const firstHandler = socket.onmessage","""const firstHandler = socket.onmessage""")
    test+=r"""
view.onShow()
for(const skin of [1,2,0]) {
  socket.onmessage({data:JSON.stringify({state:'thinking',skin})})
  assert.equal(view.picture,framePath(1,0,skin))
  assert.equal(messages.at(-1).skin,skin)
  for(let j=0;j<6;j++)for(let f=0;f<8;f++){
    const pic=PNG.sync.read(fs.readFileSync('src'+framePath(j,f,skin)))
    assert.equal(pic.width,192)
    assert.equal(pic.height,490)
  }
}
for(const bad of [true,'1',-1,8,'../test']) {
  socket.onmessage({data:{state:'idle',skin:bad}})
  assert.equal(messages.at(-1).skin,0)
}
console.log('PASS 144 frames, 3 skins and invalid selection')
"""
    (target/"tests/check.cjs").write_text(test,"utf8")


if __name__=="__main__":
    BUILD.mkdir(exist_ok=True)
    render(WATCH)
    env=dict(os.environ,NODE_PATH=str(BASE/"work"/"vela"/"node_modules"))
    for cmd in ("tests/check.cjs","tools/build.cjs"):
        subprocess.run(["node",cmd],cwd=WATCH,env=env,check=True)
    rpk=WATCH/"dist"/"com.local.orbitpet.debug.0.1.8.rpk"
    with zipfile.ZipFile(rpk) as z:
        assert z.testzip() is None and len([n for n in z.namelist() if n.endswith(".png")])>=144
        for name in ("manifest.json","manifest-watch.json"):
            m=json.loads(z.read(name))
            assert m["package"]=="com.local.orbitpet" and m["versionCode"]==9
    print(rpk.name,rpk.stat().st_size,sha256(rpk.read_bytes()).hexdigest())
