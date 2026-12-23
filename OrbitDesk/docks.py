"""Resolve only an explicitly elected, paired Xiaomi desk speaker.

The second check binds the microphone and speaker to one Windows device container.
The local fingerprint never goes to the webview, diagnostics or the command line.
"""
import json
import os
import re
import subprocess
from pathlib import Path

from OrbitDesk.voice import station

SUFFIX = re.compile("[A-F0-9]{4}")
PIN = re.compile("[0-9a-f]{32}")
ROW = re.compile(r"PAIR ([0-9A-F]{4}) ([0-9a-f]{32}) (online|offline|incomplete)")
LEGACY = "8352"


class Failure(Exception):
    pass


def parse(raw):
    if not isinstance(raw,bytes) or len(raw)>4096:
        raise Failure("DOCK_SCAN")
    try:lines=raw.decode("ascii").splitlines()
    except UnicodeError:raise Failure("DOCK_SCAN") from None
    if len(lines)>32:raise Failure("DOCK_SCAN")
    rows=[]
    for line in lines:
        m=ROW.fullmatch(line)
        if not m:raise Failure("DOCK_SCAN")
        suffix,pin,state=m.groups()
        rows.append(dict(suffix=suffix,pin=pin,state=state))
    return rows


def read_inventory():
    try:
        child=subprocess.run([str(station.HERE/"DockReconnect.exe"),"--list"],
            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            creationflags=station.call.FLAGS,timeout=9)
    except (OSError,subprocess.SubprocessError):
        raise Failure("DOCK_SCAN") from None
    if child.returncode:raise Failure("DOCK_SCAN")
    return parse(child.stdout)


def _match(suffix):
    found=[r for r in read_inventory() if r["suffix"]==suffix]
    if not found:raise Failure("NO_DOCK_PAIR")
    if len(found)>1:raise Failure("DOCK_AMBIGUOUS")
    if found[0]["state"]=="incomplete":raise Failure("DOCK_INCOMPLETE")
    return found[0]


def options():
    rows=read_inventory()
    labels=[r["suffix"] for r in rows]
    return [dict(suffix=r["suffix"],state=r["state"] if labels.count(r["suffix"])==1 else "duplicate")
            for r in rows]


def _prior(home):
    folder=home/"Dot"
    return (not (folder/"unbound").exists() and not (folder/"choice.v3").exists() and
        ((folder/"choice.v2").is_file() or (home.parent/"OrbitMimi"/"mimi.v1").is_file()))


def _registration(home):
    path=home/"dock.json"
    try:
        if home.is_symlink() or home.is_junction() or path.is_symlink():return None
        if not path.exists():
            return (LEGACY,None) if _prior(home) else None
        if not path.is_file() or path.stat().st_size>256:return None
        doc=json.loads(path.read_text("ascii"))
        if type(doc) is not dict or set(doc)!={"suffix","pin"}:return None
        name,pin=doc["suffix"],doc["pin"]
        if type(name) is not str or not SUFFIX.fullmatch(name):return None
        if type(pin) is not str or not PIN.fullmatch(pin):return None
        if _prior(home) and name!=LEGACY:return None
        return name,pin
    except (OSError,ValueError):
        return None


def chosen(home):
    item=_registration(home)
    return item[0] if item else None


def configure(home,strict=False):
    """Set ephemeral, child-only routing data. No global environment changes."""
    for name in ("ORBIT_DOCK_SUFFIX","ORBIT_DOCK_PIN"):
        os.environ.pop(name,None)
    item=_registration(home)
    if not item:return None
    suffix,pin=item
    if strict or not pin:
        try:current=_match(suffix)["pin"]
        except Failure:return None
        if pin and pin!=current:return None
        pin=current
    os.environ.update(ORBIT_PACKAGED="1",ORBIT_DOCK_SUFFIX=suffix,ORBIT_DOCK_PIN=pin)
    return suffix


def same_selection(home):
    """Compare the local choice to the live election. Native meters verify both containers."""
    item=_registration(home)
    if not item:return False
    suffix,pin=item
    elected=os.environ.get("ORBIT_DOCK_PIN","")
    return (bool(PIN.fullmatch(elected)) and os.environ.get("ORBIT_DOCK_SUFFIX")==suffix
            and (pin is None or pin==elected))


def same_target(home):
    """Confirm an outage without mutating or refreshing the station's pinned device."""
    item=_registration(home)
    if not item:return False
    suffix,pin=item
    elected=os.environ.get("ORBIT_DOCK_PIN")
    if not elected or os.environ.get("ORBIT_DOCK_SUFFIX")!=suffix or (pin and pin!=elected):return False
    try:current=_match(suffix)
    except Failure:return False
    return current["pin"]==elected and current["state"]=="offline"


def select(home,args,bound,save):
    if set(args)!={"suffix","confirmed"} or args.get("confirmed") is not True:
        raise Failure("CANCELLED")
    name=args["suffix"]
    if type(name) is not str or not SUFFIX.fullmatch(name):raise Failure("CHOOSE_DOCK")
    if home.is_symlink() or home.is_junction():raise Failure("IO_ERROR")
    station.ROOT.mkdir(parents=True,exist_ok=True)
    try:
        with station.local.exclusive(station.LOCK):
            if bound():raise Failure("DETACH_DOT")
            pin=_match(name)["pin"]
            if bound():raise Failure("DETACH_DOT")
            save(home/"dock.json",dict(suffix=name,pin=pin))
    except station.local.Failure:raise Failure("STOP_FIRST") from None
    return {"suffix":name}
