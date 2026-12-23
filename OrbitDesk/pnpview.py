"""Small read-only SetupAPI adapter. No installers, property writes or radio scans."""
from __future__ import annotations

import ctypes as c
from uuid import UUID

BYTE, GUID, FILETIME, BOOL, STRING = 3, 13, 16, 17, 18


class DeviceInfo(c.Structure):
    _fields_=[("size",c.c_uint32),("guid",c.c_ubyte*16),
              ("devinst",c.c_uint32),("reserved",c.c_size_t)]


class PropertyKey(c.Structure):
    _fields_=[("fmtid",c.c_ubyte*16),("pid",c.c_uint32)]

    @classmethod
    def make(cls,guid,pid):
        return cls((c.c_ubyte*16).from_buffer_copy(UUID(guid).bytes_le),pid)


def decode(data,kind):
    if kind==STRING and 2<=len(data)<=256 and not len(data)%2:
        value=data.decode('utf-16-le')
        if value.endswith('\0') and '\0' not in value[:-1]:
            return value[:-1]
    elif kind==GUID and len(data)==16:
        return UUID(bytes_le=data)
    elif kind==BYTE and len(data)==1:
        return data[0]
    elif kind==BOOL and len(data)==1:
        return {0:False,255:True}.get(data[0])
    elif kind==FILETIME and len(data)==8:
        return int.from_bytes(data,'little')


def collect(bus,read,*,match_id=None):
    """Only USB needs instance IDs or history. Bluetooth reads present nodes only."""
    if not (bus=='USB' and match_id is not None or bus=='BTHENUM' and match_id is None):
        raise ValueError("Unexpected bus")
    dll=c.WinDLL("setupapi.dll",use_last_error=True,winmode=0x800)
    ptr,text,u=c.c_void_p,c.c_wchar_p,c.c_uint32
    def bind(name,ret,*args):
        api=getattr(dll,name)
        api.argtypes=args
        api.restype=ret
        return api
    create=bind("SetupDiGetClassDevsW",ptr,ptr,text,ptr,u)
    enum=bind("SetupDiEnumDeviceInfo",c.c_int,ptr,u,c.POINTER(DeviceInfo))
    identify=bind("SetupDiGetDeviceInstanceIdW",c.c_int,ptr,c.POINTER(DeviceInfo),text,u,ptr)
    query=bind("SetupDiGetDevicePropertyW",c.c_int,ptr,c.POINTER(DeviceInfo),
               c.POINTER(PropertyKey),c.POINTER(u),ptr,u,c.POINTER(u),u)
    close=bind("SetupDiDestroyDeviceInfoList",c.c_int,ptr)
    # DIGCF_ALLCLASSES, plus DIGCF_PRESENT for the Bluetooth service.
    handle=create(None,bus,None,4 if bus=="USB" else 6)
    if not handle or handle==ptr(-1).value:raise OSError("DEVICE_ENUM")
    try:
        rows=[]
        name=c.create_unicode_buffer(512)
        def prop(key,kind):
            ty,size=u(),u()
            buf=(c.c_ubyte*256)()
            ok=query(handle,c.byref(info),c.byref(key),c.byref(ty),buf,
                     c.sizeof(buf),c.byref(size),0)
            if not ok or ty.value!=kind or not 0<size.value<=c.sizeof(buf):return None
            return decode(bytes(buf[:size.value]),kind)
        for i in range(4096):
            info=DeviceInfo()
            info.size=c.sizeof(info)
            if not enum(handle,i,c.byref(info)):
                if c.get_last_error()==259:return rows  # ERROR_NO_MORE_ITEMS
                raise OSError("DEVICE_ENUM")
            if match_id is not None:
                if not identify(handle,c.byref(info),name,len(name),None):raise OSError("USB_ID")
                matched=match_id(name.value)
                c.memset(c.addressof(name),0,c.sizeof(name))
                if not matched:continue
            row=read(prop)
            if row is not None:rows.append(row)
        raise OSError("DEVICE_LIMIT")
    finally:close(handle)
