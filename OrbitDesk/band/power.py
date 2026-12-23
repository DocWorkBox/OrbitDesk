"""Optional read-only battery sampling within the authenticated desktop session.

See upstream/protocol-index.json for the System fields. We neither request nor
surface other system data. A report alone cannot confer app liveness.
"""
from __future__ import annotations

from . import BandError, wire
from .recovery import healthy

INTERVAL = 180
MAX_AGE = INTERVAL + 30
CHARGE = ("unknown","charging","unplugged","full")


def reading(row):
    if type(row) is not dict:
        return None
    value = row.get("percent")
    state = row.get("charge")
    if type(value) is not int or not 0 <= value <= 100 or state not in CHARGE:
        return None
    return dict(percent=value,charge=state)


def parse(envelope):
    """Read GET_DEVICE_STATUS or REPORT_BATTERY_STATUS. Reject ambiguous fields."""
    try:
        if envelope.get(1) != [2] or envelope.get(100,[0]) != [0]:
            return None
        if envelope.get(2) == [1]:
            battery = wire.nested(envelope,4,2,1)
        elif envelope.get(2) == [97]:
            battery = wire.nested(envelope,4,63)
        else:
            return None
        level = wire.one(battery,1,int)
        code = wire.one(battery,2,int) if 2 in battery else 0
        return reading(dict(percent=level,charge=CHARGE[code] if 0<=code<len(CHARGE) else "unknown"))
    except BandError:
        return None


class Poll:
    """Only ask after a good foreground ack. No retry loop for unsupported devices."""
    def __init__(self):
        self.next = 0

    def due(self,ack,now,*,guard=None):
        if self.next is None or now < self.next:
            return False
        if guard is None:
            if not healthy(ack):return False
        elif not guard.last or guard.last[0] is not ack or guard.last[1]!=now:
            return False
        self.next = None
        return True

    def observed(self,now):
        self.next = now + INTERVAL
