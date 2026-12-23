"""Build an authenticated sibling directory. Only the native UI can request a swap."""
from __future__ import annotations
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import sys
import threading
import time
from urllib.parse import urlsplit, urlunsplit

from OrbitDesk import VERSION, releases, delta, update_feed as feed


class DownloadError(Exception):
    code = "UPDATE_NETWORK"


class Manual(DownloadError):
    code = "UPDATE_MANUAL"


class Outdated(Exception):
    code = "UPDATE_CHANGED"


class LocalChanges(Exception):
    code = "UPDATE_LOCAL"


class Damaged(Exception):
    code = "UPDATE_INVALID"


class Cancelled(Exception):
    code = "UPDATE_CANCELLED"


class Storage(Exception):
    code = "UPDATE_SPACE"


def validate(request, current, saved):
    if (not isinstance(request,dict) or set(request)!={"id","version"} or
        not isinstance(request["id"],str) or not re.fullmatch("[0-9a-f]{32}",request["id"]) or
        not feed.newer(request["version"],current) or saved.get("pcNew") is not True or
        request["version"] != saved.get("pc")):
        raise Outdated
    return request["id"],request["version"]


def available(body,version):
    """Never use URLs, paths or release notes from cached metadata."""
    if releases.latest(body)[0]!=version:
        raise Outdated
    rows=[r for r in json.loads(body.decode("utf8")) if isinstance(r,dict) and
          r.get("draft") is False and r.get("prerelease") is False and r.get("tag_name")=="v"+version]
    if len(rows)!=1 or not isinstance(rows[0].get("assets"),list):
        raise Outdated
    names={a["name"] for a in rows[0]["assets"] if isinstance(a,dict) and
           isinstance(a.get("name"),str) and type(a.get("size")) is int and
           a["size"]>0 and a.get("state")=="uploaded"}
    if not {feed.full_name(version),feed.filename(version)}<=names:
        raise Manual


def endpoint(url):
    try:
        if not url.isascii() or len(url)>8192 or any(c in url for c in "\\#") or re.search(r"[\s\x00-\x1f\x7f]",url):
            raise DownloadError
        parts=urlsplit(url)
        if parts.scheme!="https" or parts.netloc not in (
            "github.com","release-assets.githubusercontent.com","objects.githubusercontent.com"
        ) or not parts.path.startswith("/") or parts.path.startswith("//"):
            raise DownloadError
        return parts.netloc,urlunsplit(("","",parts.path,parts.query,""))
    except (ValueError,AttributeError):
        raise DownloadError from None


def read_body(response,limit,notify):
    data=bytearray()
    deadline=time.monotonic()+360
    last=0
    while True:
        block=response.read(min(limit+1-len(data),131072))
        if not block:
            break
        data.extend(block)
        now=time.monotonic()
        if len(data)>limit or now>deadline:
            raise DownloadError
        if now-last>=.1 or len(data)==limit:
            notify(len(data))
            last=now
    if not data:
        raise DownloadError
    return bytes(data)


def download(version,name,limit,notify):
    if not releases.PC.fullmatch(version) or not re.fullmatch(r"OrbitDesk-[a-zA-Z0-9.-]{1,108}",name):
        raise DownloadError
    url=f"https://github.com/{releases.REPOSITORY}/releases/download/v{version}/{name}"
    for _ in range(4):
        host,uri=endpoint(url)
        conn=http.client.HTTPSConnection(host,timeout=18)
        try:
            conn.request("GET",uri,headers={"User-Agent":"OrbitDesk-Desktop-Update",
                                            "Accept":"application/octet-stream","Accept-Encoding":"identity"})
            resp=conn.getresponse()
            if resp.status in (301,302,303,307,308):
                url=resp.getheader("Location","")
                continue
            if resp.status!=200 or resp.getheader("Content-Encoding","identity")!="identity":
                raise DownloadError
            length=resp.getheader("Content-Length")
            if length is not None and (not re.fullmatch("[0-9]{1,10}",length) or int(length)>limit):
                raise DownloadError
            data=read_body(resp,limit,notify)
            if length is not None and len(data)!=int(length):
                raise DownloadError
            return data
        finally:
            conn.close()
    raise DownloadError


