"""Opt-in release metadata only. No executables, account data or release URLs."""
from __future__ import annotations
import http.client
import json
import os
from pathlib import Path
import re
import tempfile
import time
from OrbitDesk import VERSION
from OrbitDesk.band import RELEASE as BUNDLED_PET

NAME="release-channel.json"
MAX_BODY=1024*1024
DAY=86400
REPOSITORY="DocWorkBox/OrbitDesk"
PART=r"(?:0|[1-9][0-9]{0,5})"
PC=re.compile(rf"{PART}\.{PART}\.{PART}")
TAG=re.compile(r"v?("+PC.pattern+r")")
PET_LABEL=rf"[1-9][0-9]{{0,5}}(?:\.{PART}\.{PART})?"
PET=re.compile(rf"OrbitPet-V({PET_LABEL})\.rpk")
PET_TAG=re.compile(rf"pet-v({PET_LABEL})")
ETAG=re.compile(r'(?:W/)?"[!#-~]{1,176}"')
ERRORS={"","format","empty","network","limit","not_found","service"}

def valid(repo):
    return repo==REPOSITORY

def version(value):
    return tuple(int(x) for x in value.split("."))

PET_VERSION=version(BUNDLED_PET)

def pet_version(value):
    # Keep reading the original integer-only release cache and tags.
    return (value,0,0) if type(value) is int else version(value)

def pet_label(text):
    return text if "." in text else int(text)

def valid_pet(value):
    if value is None:return True
    if type(value) is int:return 1<=value<=999999
    return isinstance(value,str) and "." in value and bool(re.fullmatch(PET_LABEL,value))

def location(folder):
    folder=Path(folder)
    path=folder/NAME
    if (not folder.is_absolute() or folder.resolve()!=folder or folder.is_symlink() or
            getattr(folder,'is_junction',lambda:False)() or path.is_symlink() or
            path.resolve()!=path or (path.exists() and not path.is_file())):
        raise OSError("Invalid update settings path")
    return path

def read(folder):
    file=location(folder)
    if not file.exists():return None
    with file.open("rb") as f:raw=f.read(4097)
    if len(raw)>4096:raise ValueError
    data=json.loads(raw.decode("utf-8"))
    # A prior custom channel cannot opt a user into the built-in one.
    if isinstance(data,dict) and "repo" in data and not valid(data["repo"]):return None
    if (not isinstance(data,dict) or set(data)!={"repo","auto","attempt","checked","pc","pet","etag","problem"}
        or not valid(data["repo"]) or type(data["auto"]) is not bool
        or any(type(data[k]) is not int or not 0<=data[k]<=4102444800 for k in ("attempt","checked"))
        or not isinstance(data["etag"],str) or (data["etag"] and not ETAG.fullmatch(data["etag"]))
        or not isinstance(data["problem"],str) or data["problem"] not in ERRORS
        or (data["pc"] is not None and (not isinstance(data["pc"],str) or not PC.fullmatch(data["pc"])))
        or not valid_pet(data["pet"])):
        raise ValueError
    return data

def write(root,data):
    path=location(root)
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',encoding='ascii',dir=path.parent,prefix='release-',delete=False) as out:
        tmp=Path(out.name)
        json.dump(data,out,ensure_ascii=True,separators=(',',':'))
    try:
        os.replace(tmp,location(root))
    finally:
        tmp.unlink(missing_ok=True)

def blank():
    return dict(repo=REPOSITORY,auto=False,attempt=0,checked=0,pc=None,pet=None,etag='',problem='')

def public(info,now):
    d={k:v for k,v in info.items() if k!='etag'}
    current=bool(d["checked"] and not d["problem"])
    d["pcNew"]=bool(current and d["pc"] and version(d["pc"])>version(VERSION))
    d["petNew"]=bool(current and d["pet"] and pet_version(d["pet"])>PET_VERSION)
    d["due"]=bool(d["repo"] and d["auto"] and
                  (not d["attempt"] or now<d["attempt"]-300 or now-d["attempt"]>=DAY))
    return d

