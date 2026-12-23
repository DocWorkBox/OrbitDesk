"""OrbitDesk Band 9 NFC transport. No I/O on import."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from zipfile import BadZipFile, ZipFile

PACKAGE = "com.local.orbitpet"
VERSION = 19
RELEASE = "1.0.2"
PIN = "564f1be0c164819eb8429818cdbae79aca393e130ec2684ec8fbea72d2370a4a"
PREVIEW_VERSION = 15
PREVIEW_PIN = "bf384c861ead4ec2833348bfb77a1dfb239a9999eb315c218b6b5d7ad205b0ed"
# Device-side 20-byte identifier of the public developer certificate. It is
# a compatibility check only; the local release pin above is SHA-256.
CERT_ID = bytes.fromhex("383e40c4a180876d76b830b9e358bda92322c487")
BUNDLE = Path(__file__).resolve().parent / "assets" / "OrbitPet-V1.rpk"
PREVIEW_BUNDLE = BUNDLE.with_name("orbitpet-v15.rpk")
CHUNK_SIZE = 963
# Builds after v10 still use the original peer message formats. Validate the
# pair, never infer custom-image or display support from an unchecked number.
DISPLAY_BUILDS = ((9,11),(10,12),(9,13),(10,14),(10,15),(10,16),(10,17),(10,18),(10,19))
KNOWN_BUILDS = (8,9,10) + tuple(build for _,build in DISPLAY_BUILDS)
CACHE_BUILDS = (10,) + tuple(build for wire,build in DISPLAY_BUILDS if wire==10)
PREVIEW_BUILDS = tuple(v for v in CACHE_BUILDS if v<16)
EIGHT_PACK_BUILDS = (16,17,18,19)
MOTION_BUILDS = (17,18,19)
SENSITIVITY_BUILDS = (18,19)


class BandError(Exception):
    """Only fixed, non-sensitive status codes may leave the direct client."""


def verified_bundle(*,preview=False) -> bytes:
    """Read once. No arbitrary package path, device supplied files or generated archive."""
    try:
        if type(preview) is not bool:raise BandError("INVALID_PACKAGE")
        bundle,pin,version=(PREVIEW_BUNDLE,PREVIEW_PIN,PREVIEW_VERSION) if preview else (BUNDLE,PIN,VERSION)
        if bundle.is_symlink() or bundle.parent.is_symlink():
            raise BandError("PACKAGE_CHANGED")
        with bundle.open("rb") as f:
            blob = f.read(2 * 1024 * 1024 + 1)
        if len(blob) > 2 * 1024 * 1024 or hashlib.sha256(blob).hexdigest() != pin:
            raise BandError("PACKAGE_CHANGED")
        with ZipFile(io.BytesIO(blob)) as z:
            if len(z.namelist()) != len(set(z.namelist())) or not z.read("META-INF/CERT"):
                raise BandError("INVALID_PACKAGE")
            for filename in ("manifest.json", "manifest-watch.json"):
                doc = json.loads(z.read(filename))
                if (doc["package"] != PACKAGE or doc["versionCode"] != version or (version==VERSION and doc["versionName"]!=RELEASE)
                        or ({"name":"system.file"} in doc["features"])!=(version in CACHE_BUILDS)
                        or ({"name":"system.sensor"} in doc["features"])!=(version in MOTION_BUILDS)
                        or doc["router"]["entry"] != "pages/Face"
                        or doc["deviceTypeList"] != ["watch"]):
                    raise BandError("INVALID_PACKAGE")
        return blob
    except (BadZipFile, KeyError, OSError, ValueError, TypeError) as error:
        raise BandError("PACKAGE_UNAVAILABLE") from error


def block_count(length: int) -> int:
    return (length + 26 + CHUNK_SIZE - 1) // CHUNK_SIZE


def dry_run(*,preview=False) -> dict:
    length = len(verified_bundle(preview=preview))
    return dict(package=PACKAGE, release=None if preview else "V"+RELEASE, version=PREVIEW_VERSION if preview else VERSION, size=length, blocks=block_count(length),
                sha256=PREVIEW_PIN if preview else PIN, writes=False, radio=False, mode="dry-run")
