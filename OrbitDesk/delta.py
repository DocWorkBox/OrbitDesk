"""Portable Windows deployment format. Patches are data, never scripts.

All content is checked in memory before extraction. A delta is a bounded
sequence of copy and replacement blocks, with the old file as a dictionary.
The reconstructed ZIP has to match the signed full ZIP, byte for byte.
"""
from __future__ import annotations
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PureWindowsPath
import re
import struct
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED
import zlib

from OrbitDesk.repro import write_member

MARKER = "OrbitDesk.package"
REQUIRED = {"OrbitDesk.exe", "engine/OrbitWorker.exe", "ui/index.html"}
MAGIC = b"OrbitDelta\x01"
BLOCK = 16384
MAX_ITEM = 128_000_000
MAX_BYTES = 340_000_000
MAX_PAYLOAD = 180_000_000
MAX_MARKER = 1048576
MAX_FILES = 1800
HASH = re.compile(r"[a-f0-9]{64}")


class Invalid(ValueError):
    pass


def require(condition):
    if not condition:
        raise Invalid("Invalid package")


def digest(data):
    return sha256(data).hexdigest()


def path(name, seen):
    require(isinstance(name, str) and 0 < len(name) <= 420)
    require(not re.search(r'[\\:<>"|?*\x00-\x1f\x7f]', name))
    for part in name.split("/"):
        require(part and part.rstrip(". ") == part and not PureWindowsPath(part).is_reserved())
    key = name.casefold()
    require(key not in seen)
    seen.add(key)


def manifest(raw, pin):
    require(len(raw) <= MAX_MARKER and digest(raw) == pin)
    try:
        lines = raw.decode("utf-8").splitlines()
    except UnicodeError as exc:
        raise Invalid() from exc
    require(4 <= len(lines) <= MAX_FILES and lines[0] == 'OrbitDesk-Windows-x64')
    items = {}
    seen = {MARKER.casefold()}
    for row in lines[1:]:
        check, sep, name = row.partition("  ")
        require(sep and HASH.fullmatch(check))
        path(name, seen)
        items[name] = check
    require(REQUIRED <= items.keys())
    for name in items:
        require(not any(p.as_posix().casefold() in seen for p in PureWindowsPath(name).parents))
    return items


@contextmanager
def archive(raw, pin=None):
    require(len(raw) <= MAX_PAYLOAD)
    try:
        with ZipFile(BytesIO(raw)) as z:
            infos = z.infolist()
            require(4 <= len(infos) <= MAX_FILES and sum(i.file_size for i in infos) <= MAX_BYTES)
            seen = set()
            for info in infos:
                require(info.filename == info.orig_filename and info.file_size <= MAX_ITEM
                        and info.compress_type == ZIP_DEFLATED and not info.flag_bits & 1
                        and (info.external_attr >> 28) in (0, 8))
                path(info.filename, seen)
            require(infos[-1].filename == MARKER and infos[-1].file_size <= MAX_MARKER)
            marker = z.read(MARKER)
            items = manifest(marker, digest(marker) if pin is None else pin)
            require(z.namelist() == [*items, MARKER])
            yield z, marker, items
    except Invalid:
        raise
    except (BadZipFile, ValueError, KeyError, zlib.error, EOFError, RuntimeError, struct.error) as exc:
        raise Invalid() from exc


def inspect_zip(raw):
    with archive(raw) as (z, marker, items):
        for name, expected in items.items():
            require(digest(z.read(name)) == expected)
        return digest(marker)


def regular(file, root):
    """Only an ordinary file below this unpacked installation."""
    require(root.is_absolute() and root.resolve() == root and file.resolve() == file
            and file.is_relative_to(root) and file.is_file() and file.stat().st_size <= MAX_ITEM)
    for p in (file, *file.parents):
        require(not p.is_symlink() and not p.is_junction())
        if p == root:
            break
    return file.read_bytes()


def extract(raw, output, pin):
    """Create a new sibling only. Never overwrite or clean a pre-existing path."""
    root = Path(output)
    require(root.is_absolute() and root.parent.resolve() == root.parent
            and not root.exists() and not root.is_symlink() and not root.is_junction())
    owned = []
    with archive(raw, pin) as (z, marker, items):
        try:
            root.mkdir()
            owned.append(root)
            for name, expected in [*items.items(), (MARKER, pin)]:
                data = z.read(name)
                require(digest(data) == expected)
                folder = root
                for part in name.split('/')[:-1]:
                    folder = folder/part
                    if not folder.exists():
                        folder.mkdir()
                        owned.append(folder)
                    require(folder in owned and not folder.is_symlink() and not folder.is_junction())
                f = root/name
                require(folder.resolve() == folder and f.is_relative_to(root))
                with f.open("xb") as out:
                    owned.append(f)
                    out.write(data)
        except Exception:
            for f in reversed(owned):
                try:
                    if f.resolve() == f and not f.is_symlink() and not f.is_junction():
                        f.rmdir() if f.is_dir() else f.unlink()
                except OSError:
                    pass
            raise


