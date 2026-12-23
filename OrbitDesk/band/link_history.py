"""On-demand, selected-band aggregate for Windows Bluetooth authentication.

A local ACL link and an authenticated pairing are different signals. This
module never connects or pairs. Only fixed System/BTHUSB 16 events may be
queried, never other providers or a client-selected time range. XML, addresses,
identifiers, messages and absolute timestamps never leave the worker.
"""
from __future__ import annotations
from datetime import datetime,timezone
from itertools import islice
import re
import xml.etree.ElementTree as ET
from . import BandError
from .windows import paired_devices

from OrbitDesk import winlog

MAX=winlog.BT_MAX
NS=winlog.NS
ADDR=re.compile(r"\((?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}\)")


def events():
    return winlog.auth_records()


def parse(xml,match,now):
    if type(xml) is not str or len(xml)>16384 or '<!' in xml:raise ValueError
    root=ET.fromstring(xml)
    system=root.find(NS+'System')
    if root.tag!=NS+'Event' or system is None:raise ValueError
    if (system.findtext(NS+'EventID')!='16' or system.findtext(NS+'Channel')!='System' or
        system.find(NS+'Provider').get('Name')!='BTHUSB'):return None
    data=root.find(NS+'EventData')
    if data is None:raise ValueError
    candidates=[x.text.strip() for x in data.findall(NS+'Data') if x.text and ADDR.fullmatch(x.text.strip())]
    if len(candidates)!=1:raise ValueError
    if candidates[0].upper()!=match:return None
    created=datetime.fromisoformat(system.find(NS+'TimeCreated').attrib['SystemTime'])
    if created.tzinfo is None:raise ValueError
    age=(now-created).total_seconds()
    if not 0<=age<=900:return None
    rid=int(system.findtext(NS+'EventRecordID'))
    if not 0<rid<2**64:raise ValueError
    return rid,int(age)


def reduce(rows,address,now):
    match='('+address.to_bytes(6,'big').hex(':').upper()+')'
    ages={}
    limited=False
    for i,row in enumerate(islice(rows,MAX+1)):
        if i>=MAX:
            limited=True
            break
        try:
            item=parse(row,match,now)
            if item:ages[item[0]]=item[1]
        except (KeyError,ValueError,TypeError,AttributeError,OverflowError,ET.ParseError):
            limited=True
    return dict(result='recent' if ages else 'unavailable' if limited else 'none',
                age_s=min(ages.values(),default=None),failures=len(ages),limited=limited)


def inspect(device_id):
    if type(device_id) is not str or not re.fullmatch('[0-9a-f]{16}',device_id):
        raise BandError('SELECT_DEVICE')
    matches=[d for d in paired_devices() if d.identifier==device_id]
    if len(matches)!=1:raise BandError('DEVICE_NOT_FOUND')
    try:
        return reduce(events(),matches[0].address,datetime.now(timezone.utc))
    except (OSError,ValueError,OverflowError,AttributeError):
        return dict(result='unavailable',age_s=None,failures=0,limited=True)
