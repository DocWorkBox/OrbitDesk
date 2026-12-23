"""Verify one synthetic first-use receipt across the Python / Windows boundary."""
from __future__ import annotations

from base64 import b64encode
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

from OrbitDesk.band import enroll, windows


def main():
    root = Path(__file__).resolve().parents[1]
    exe = root/".build"/"TestVault.exe"
    if exe.resolve() != exe or not exe.is_file():
        raise RuntimeError("Missing local vault test")
    target = windows.Device(0x020000000009, False, False, False)
    if target.identifier != "a3797f56b5aac020":
        raise AssertionError("Unexpected test device identity")
    with tempfile.TemporaryDirectory(prefix="orbit-synthetic-vault-") as base:
        with patch.object(enroll, "local_data", return_value=Path(base).resolve()):
            enroll.stage(target, bytes(range(16)), "c"*32)
            pending = Path(base)/"OrbitDesk"/"BandGrants"/(target.identifier+".pending")
            data = pending.read_bytes()
            if not (80 <= len(data) <= 4096) or b"000102030405060708090a0b0c0d0e0f" in data:
                raise AssertionError("Expected a protected receipt")
            subprocess.run([str(exe), "--synthetic"], input=b64encode(data)+b"\n",
                           cwd=exe.parent, check=True, timeout=12)
    print("PASS synthetic receipt interoperability")


if __name__ == "__main__":
    main()