def dictionary(src, off):
    return src[max(0,off-8192):off+24576]


def inflate(blob, limit, source=None):
    try:
        codec = (zlib.decompressobj() if source is None else
                 zlib.decompressobj(-15, zdict=source))
        result = codec.decompress(blob, limit+1)
        require(len(result) <= limit and codec.eof and not codec.unused_data and not codec.unconsumed_tail)
        return result
    except zlib.error as exc:
        raise Invalid() from exc


def difference(src, target):
    parts = BytesIO()
    parts.write(struct.pack(">I", len(target)))
    shift = 0
    for off in range(0,len(target),BLOCK):
        part = target[off:off+BLOCK]
        if src[off:off+len(part)] == part:
            continue
        # An executable can move an entire embedded font, model or module
        # when its header grows. Copy matching blocks from the *original*
        # bytes, not from the partially written target. Bound the search for
        # a new offset, then follow that run in constant time per block.
        origin = off + shift
        if not (origin >= 0 and src.startswith(part,origin)):
            origin = off + len(src) - len(target)
            if not (origin >= 0 and src.startswith(part,origin)):
                radius = 512 * 1024
                origin = (src.find(part,max(0,off-radius),off+radius+BLOCK)
                          if len(part)>=32 else -1)
        if origin>=0:
            shift = origin-off
            parts.write(struct.pack(">IHI",off,0,origin))
            continue
        codec = zlib.compressobj(9,zlib.DEFLATED,-15,zdict=dictionary(src,off))
        block = codec.compress(part) + codec.flush()
        parts.write(struct.pack(">IH",off,len(block)) + block)
    return parts.getvalue()


def make(old, new):
    """Publisher side. Records index into the new manifest, not arbitrary paths."""
    out = BytesIO()
    with archive(old) as (a, old_marker, old_items), archive(new) as (b, marker, items):
        out.write(bytes.fromhex(digest(old_marker)) + struct.pack(">I",len(marker)) + marker)
        for i, (name, pin) in enumerate(items.items()):
            raw = a.read(name) if name in old_items else b""
            if name in old_items:
                require(digest(raw) == old_items[name])
            dest = b.read(name)
            require(digest(dest) == pin)
            if name in old_items and raw == dest:
                continue
            delta = difference(raw,dest)
            out.write(struct.pack(">HI",i,len(delta)) + delta)
    return MAGIC + zlib.compress(out.getvalue(),9)


def take(stream, size):
    data = stream.read(size)
    require(len(data) == size)
    return data


def number(stream, fmt):
    return struct.unpack(fmt,take(stream,struct.calcsize(fmt)))


def apply_blocks(src, stream, budget):
    size, = number(stream,">I")
    require(size <= min(budget,MAX_ITEM))
    data = bytearray(src[:size])
    data.extend(b"\0"*(size-len(data)))
    last = -1
    while stream.tell() < stream.getbuffer().nbytes:
        off, n = number(stream,">IH")
        require(last < off < size and off % BLOCK == 0 and n <= BLOCK+512)
        length = min(BLOCK,size-off)
        if n == 0:
            origin, = number(stream,">I")
            require(origin+length <= len(src))
            block = src[origin:origin+length]
        else:
            block = inflate(take(stream,n),length,dictionary(src,off))
        require(len(block) == length)
        data[off:off+length] = block
        last = off
    return data


def rebuild(home, patch, base_pin, new_pin):
    """Read the installed files; neither the old ZIP nor its installer is required."""
    require(patch.startswith(MAGIC) and len(patch) <= MAX_PAYLOAD)
    body = BytesIO(inflate(patch[len(MAGIC):], MAX_BYTES+4*MAX_MARKER))
    require(take(body,32).hex() == base_pin)
    old = manifest(regular(home/MARKER,home),base_pin)
    n, = number(body,">I")
    require(n <= MAX_MARKER)
    marker = take(body,n)
    items = manifest(marker,new_pin)
    changes = {}
    while body.tell() < body.getbuffer().nbytes:
        i,size = number(body,">HI")
        require(i < len(items) and i not in changes and 4 <= size <= MAX_ITEM+MAX_MARKER)
        changes[i] = take(body,size)
    result = BytesIO()
    remaining = MAX_BYTES - len(marker)
    with ZipFile(result,"w",compression=ZIP_DEFLATED,compresslevel=6) as z:
        for i, (name,pin) in enumerate(items.items()):
            raw = b""
            if name in old:
                raw = regular(home/name,home)
                require(digest(raw) == old[name])
            if i in changes:
                raw = apply_blocks(raw,BytesIO(changes.pop(i)),remaining)
            remaining -= len(raw)
            require(remaining >= 0 and digest(raw) == pin)
            write_member(z,name,raw)
        write_member(z,MARKER,marker)
    require(not changes and result.tell() <= MAX_PAYLOAD)
    return result.getvalue()
