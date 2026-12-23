"""Signature and strict data-only schema for desktop releases."""
import json
import re
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from OrbitDesk import releases, delta

# Ed25519 verification key only. Each publisher must pin its own key at build time.
PUBLIC_KEY = "0262015ba65c060ff8da9cca441046d286ddd31c5fa3cc8b3f1fd5a8bc3dd788"
CONTEXT = b"OrbitDesk/desktop/windows-x64/1\0"
DOC_LIMIT = 65_536
LIMIT_PATCHES = 8


class Untrusted(ValueError):
    pass


def canonical(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=True,separators=(',',':'),
                      allow_nan=False).encode("ascii")


def filename(version):
    return f"OrbitDesk-{version}-update.json"


def full_name(version):
    return f"OrbitDesk-{version}-win64.zip"


def patch_name(old,new):
    return f"OrbitDesk-{old}-to-{new}-win64.odp"


def ensure(value):
    if not value:
        raise Untrusted("Untrusted update")


def newer(new,old):
    return (isinstance(new,str) and isinstance(old,str) and
            releases.PC.fullmatch(new) and releases.PC.fullmatch(old) and
            releases.version(new) > releases.version(old))


def check_asset(row, name, extra=()):
    ensure(isinstance(row,dict) and set(row)=={"name","size","sha256",*extra})
    ensure(row["name"] == name and type(row["size"]) is int and 0 < row["size"] <= delta.MAX_PAYLOAD)
    ensure(delta.HASH.fullmatch(row["sha256"]))


def verify(data, requested, current):
    """Verify exact signed bytes before using even one asset path or size."""
    try:
        ensure(newer(requested,current) and 0 < len(data) <= DOC_LIMIT)
        env = json.loads(data.decode("ascii"))
        ensure(isinstance(env,dict) and set(env)=={"document","signature"})
        ensure(canonical(env)+b"\n" == data and re.fullmatch(r"[a-f0-9]{128}",env["signature"]))
        doc = env["document"]
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC_KEY)).verify(
            bytes.fromhex(env["signature"]),CONTEXT+canonical(doc))
        ensure(isinstance(doc,dict) and set(doc)=={"version","schema","repo","platform","manifest","zip","deltas"})
        ensure(type(doc["schema"]) is int and doc["schema"]==1 and doc["version"] == requested and
               doc["repo"]==releases.REPOSITORY and doc["platform"]=="windows-x64")
        ensure(delta.HASH.fullmatch(doc["manifest"]))
        check_asset(doc["zip"],full_name(requested))
        rows = doc["deltas"]
        ensure(isinstance(rows,list) and len(rows)<=LIMIT_PATCHES)
        seen = set()
        for row in rows:
            old = row["from"]
            ensure(newer(requested,old) and old not in seen)
            seen.add(old)
            check_asset(row,patch_name(old,requested),("from","base"))
            ensure(delta.HASH.fullmatch(row["base"]) and row["size"] < doc["zip"]["size"])
        return doc
    except (ValueError,TypeError,KeyError,RecursionError,InvalidSignature,OverflowError):
        raise Untrusted("Untrusted update") from None
