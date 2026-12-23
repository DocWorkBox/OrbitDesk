"""Offline check of a signed desktop release against a previous ZIP.

Run with a trusted source checkout and the Python build environment.
Only the signed update manifest and package files are read. No user account,
GitHub session, device, browser or installed Orbit Desk is needed.
"""
import argparse
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from OrbitDesk import VERSION, delta, desktop_update, releases, update_feed, worker


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify(previous, build, assets):
    match=re.fullmatch(r"OrbitDesk-("+releases.PC.pattern+r")-win64\.zip",previous.name)
    require(match and update_feed.newer(VERSION,match[1]),"Expected an earlier desktop ZIP")
    current=match[1]
    full=build/update_feed.full_name(VERSION)
    feed_name=update_feed.filename(VERSION)
    doc=update_feed.verify((assets/feed_name).read_bytes(),VERSION,current)
    target=doc["manifest"]
    raw=full.read_bytes()
    desktop_update.matches(raw, doc["zip"])
    require(delta.inspect_zip(raw)==target,"Full ZIP manifest mismatch")
    old=previous.read_bytes()
    pin=delta.inspect_zip(old)
    patch=next((item for item in doc["deltas"] if item["from"]==current and item["base"]==pin),None)
    if patch:
        desktop_update.matches((assets/patch["name"]).read_bytes(),patch)
    modes=["standard","bad-signature","cancel"]
    if patch:
        modes.append("bad-patch")
    results={}
    with TemporaryDirectory(prefix="OrbitVerify-") as temp:
        home=Path(temp).resolve()/"星眸桌搭 portable"
        delta.extract(old,home,pin)
        for mode in modes:
            stage=home.parent/(".orbit-next-"+uuid.uuid4().hex)
            files=[]
            steps=[]

            def fetch(version,name,limit,notify):
                require(version==VERSION,"Target changed")
                blob=raw if name==full.name else (assets/name).read_bytes()
                require(0<len(blob)<=limit,"Asset size mismatch")
                files.append(name)
                notify(len(blob))
                if ((mode=="bad-patch" and name.endswith(".odp")) or
                    (mode=="bad-signature" and name==feed_name)):
                    return bytes([blob[0]^1])+blob[1:]
                return blob

            def report(phase,value,total):
                if not steps or phase!=steps[-1]:
                    steps.append(phase)
                if mode=="cancel" and phase in ("delta","full") and value:
                    raise desktop_update.Cancelled()

            try:
                ready=desktop_update.prepare(home,stage,current,VERSION,fetch,report)
            except update_feed.Untrusted:
                require(mode=="bad-signature" and files==[feed_name] and not stage.exists(),"Signature check")
            except desktop_update.Cancelled:
                require(mode=="cancel" and len(files)==2 and not stage.exists(),"Cancellation")
            else:
                via_patch=bool(patch and mode=="standard")
                require(mode in ("standard","bad-patch"),"Unexpected success")
                require(ready==dict(old=pin,new=target,method="delta" if via_patch else "full"),"Wrong target")
                require(files.count(full.name)==(0 if via_patch else 1),"Extra download")
                require(("fallback" in steps)==(mode=="bad-patch"),"Wrong recovery branch")
                marker=(stage/delta.MARKER).read_bytes()
                records=delta.manifest(marker,target)
                require(worker.check_desktop(stage)["files"]==len(records),"Staged files")
            require(delta.digest((home/delta.MARKER).read_bytes())==pin,"Source changed")
            results[mode]=steps
        worker.check_desktop(home)
    print(json.dumps(dict(previous=current,target=VERSION,full=len(raw),
        patch=patch["size"] if patch else None,checks=results),indent=2))


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--base",type=Path,required=True,help="Previous trusted Windows ZIP")
    cli.add_argument("--build",type=Path,required=True,help="Directory with full target ZIP")
    cli.add_argument("--assets",type=Path,required=True,help="Signed update metadata and optional patches")
    args=cli.parse_args()
    verify(args.base,args.build,args.assets)
