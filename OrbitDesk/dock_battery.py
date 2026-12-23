"""Optional Windows HFP battery hint. Never infer charging or physical power."""
from __future__ import annotations

import ctypes as c
import hashlib
import os
import re
from uuid import UUID

from . import pnpview as pnp

CONTAINER=pnp.PropertyKey.make("8c7ed206-3f8a-4827-b3ab-ae9e1faefc6c",2)
SERVICE=pnp.PropertyKey.make("a45c254e-df1c-4efd-8020-67d146a850e0",6)
# Observed on the Windows BthHFEnum service. Some drivers omit or cache it.
LEVEL=pnp.PropertyKey.make("104ea319-6ee2-4701-bd47-8ddbf425bbe5",2)


def stamp(group):
    """Same public-device grouping rule as DockTarget.Stamp in the audio worker."""
    return hashlib.sha256(("orbit-dock/v1/"+str(group)).encode("ascii")).hexdigest()[:32]


def match(pin,prop):
    if prop(SERVICE,pnp.STRING)!="BthHFEnum":return None
    group=prop(CONTAINER,pnp.GUID)
    if not isinstance(group,UUID) or group.int==0 or stamp(group)!=pin:return None
    # Keep a missing property as a match, to reject duplicate HFP interfaces.
    return (prop(LEVEL,pnp.BYTE),)


def read(pin):
    return pnp.collect("BTHENUM",lambda prop:match(pin,prop))


def percent(suffix):
    if (type(suffix) is not str or not re.fullmatch('[A-F0-9]{4}',suffix)
            or suffix!=os.environ.get("ORBIT_DOCK_SUFFIX")):return None
    pin=os.environ.get("ORBIT_DOCK_PIN","")
    if not re.fullmatch('[a-f0-9]{32}',pin) or pin=='0'*32:return None
    try:
        rows=read(pin)
        if len(rows)!=1:return None
        n=rows[0][0]
        if type(n) is int and 0<=n<=100:return n
    except (OSError,AttributeError,ValueError,OverflowError,c.ArgumentError):
        return None
