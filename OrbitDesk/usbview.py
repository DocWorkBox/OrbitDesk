"""Read-only visibility of USB devices matching the observed desktop base.

This VID/PID can be shared. Never associate USB identities with the selected
Bluetooth endpoint and never open a port. Return only availability and age.
"""
from __future__ import annotations

import ctypes as c
import re
import time
from . import pnpview as pnp

_PREFIX = re.compile(r"USB\\VID_3654&PID_4655\\[^\\\r\n]+", re.I | re.ASCII)
_STATES = ("unknown","unseen","present","removed","multiple")


def matches(device):
    return bool(_PREFIX.fullmatch(device))


def filetime(raw):
    seconds=raw//10000000-11644473600
    return seconds if seconds>0 else None


def safe_display(data,*,export=False):
    if type(data) is not dict or data.get("state") not in _STATES:return dict(state="unknown")
    out=dict(state=data["state"])
    elapsed=data.get("age")
    if (not export and out["state"] in ("present","removed") and
            type(elapsed) is int and 0<=elapsed<=2**31-1):
        out.update(age=elapsed)
    return out


def summary(rows,now):
    if not rows:return dict(state="unseen")
    if any(type(active) is not bool for active,_,_ in rows):return dict(state="unknown")
    live=[(added,gone) for active,added,gone in rows if active]
    if len(live)>1:return dict(state="multiple")
    selected=[(live[0][0],live[0][1])] if live else [(gone,added) for _,added,gone in rows]
    result=dict(state="present" if live else "removed")
    for stamp,previous in selected:
        if type(stamp) is not int or not 0<stamp<=now:return result
        if type(previous) is int and previous>stamp:return result
    return safe_display(dict(result,age=now-max(pair[0] for pair in selected)))


# Windows SDK devpkey.h, devpropdef.h. No storage or discovery commands.
_PRESENT=pnp.PropertyKey.make("540b947e-8b40-45bc-a8a2-6a0b894cbda2",5)
_DATES="83da6326-97a6-4088-9453-a1923f573b29"
_ARRIVAL=pnp.PropertyKey.make(_DATES,102)
_REMOVAL=pnp.PropertyKey.make(_DATES,103)


def _read(*,identities=None):
    def accepted(identity):
        if not matches(identity):return False
        if identities is not None:identities.append(identity)
        return True
    def row(prop):
        def stamp(key):
            raw=prop(key,pnp.FILETIME)
            if identities is not None and raw is not None:
                return (raw-116444736000000000)/10000000
            return filetime(raw) if raw is not None else None
        return prop(_PRESENT,pnp.BOOL),stamp(_ARRIVAL),stamp(_REMOVAL)
    return pnp.collect("USB",row,match_id=accepted)


def snapshot():
    try:return summary(_read(),int(time.time()))
    except (OSError,AttributeError,OverflowError,ValueError,c.ArgumentError):
        return dict(state="unknown")


def last_removal(now):
    """Return an internal timestamp only for one unambiguous, ordered USB record."""
    try:
        identities=[]
        rows=_read(identities=identities)
        if len(rows)!=1:return None
        active,added,gone=rows[0]
        # Re-enumeration may reset DEVPKEY_Device_LastRemovalDate.
        if active is True and gone is None and len(identities)==1 and type(added) in (int,float) and 0<added<=now:
            from . import winlog
            gone=winlog.usb_removal(identities[0],now)
        if type(active) is not bool or type(added) not in (int,float) or type(gone) not in (int,float):return None
        if active and 0<gone<added<=now or not active and 0<added<gone<=now:return gone
    except (OSError,AttributeError,OverflowError,ValueError,c.ArgumentError):
        return None
