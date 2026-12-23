"""Windows acceptance test for two empty per-user app data trees.

Only runs a verified OrbitWorker in request mode. Status may enumerate cached
Windows device records. No connection, scan, call, recording or startup action.
Run with Python 3.12 from a trusted release directory or pass its absolute path.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import mkdtemp

PINS = {"0.24.8": "4941f4044811f8e7678a8c0d3b6d6b81691b6f9134c8c3b451cf44f1d9ee71e0", "0.25.0": "8c504222a4eb046e484f085883e8b2175612da61ab9dfd400a68081a182acd07", "0.25.1": "e676848cc535db95437d7c8dd2f7b7e2ab819df31d92062cf597db67b8c538c2", "0.25.2": "3c4cf101944c230eaf75c2cd88b83b190839397c668c382f3cf7ca7210f7457b", "0.25.3": "efef3725bcf2a78417e7dc6e255c1a07d7bc4a2b206093d93c5212a366e93b48", "0.25.4": "1dc65d5a78c9e70801c5c39dc209b1fc0371974efb68812ac022b3eba5f4f566", "0.26.0": "cefda38f9559d0622c9561f9f83764fd44f5403466d3feedcef89a0445438e5d", "0.26.1": "9efd9ffe42b8ec7fc719581a2852fc7cdfa4bbb3475b712d4b11dc70f6a79396", "0.26.2": "08e2a9e2a63780dc0627b7e0c753dd79da916f662aaf55935646b18d16d8c71c", "0.27.0": "d68d65e7a63f15f3829308d6a5f3498b56c0186ffed1f3ae0a795373499dc9d2", "0.27.1": "529bc3cebbf0edcec4f90871eb8ee9a896da269e57ecdcb911f2656b2876be86", "1.0.0": "c1d4c5487e88bdea4c526f4f64c4f36914145351aeb3a3493a36c35eaa155b96", "1.0.1": "d5a658a9850f6cd3816a821a39b40d7a97263e49dfcd147d0ee1f55dd8fd029f", "1.0.2": "2f70bf5c2a9c76a471d983767d01c88b3fd63937d83a06a15aa219b1ca6f8e99"}


class Failed(Exception):
    pass


def check(condition, label):
    if not condition:
        raise Failed(label)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify(release, manifest_pin):
    marker = release / "OrbitDesk.package"
    check(not marker.is_symlink() and digest(marker) == manifest_pin, "manifest")
    lines = marker.read_text("utf-8-sig").splitlines()
    check(lines[0] == "OrbitDesk-Windows-x64", "manifest-type")
    expected = {}
    for line in lines[1:]:
        h, sep, name = line.partition("  ")
        check(sep and re.fullmatch("[0-9a-f]{64}", h) and name not in expected, "entry")
        expected[name] = h
    total = len(expected)
    check("engine/OrbitWorker.exe" in expected, "missing-worker")
    for folder, dirs, files in os.walk(release):
        base = Path(folder)
        for name in dirs + files:
            path = base / name
            check(not path.is_symlink() and not path.is_junction(), "linked-content")
        for name in files:
            path = base / name
            if path != marker:
                check(expected.pop(path.relative_to(release).as_posix(), None) == digest(path), "content")
    check(not expected, "missing-file")
    return total + 1


def fixture(root, ident):
    base = root / ident
    check(base.parent == root and not base.exists(), "new-profile")
    base.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("ORBIT", "PYTHON", "_PYI", "DOT_"))}
    for key, sub in {"USERPROFILE": "", "HOME": "", "LOCALAPPDATA": "Local", "APPDATA": "Roaming", "TEMP": "Temp", "TMP": "Temp"}.items():
        folder = base / sub
        folder.mkdir(exist_ok=True)
        check(folder.resolve().is_relative_to(root), "profile-path")
        env[key] = str(folder)
    return base, env


def request(exe, profile, settings=None):
    cwd, env = profile
    check(Path(env["LOCALAPPDATA"]) == cwd / "Local", "isolation")
    if settings is None:
        action, args = "status", {}
    else:
        action, args = "settings", settings
    data = (json.dumps(dict(action=action, args=args)) + "\n").encode("ascii")
    result = subprocess.run([str(exe), "--request"], input=data, cwd=cwd, env=env,
        creationflags=subprocess.CREATE_NO_WINDOW, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=50)
    check(result.returncode == 0, "process")
    obj = json.loads(result.stdout.decode("utf-8-sig"))
    check(obj.get("ok") is True, "worker-response")
    return obj


def verify_status(s, version, word):
    check(s["appVersion"] == version, "version")
    if version in ("1.0.0", "1.0.1", "1.0.2"):
        u = s["updates"]
        check(u["repo"] == "DocWorkBox/OrbitDesk" and u["auto"] is False
              and u["due"] is False and u["attempt"] == 0, "release-defaults")
    check(s["settings"] == dict(key="none", keyword=word, autostart=False), "unexpected-settings")
    v = s["voice"]
    check(not v["bound"] and not v["running"] and not v["setup"] and not v["fresh"], "voice")
    b = s["band"]
    check(not b["authenticated"] and not b["installed"] and b["link"]["state"] == "OFF", "band")
    # System discovery can report paired/remembered devices even when this
    # Windows app profile has never had permission to manage a band.
    check(not s["dock"]["suffix"] and not s["dock"]["online"], "elected-dock")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("release", type=Path)
    cli.add_argument("--version", default="1.0.2")
    cli.add_argument("--manifest-sha256", help="Required for an independently verified local rebuild")
    args = cli.parse_args()
    check(os.name == "nt" and sys.version_info >= (3, 12), "windows-python312")
    pin = args.manifest_sha256 or PINS.get(args.version)
    check(pin and re.fullmatch("[0-9a-f]{64}", pin), "pin")
    release = args.release.resolve(strict=True)
    total = verify(release, pin)
    exe = release / "engine" / "OrbitWorker.exe"
    # Deliberately keep the tiny, synthetic profiles for inspection. Never
    # recursively delete user-provided directories.
    parent = Path.cwd().resolve()
    check(not parent.is_relative_to(release), "run-outside-release")
    root = Path(mkdtemp(prefix="profile-test-", dir=parent)).resolve()
    check(root.parent == parent and not root.is_junction(), "new-root")
    a, b = fixture(root, "A"), fixture(root, "B")
    default, first, second = "你好星眸", "你好青禾", "小星你好"
    checks = 0

    def probe(profile, word):
        nonlocal checks
        verify_status(request(exe, profile), args.version, word)
        # Check the synthetic app tree directly. A Windows paired-devices
        # response does not expose the native vault's per-user grant list.
        for folder, dirs, files in os.walk(profile[0] / "Local"):
            base = Path(folder)
            for name in dirs + files:
                path = base / name
                check(not path.is_symlink() and not path.is_junction(), "linked-profile")
            for name in files:
                check((base / name) == profile[0] / "Local" / "OrbitDesk" / "settings.json", "extra-local-data")
        checks += 1

    def configure(profile, word):
        cfg = dict(key="none", keyword=word, autostart=False)
        check(request(exe, profile, cfg)["settings"] == cfg, "save")
        stored = profile[0] / "Local" / "OrbitDesk" / "settings.json"
        check(json.loads(stored.read_text("utf-8")) == cfg, "local-only")

    probe(a, default)
    probe(b, default)
    configure(a, first)
    probe(b, default)
    probe(a, first)
    configure(b, second)
    probe(b, second)
    probe(a, first)
    print(json.dumps(dict(version=args.version, files=total, clean_profiles=2, fresh_worker_checks=checks,
          independent_settings=True, auto_start=False, band_grants=0, dock_selections=0, dot_bindings=0,
          test_scope="same Windows host, isolated app data, no BLE pairing", result="PASS"), ensure_ascii=True))


if __name__ == "__main__":
    try:
        main()
    except Failed as exc:
        print("FAIL:", str(exc))
        raise SystemExit(1)
    except Exception as exc:
        print("FAIL:", type(exc).__name__)
        raise SystemExit(2)
