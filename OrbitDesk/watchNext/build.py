"""Isolated builds 11–19. Build 19 is V1.0.2. Preserve v9 and v10 interconnect protocols."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
SPEC=importlib.util.spec_from_file_location("pack_builder",ROOT/"watch10"/"build.py")
pack=importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pack)
V9=ROOT/"watch"
edit=pack.edit


def signed_cache(code):
    original="""function word(data, i) {
  return (data[i] * 16777216 + data[i+1] * 65536 + data[i+2] * 256 + data[i+3]) >>> 0
}"""
    code=edit(code,original,(HERE/"octets.js").read_text("utf8").rstrip())
    return edit(code,"if (data[j] !== header[j])","if (pngByte(data[j]) !== header[j])")


def refresh_art(folder):
    """Use the exact same validated archive bytes as the desktop gallery."""
    sys.path.insert(0,str(ROOT.parent))
    try:
        from OrbitDesk.faces.make_stock import export
        export(folder/"src"/"common")
    finally:sys.path.pop(0)
    seq=folder/"src/common/sequence.js"
    script=edit(seq.read_text("utf8"),"skin === 2 ? 'theme2' : 'frames'",
                "skin === 2 ? 'theme2' : skin >= 4 && skin <= 8 ? 'theme' + (skin - 1) : 'frames'")
    script=edit(script,"data.skin===2)","data.skin===2 || data.skin===4 || data.skin===5 || data.skin===6 || data.skin===7 || data.skin===8)")
    seq.write_text(script,encoding="utf8",newline="\n")


def display16(text):
    # Keep background diagnostics, remove the visible test dots and minute ticks.
    text="\n".join(line for line in text.split("\n") if not line.strip().startswith((
        '<div class="link"', '<div class="lamp"', '<div class="mark"')))
    text=edit(text,"if (skin >= 0 && skin <= 2) safeSkin = skin",
              "if (skin !== 3) safeSkin = skin")
    text=edit(text,"const staleMs = 105000","const staleMs = 26000\nlet firstContact = null")
    text=edit(text,"  view.change(0)","  view.change(visible ? 5 : 0)")
    text=edit(text,"    visible = true\n    mode = 0",
              "    visible = true\n    firstContact = Date.now()\n    mode = 0")
    text=edit(text,"      view.linkColor = good","      firstContact = null\n      view.linkColor = good")
    text=edit(text,"    showTime(this, now, true)", """    // Use the existing frame clock, never start a second animation loop.
    if (firstContact !== null && now - firstContact >= staleMs) {
      firstContact = null
      mode = 5
      frame = 0
    }
    showTime(this, now, true)""")
    return text


def checks16(code):
    # Smaller, borderless skins need fewer packets. Also stress 180 ms links
    # so the existing 90-second endurance assertion still exercises a slow cache.
    code=edit(code,"advance(50)\n    const packet=","advance(180)\n    const packet=")
    code=edit(code,"advance(104499)","advance(25499)")
    code=code.replace("assert.equal(view.linkColor,quiet)\nassert.match(view.picture,/idle-/)",
                      "assert.equal(view.linkColor,quiet)\nassert.match(view.picture,/interrupted-/)")
    code=edit(code,"for(const skin of [1,2,0])","for(const skin of [1,2,4,5,6,7,8,0])")
    code=edit(code,"[true,'1',-1,8,'../test']","[true,'1',-1,3,4.5,9,'../test']")
    code=edit(code,"PASS 144 frames, 3 skins","PASS 384 frames, 8 skins")
    code+="\n{\n"+(HERE/"test-eight.cjs").read_text("utf8")+"\n}\n"
    return code


def controls17(text,version=17):
    improved=version>=18
    text=edit(text,"import file from '@system.file'","import file from '@system.file'\nimport sensor from '@system.sensor'")
    text=edit(text,"function ack(event) {",(HERE/("motion-shake.js" if version==19 else "motion-v1p.js" if improved else "motion.js")).read_text("utf8")+
              "\nfunction ack(event, cid, gesture, gestureAt) {")
    text=edit(text,f"  data.build = {version}","  data.build = "+str(version)+"""
  data.sense = motionStatus
  if (cid && event === 'state') data.cid = cid
  if (gesture) {
    data.gesture = gesture
    data.gestureAt = gestureAt
  }""")
    text=edit(text,"      view.change(next)\n      ack('state')",
              "      motionCommand(view, next, controlFields(event, next))" if improved else """      const ctrl = controlFields(event, next)
      reactionEnd = 0
      view.change(next)
      setMotion(view, ctrl && ctrl.enable)
      ack('state', ctrl && ctrl.id)""")
    text=edit(text,"function clearLink(view) {","function clearLink(view) {\n  reactionEnd = 0\n  stopMotion('off')")
    text=edit(text,"function disconnect() {","function disconnect() {\n  stopMotion('off')")
    text=edit(text,"    if (firstContact !== null && now - firstContact >= staleMs) {",
              "    motionFrame(now)\n    if (firstContact !== null && now - firstContact >= staleMs) {")
    text=edit(text,"cycle() { this.change(","cycle() { releaseReaction(); this.change(" if improved else "cycle() { reactionEnd = 0; this.change(")
    if version==19:
        text=edit(text,"    motionFrame(now)", "    const restored = motionFrame(now)")
        text=edit(text, "    timer = setTimeout(() => {",
            "    if (restored && visible && connection) ack('state', restored)\n    timer = setTimeout(() => {")
        text=edit(text, "}, delays[mode][frame])",
            "}, reactionEnd ? Math.min(delays[mode][frame], Math.max(1, reactionEnd-now)) : delays[mode][frame])")
    return text


def render(folder,version):
    if version in (12,14,15,16,17,18,19):
        pack.render(folder)
        if version in (16,17,18,19):refresh_art(folder)
        if version in (15,16,17,18,19):
            cache=folder/'src/common/theme.js'
            cache.write_text(signed_cache(cache.read_text('utf8')),encoding='utf8',newline='\n')
    elif version in (11,13):
        for name in ("src","tests","tools"):
            shutil.copytree(V9/name,folder/name)
        shutil.copy(V9/"package.json",folder)
    else:raise ValueError("Unsupported build")
    for file in ("src/manifest.json","package.json"):
        path=folder/file
        spec=json.loads(path.read_bytes())
        label={11:"0.2.0",12:"0.2.1",13:"0.2.2",14:"0.2.3",15:"0.2.4",16:"0.3.0",17:"1.0.0",18:"1.0.1",19:"1.0.2"}[version]
        if file=="package.json":spec.update(version=label)
        else:
            spec.update(versionCode=version,versionName=label)
            if version in (17,18,19):spec["features"].append({"name":"system.sensor"})
        path.write_text(json.dumps(spec,ensure_ascii=False,indent=2)+"\n",encoding="utf8",newline="\n")
    page=folder/"src/pages/Face/index.ux"
    text=page.read_text("utf8")
    text=edit(text,"function duration(t) {",(HERE/"display.js").read_text("utf8")+"\n\nfunction duration(t) {")
    text=edit(text,"function beginPhase(t) {","function beginPhase(t) {\n  beginDisplay()")
    text=edit(text,"if (lightCode !== null)",f"data.build = {version}\n  includeDisplay(data)\n  if (lightCode !== null)")
    text=edit(text,"    setLamp(view, status, code)\n  }","    setLamp(view, status, code)\n    if (status === 'held') sampleDisplay()\n  }")
    text=edit(text,"  onHide() { this.pause(1) },\n  onDestroy() { this.pause(2) },","""  onBackPress() {
    // The system handles navigation. Commit the intent only if the page
    // actually leaves the foreground shortly after this event.
    if (visible) returnAt = Date.now()
    return false
  },
  onHide() { this.pause(closingReason(1)) },
  onDestroy() { this.pause(closingReason(2)) },""")
    if version>=13:
        text=edit(text,'onlongpress="leave"','onlongpress="leave" ontouchstart="pressStart" ontouchmove="pressMove" ontouchend="pressEnd"')
        text=edit(text,'function beginDisplay() {',(HERE/'press.js').read_text('utf8')+'\nfunction beginDisplay() {\n  forgetPress()')
        text=edit(text,'  onBackPress() {','  onBackPress() {\n    forgetPress()')
        text=edit(text,'  pause(why) {','  pause(why) {\n    forgetPress()')
        text=edit(text,'  cycle() {',(HERE/'press-methods.js').read_text('utf8')+'  cycle() {')
    if version in (16,17,18,19):text=display16(text)
    if version in (17,18,19):text=controls17(text,version)
    page.write_text(text,encoding="utf8",newline="\n")
    tests=folder/"tests"/"check.cjs"
    previous=9 if version in (11,13) else 10
    code=edit(tests.read_text("utf8"),f"manifest.versionCode,{previous}",f"manifest.versionCode,{version}")
    code=edit(code,"assert.equal(view.onBackPress,undefined)","assert.equal(typeof view.onBackPress,'function')")
    if version in (15,16,17,18,19):
        code+="\n{\n"+(HERE/"test-signed.cjs").read_text("utf8")+"\n}\n"
    code+="\n{\n"+(HERE/"test-lifecycle.cjs").read_text("utf8")+"\n}\n"
    if version>=13:
        code+="\n{\n"+(HERE/"test-press.cjs").read_text("utf8")+"\n}\n"
    if version in (16,17,18,19):code=checks16(code)
    if version in (17,18,19):
        code=edit(code,"const env = {file:cacheIO,","const env = {file:cacheIO,sensor:{},")
        code=edit(code,"{name: 'system.file'}]", "{name: 'system.file'}, {name: 'system.sensor'}]")
        code=edit(code,"'@app-module/system.file'].includes(name)","'@app-module/system.file','@app-module/system.sensor'].includes(name)")
        code+="\n"+(HERE/("test-shake.cjs" if version==19 else "test-receipts.cjs")).read_text("utf8")
        if version==18:code+="\n"+(HERE/"test-motion.cjs").read_text("utf8")
    tests.write_text(code,encoding="utf8",newline="\n")


def build(version,source_only=False):
    builds=ROOT/".build"
    builds.mkdir(exist_ok=True)
    folder=Path(tempfile.mkdtemp(prefix=f"v{version}-",dir=builds))
    print("STAGE",folder.name,flush=True)
    render(folder,version)
    env=os.environ.copy()
    for option in (V9/"node_modules",ROOT.parent/"work"/"vela"/"node_modules"):
        if (option/"aiot-toolkit"/"lib"/"bin.js").is_file():
            env["NODE_PATH"]=str(option)
            break
    def node(*args):
        subprocess.run(["node",*args],cwd=folder,env=env,check=True)
    node("tests/check.cjs")
    if source_only:return
    node("tools/build.cjs")
    [bundle]=(folder/"dist").glob("*.rpk")
    assert bundle.stat().st_size<2*1024*1024
    with ZipFile(bundle) as files:
        assert files.testzip() is None
        assert files.read("META-INF/CERT")
        assert len(files.namelist())==len(set(files.namelist()))
        for name in ("manifest.json","manifest-watch.json"):
            spec=json.loads(files.read(name))
            assert spec["package"]=="com.local.orbitpet" and spec["versionCode"]==version
            assert ({"name":"system.file"} in spec["features"])==(version in (12,14,15,16,17,18,19))
        [page]=[n for n in files.namelist() if n.endswith("pages/Face/index.js")]
        (folder/"packed.js").write_bytes(files.read(page))
    node("tests/check.cjs","packed.js")
    print("VERIFIED",folder.name,bundle.name,bundle.stat().st_size,hashlib.sha256(bundle.read_bytes()).hexdigest(),flush=True)


if __name__=="__main__":
    versions=(11,12) if "--previous" in sys.argv else (13,14) if "--before-signed" in sys.argv else (15,) if "--cache-only" in sys.argv else (13,15) if "--archive" in sys.argv else (16,) if "--preview16" in sys.argv else (17,) if "--base1" in sys.argv else (18,) if "--patch1" in sys.argv else (19,)
    for n in versions:build(n,"--source-only" in sys.argv[1:])
