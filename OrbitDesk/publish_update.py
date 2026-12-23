"""Offline release preparation. This module is NOT bundled into the desktop worker.

Run from the checkout with python -m OrbitDesk.publish_update. Never publish
the publisher directory or a private key. The command writes local files only.
"""
import argparse
import ctypes as c
from getpass import getpass
from pathlib import Path
import re

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

from OrbitDesk import VERSION, delta, releases, update_feed as feed

KEY = Path(__file__).resolve().parents[1]/'.git_local'/'publisher'/'update-v1.dpapi'


def protect(data, opening=False):
    """Windows DPAPI, current user only. No console input, path or passphrase in logs."""
    class Blob(c.Structure):
        _fields_ = [("size",c.c_uint32),("data",c.c_void_p)]
    win = c.WinDLL("crypt32.dll",use_last_error=True,winmode=0x800)
    call = win.CryptUnprotectData if opening else win.CryptProtectData
    pt = c.POINTER(Blob)
    call.argtypes = [pt,c.c_void_p,pt,c.c_void_p,c.c_void_p,c.c_uint32,pt]
    call.restype = c.c_int
    free = c.WinDLL("kernel32.dll",use_last_error=True,winmode=0x800).LocalFree
    free.argtypes,free.restype = (c.c_void_p,),c.c_void_p
    inp, scope = c.create_string_buffer(data), c.create_string_buffer(feed.CONTEXT)
    src = Blob(len(data),c.addressof(inp))
    entropy = Blob(len(feed.CONTEXT),c.addressof(scope))
    out = Blob()
    try:
        if not call(c.byref(src),None,c.byref(entropy),None,None,1,c.byref(out)):
            raise OSError("Windows publisher key unavailable")
        if not out.data or out.size > 8192 or (opening and out.size!=32):
            raise ValueError("Windows key format")
        return c.string_at(out.data,out.size)
    finally:
        c.memset(c.addressof(inp),0,len(data))
        if out.data:
            c.memset(out.data,0,out.size)
            free(out.data)


def public(key):
    return key.public_key().public_bytes_raw().hex()


def store_key(path,key):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.resolve()!=path or path.is_symlink() or path.parent.is_junction():
        raise OSError("Unsafe key directory")
    cipher=protect(key.private_bytes_raw())
    with path.open('xb') as f:
        f.write(cipher)


def identity(path=KEY, *,create=False):
    if create:
        store_key(path,Ed25519PrivateKey.generate())
    if path.resolve()!=path or path.is_symlink() or path.stat().st_size>8192:
        raise ValueError("Invalid publisher key file")
    return Ed25519PrivateKey.from_private_bytes(protect(path.read_bytes(),True))


def signed(doc,key):
    sig=key.sign(feed.CONTEXT+feed.canonical(doc))
    return feed.canonical({"document":doc,"signature":sig.hex()})+b"\n"


def asset(name,data):
    return {"name":name,"sha256":delta.digest(data),"size":len(data)}


def bundle(version,archive,bases,key):
    if not releases.PC.fullmatch(version) or len(bases)>feed.LIMIT_PATCHES:
        raise ValueError("Invalid target")
    manifest=delta.inspect_zip(archive)
    files={}
    patches=[]
    for v,prior in sorted(bases.items()):
        if not feed.newer(version,v):
            raise ValueError("Only older desktop versions are eligible")
        base=delta.inspect_zip(prior)
        if base==manifest:
            continue
        blob=delta.make(prior,archive)
        if len(blob)>=len(archive):
            continue
        name=feed.patch_name(v,version)
        files[name]=blob
        patches.append({**asset(name,blob),"from":v,"base":base})
    doc=dict(schema=1,repo=releases.REPOSITORY,platform="windows-x64",version=version,
             zip=asset(feed.full_name(version),archive),manifest=manifest,deltas=patches)
    files[feed.filename(version)]=signed(doc,key)
    return files


def backup(key,dest):
    if dest.suffix.lower()!='.pem':
        raise ValueError("Use an offline .pem destination")
    password=getpass("Backup passphrase (16+ characters): ")
    if len(password)<16 or getpass("Re-enter passphrase: ")!=password:
        raise ValueError("Passphrase mismatch or too short")
    cipher=serialization.BestAvailableEncryption(password.encode())
    data=key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,cipher)
    with dest.open('xb') as out:
        out.write(data)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    choice=cli.add_mutually_exclusive_group(required=True)
    choice.add_argument('--init',action='store_true',help="Create publisher key once, print only its public key")
    choice.add_argument('--backup-key',type=Path,metavar='OFFLINE.pem')
    choice.add_argument('--restore-key',type=Path,metavar='OFFLINE.pem')
    choice.add_argument('--zip',type=Path,help="Current official desktop ZIP")
    cli.add_argument('--base',type=Path,action='append',default=[],help="Earlier official ZIP, can repeat")
    cli.add_argument('--out',type=Path,help="Fresh output directory for patch assets and signed feed")
    opts=cli.parse_args()
    if opts.init:
        print('Public verification key:',public(identity(create=True)))
        return
    if opts.restore_key:
        key=serialization.load_pem_private_key(opts.restore_key.read_bytes(),
            password=getpass("Backup passphrase: ").encode())
        if not isinstance(key,Ed25519PrivateKey) or public(key)!=feed.PUBLIC_KEY:
            raise ValueError("Different verification key")
        store_key(KEY,key)
        return
    key=identity()
    if public(key)!=feed.PUBLIC_KEY:
        raise ValueError("Build key mismatch")
    if opts.backup_key:
        backup(key,opts.backup_key)
        return
    if not opts.out or opts.out.exists() or opts.zip.name!=feed.full_name(VERSION):
        cli.error("Specify the current ZIP and a new --out directory")
    bases={}
    for path in opts.base:
        m=re.fullmatch(r"OrbitDesk-("+releases.PC.pattern+r")-win64\.zip",path.name)
        if not m or m[1] in bases or not feed.newer(VERSION,m[1]):
            cli.error("Invalid or duplicate previous ZIP")
        bases[m[1]]=path.read_bytes()
    assets=bundle(VERSION,opts.zip.read_bytes(),bases,key)
    doc=feed.verify(assets[feed.filename(VERSION)],VERSION,"0.0.0")
    # Never ship a patch that cannot recreate the exact destination locally.
    from tempfile import TemporaryDirectory
    for row in doc["deltas"]:
        with TemporaryDirectory() as tmp:
            src=Path(tmp).resolve()/'old'
            delta.extract(bases[row["from"]],src,row["base"])
            rebuilt=delta.rebuild(src,assets[row["name"]],row["base"],doc["manifest"])
            if delta.digest(rebuilt)!=doc["zip"]["sha256"]:
                raise ValueError("Non-reproducible patch")
    opts.out.mkdir(parents=True)
    for name,data in assets.items():
        with (opts.out/name).open("xb") as f:
            f.write(data)
        print(name,len(data),delta.digest(data))


if __name__=="__main__":
    main()
