"""Cooperative idle handoff for this running desktop worker only.

No files are changed. Event handles are scoped to the requesting desktop
and close with it. The call hang-up callback never uses this signal.
"""
import ctypes as c
import functools
import os
import sys
import time

_next = 0.0


@functools.lru_cache(maxsize=1)
def api():
    dll=c.WinDLL('kernel32.dll',winmode=0x800)
    dll.OpenEventW.argtypes=(c.c_uint32,c.c_int,c.c_wchar_p)
    dll.OpenEventW.restype=c.c_void_p
    dll.WaitForSingleObject.argtypes=(c.c_void_p,c.c_uint32)
    dll.WaitForSingleObject.restype=c.c_uint32
    dll.SetEvent.argtypes=(c.c_void_p,)
    dll.CloseHandle.argtypes=(c.c_void_p,)
    return dll


def signal(role):
    global _next
    if not getattr(sys,"frozen",False) or os.name!="nt":
        return False
    now=time.monotonic()
    if now<_next:
        return False
    _next=now+.1
    dll=api()
    name=r"Local\OrbitDesk.Update."+str(os.getpid())
    handle=dll.OpenEventW(0x100000,False,name)
    if not handle:
        return False
    try:
        if dll.WaitForSingleObject(handle,0)!=0:
            return False
        ack=dll.OpenEventW(2,False,name+"."+role)
        if not ack:
            return False
        try:
            return bool(dll.SetEvent(ack))
        finally:
            dll.CloseHandle(ack)
    finally:
        dll.CloseHandle(handle)


_acknowledged=set()


def pause(role):
    if role not in ("voice","band"):
        raise ValueError("Unknown role")
    if role not in _acknowledged and signal(role):
        if getattr(sys,"frozen",False):
            _acknowledged.add(role)
        return True
    return role in _acknowledged
