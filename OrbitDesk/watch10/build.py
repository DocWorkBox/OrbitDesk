"""Build a separate v10 candidate from the pinned v9 source. No radio or user paths."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
V9=BASE/"watch"


def edit(code,before,after):
    if code.count(before)!=1:raise ValueError("unexpected v9 source: "+before[:45])
    return code.replace(before,after)


def view(code):
    code=edit(code,'onlongpress="leave"','onlongpress="leave" onerror="imageFailed"')
    code=edit(code,"import brightness from '@system.brightness'", """import brightness from '@system.brightness'
import file from '@system.file'
import { createReceiver } from '../../common/theme'""")
    code=edit(code,'let skin = 0',"""let skin = 0
let safeSkin = 0
let owner = null
const receiver = createReceiver(typeof file === 'undefined' ? null : file, function(){return Date.now()},
  function(data) {
    if (!visible || !connection || !owner) return
    try {connection.send({data:data, success:function(){}, fail:function(){}})} catch (err) {}
  },
  function() {
    if (!visible || !connection || !owner) return
    if (skin >= 0 && skin <= 2) safeSkin = skin
    skin = 3
    frame = 0
    owner.drawFrame()
    ack('state')
  })""")
    code=edit(code,'// No personal data and no flash writes. phase identifies a distinct onShow.',
              '// Telemetry is memory-only. Only a separately requested custom pack can write PNGs to cache.')
    code=edit(code,'v:9, skin:skin','v:10, skin:skin, assets:receiver.supported() ? 1 : 0')
    code=edit(code,'if (lightCode !== null)',"if (skin === 3) data.pack = receiver.active()\n  if (lightCode !== null)")
    code=edit(code,'function disconnect() {','function disconnect() {\n  owner = null\n  receiver.cancel()')
    code=edit(code,'connection = interconnect.instance()', 'connection = interconnect.instance()\n    owner = view')
    code=edit(code,'const next = stateIndex(event)',"""if (receiver.receive(event)) {
        repairScreen(view, Date.now())
        return
      }
      const next = stateIndex(event)""")
    code=edit(code,'  cycle() {',"""  imageFailed() {
    if (!visible || skin !== 3) return
    receiver.failed()
    if (!receiver.active()) skin = safeSkin
    frame = 0
    this.drawFrame()
    ack('state')
  },

  cycle() {""")
    code=edit(code,'this.picture = framePath(mode, frame, skin)',"""this.picture = skin === 3 ? receiver.path(mode * 8 + frame) : framePath(mode, frame, skin)""")
    return code


def checks(code):
    code=edit(code,"{name: 'system.brightness'}]", "{name: 'system.brightness'}, {name: 'system.file'}]")
    code=edit(code,"manifest.versionCode,9","manifest.versionCode,10")
    code=edit(code,"messages[0].v,9","messages[0].v,10")
    code=edit(code,"const env = {","""let cacheIO={readArrayBuffer(){},delete(){},writeArrayBuffer(){}}
const receiverSource = fs.readFileSync('src/common/theme.js','utf8').replace(/\\bexport /g,'')
const env = {file:cacheIO,""")
    code=edit(code,"sequence + '\\n' + page","sequence + '\\n' + receiverSource + '\\n' + page")
    code=edit(code,"'@app-module/system.brightness']","'@app-module/system.brightness','@app-module/system.file']")
    return code+"\n"+(HERE/"compiled.cjs").read_text("utf8")


def render(root):
    shutil.copytree(V9/"src",root/"src")
    shutil.copytree(V9/"tools",root/"tools")
    shutil.copy(HERE/"theme.js",root/"src"/"common")
    (root/"tests").mkdir()
    for src,modify in ((Path('src/pages/Face/index.ux'),view),(Path('tests/check.cjs'),checks)):
        (root/src).write_text(modify((V9/src).read_text("utf8")),encoding="utf8",newline="\n")
    for name in ("src/manifest.json","package.json"):
        spec=json.loads((V9/name).read_bytes())
        if name=="package.json":
            spec["version"]="0.1.9"
        else:
            spec.update(versionCode=10,versionName="0.1.9")
            spec["features"].append({"name":"system.file"})
        (root/name).write_text(json.dumps(spec,ensure_ascii=False,indent=2)+"\n",encoding="utf8")


def main():
    build=BASE/".build"
    build.mkdir(exist_ok=True)
    root=Path(tempfile.mkdtemp(prefix="v10-",dir=build))
    render(root)
    print("Staging",root.name,flush=True)
    env=os.environ.copy()
    for option in (V9/"node_modules",BASE.parent/"work"/"vela"/"node_modules"):
        if (option/"aiot-toolkit"/"lib"/"bin.js").is_file():
            env["NODE_PATH"]=str(option)
            break
    def node(*args):
        subprocess.run(["node",*args],cwd=root,env=env,check=True)
    node("tests/check.cjs")
    if "--source-only" in sys.argv[1:]:return
    node("tools/build.cjs")
    [bundle]=(root/"dist").glob("*.rpk")
    with zipfile.ZipFile(bundle) as z:
        assert z.testzip() is None
        assert z.read("META-INF/CERT")
        for m in ("manifest.json","manifest-watch.json"):
            spec=json.loads(z.read(m))
            assert spec["package"]=="com.local.orbitpet" and spec["versionCode"]==10
            assert {"name":"system.file"} in spec["features"]
        [page]=[n for n in z.namelist() if n.endswith("pages/Face/index.js")]
        (root/"packed.js").write_bytes(z.read(page))
    node("tests/check.cjs","packed.js")
    assert bundle.stat().st_size<2*1024*1024
    print("VERIFIED",bundle.name,bundle.stat().st_size,hashlib.sha256(bundle.read_bytes()).hexdigest())


if __name__=="__main__":main()