def info(folder,now=None):
    try:d=read(folder) or blank()
    except (ValueError,OSError,RecursionError):d=dict(blank(),problem='storage')
    return public(d,int(time.time()) if now is None else now)

def save(folder,auto,now=None):
    if type(auto) is not bool:raise ValueError
    try:d=read(folder) or blank()
    except (ValueError,RecursionError):d=blank()
    d["auto"]=auto
    write(folder,d)
    return info(folder,now)

def fetch(repo,etag):
    if not valid(repo) or (etag and not ETAG.fullmatch(etag)):raise ValueError
    headers={"Accept":"application/vnd.github+json","User-Agent":"OrbitDesk-Release-Check"}
    if etag:headers["If-None-Match"]=etag
    conn=http.client.HTTPSConnection('api.github.com',timeout=7)
    try:
        conn.request("GET","/repos/"+repo+"/releases?per_page=30",headers=headers)
        response=conn.getresponse()
        if response.status!=200:return response.status,'',b''
        data=response.read(MAX_BODY+1)
        if len(data)>MAX_BODY:raise ValueError
        key=response.getheader("ETag","")
        return 200,key if key and ETAG.fullmatch(key) else '',data
    finally:
        conn.close()

def latest(data):
    rows=json.loads(data.decode("utf8"))
    if not isinstance(rows,list) or len(rows)>30:raise ValueError
    pcs,pets=set(),set()
    for row in rows:
        if not isinstance(row,dict) or row.get("draft") is not False or row.get("prerelease") is not False:continue
        tag,assets=row.get("tag_name"),row.get("assets")
        if not isinstance(tag,str) or not isinstance(assets,list):continue
        names={a["name"] for a in assets if isinstance(a,dict) and a.get("state")=="uploaded" and
               type(a.get("size")) is int and a["size"]>0 and isinstance(a.get("name"),str)}
        pc=TAG.fullmatch(tag)
        if pc:
            v=pc.group(1)
            if not names.intersection((f"OrbitDesk-{v}-win64.zip",f"OrbitDesk-Setup-{v}-x64.exe")):continue
            pcs.add(v)
            found={pet_label(m[1]) for name in names if (m:=PET.fullmatch(name))}
            if len(found)==1:pets.update(found)
        elif m:=PET_TAG.fullmatch(tag):
            if f"OrbitPet-V{m[1]}.rpk" in names:pets.add(pet_label(m[1]))
    return max(pcs,key=version,default=None),max(pets,key=lambda x:(pet_version(x),isinstance(x,str)),default=None)

def check(folder,*,background=False,now=None):
    t=int(time.time()) if now is None else now
    state=info(folder,t)
    if background and not state["due"]:return state
    if state['problem']=='storage':return state
    previous=read(folder) or blank()
    if background and not public(previous,t)['due']:return info(folder,t)
    # Reserve the automatic check before touching the network. Even a forced
    # exit, a stalled connection or a rate limit must not cause a poll loop.
    reserved=dict(previous,attempt=t)
    write(folder,reserved)
    new=dict(reserved)
    try:
        code,etag,body=fetch(previous['repo'],previous["etag"])
        if code==200:
            pc,pet=latest(body)
            new.update(checked=t,pc=pc,pet=pet,etag=etag,problem='' if pc or pet else 'empty')
        elif code==304 and previous["etag"] and previous["checked"]:
            new.update(checked=t,problem='' if previous['pc'] or previous['pet'] else 'empty')
        elif code==304:new['problem']='format'
        elif code in (403,429):new['problem']='limit'
        elif code==404:new['problem']='not_found'
        else:new['problem']='service'
    except (http.client.HTTPException, OSError):new['problem']="network"
    except (ValueError,RecursionError):new['problem']="format"
    if read(folder)==reserved:write(folder,new)
    return info(folder,t)