def matches(blob,asset):
    if len(blob)!=asset["size"] or delta.digest(blob)!=asset["sha256"]:
        raise Damaged


def prepare(home,stage,current,version,fetch,progress,*,check=None):
    if (not feed.newer(version,current) or home.parent!=stage.parent or
        not re.fullmatch(r"\.orbit-next-[a-f0-9]{32}",stage.name) or stage.exists() or
        stage.is_symlink() or stage.is_junction()):
        raise Outdated
    progress("check",0,0)
    if check is None:
        from OrbitDesk.worker import check_desktop as check
    try:
        check(home)
        pin=delta.digest(delta.regular(home/delta.MARKER,home))
    except Exception:
        # The packaged entry point reports its own Refused type. Any local
        # inspection failure has to stop here, before an asset is requested.
        raise LocalChanges from None
    if shutil.disk_usage(home.parent).free<410_000_000:
        raise Storage
    raw=fetch(version,feed.filename(version),feed.DOC_LIMIT,lambda n: progress("check",0,0))
    doc=feed.verify(raw,version,current)
    target=doc["manifest"]
    patch=next((row for row in doc["deltas"] if row["from"]==current and row["base"]==pin),None)
    full=doc["zip"]

    def get(asset,kind):
        progress(kind,0,asset["size"])
        result=fetch(version,asset["name"],asset["size"],lambda n: progress(kind,n,asset["size"]))
        matches(result,asset)
        return result

    package=None
    if patch:
        try:
            data=get(patch,"delta")
            progress("rebuild",0,0)
            result=delta.rebuild(home,data,pin,target)
            matches(result,full)
            package=result
        except (OSError,http.client.HTTPException,DownloadError,delta.Invalid,Damaged):
            progress("fallback",0,0)
    method="delta" if package is not None else "full"
    if package is None:
        package=get(full,"full")
    progress("verify",0,0)
    matches(package,full)
    progress("stage",0,0)
    try:
        delta.extract(package,stage,target)
    except delta.Invalid:
        raise Damaged from None
    return {"old":pin,"new":target,"method":method}


def run(home,profile,check,stdin,stdout):
    """Restricted stdin/stdout protocol. A caller can supply only a version and random ID."""
    def output(row):
        stdout.write((json.dumps(row,separators=(",",":"))+"\n").encode("ascii"))
        stdout.flush()

    cancelled=threading.Event()

    def watch():
        try:
            os.read(stdin.fileno(),1)
        except OSError:
            pass
        cancelled.set()

    def report(phase,value,total):
        if cancelled.is_set():
            raise Cancelled
        output(dict(phase=phase,value=value,total=total))

    try:
        data=stdin.readline(513)
        if len(data)>512:
            raise Outdated
        token,version=validate(json.loads(data.decode("utf-8-sig")),VERSION,releases.info(profile))
        threading.Thread(target=watch,daemon=True).start()
        report("check",0,0)
        code,_,body=releases.fetch(releases.REPOSITORY,"")
        if code!=200:
            raise DownloadError
        available(body,version)
        stage=home.parent/(".orbit-next-"+token)
        result=prepare(home,stage,VERSION,version,download,report,check=check)
        output(dict(ok=True,**result))
        return 0
    except (DownloadError,Outdated,LocalChanges,Damaged,Cancelled,Storage) as exc:
        error=exc.code
    except feed.Untrusted:
        error="UPDATE_SIGNATURE"
    except (http.client.HTTPException,TimeoutError,ConnectionError):
        error="UPDATE_NETWORK"
    except (FileNotFoundError,PermissionError):
        error="UPDATE_STORAGE"
    except OSError as exc:
        error="UPDATE_SPACE" if exc.errno==28 else "UPDATE_NETWORK"
    except Exception:
        error="UPDATE_INVALID"
    output(dict(ok=False,error=error))
    return 0
