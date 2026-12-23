"""OrbitDesk child worker. Inputs on stdin, never command-line credentials."""
from __future__ import annotations

import json
import re
import sys

from . import PREVIEW_VERSION, BandError, PACKAGE, dry_run, verified_bundle
from .windows import paired_devices, recall, saved_address


def read_request(stream) -> dict:
    raw = stream.readline(1025)
    if not raw or len(raw) > 1024:
        raise BandError("INVALID_INPUT")
    try:
        obj = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeError) as exc:
        raise BandError("INVALID_INPUT") from exc
    if not isinstance(obj, dict) or not all(isinstance(v, str) for v in obj.values()):
        raise BandError("INVALID_INPUT")
    return obj


def execute(action: str, request: dict, *, stream=None, emit=None, progress=None) -> dict:
    if action in ("dry-run","preview-check"):
        return dry_run(preview=action=="preview-check")
    if action in ("enumerate", "discover"):
        active = action == "discover"
        return {"devices": [d.public() for d in paired_devices(discover=active)], "inquiry": active}
    preview=action=="preview-update"
    if preview and request.pop("preview",None)!=f"v{PREVIEW_VERSION}":
        raise BandError("PREVIEW_REQUIRED")
    if action not in ("check", "install", "open", "update", "preview-update", "link", "face"):
        raise BandError("USAGE")
    callback = None
    if action in ("link", "face"):
        from .link import make_link
        callback = make_link(request.pop("state", "idle"), stream if action == "link" else None, emit)
    if request.keys() - {"device_id", "auth_key", "confirm", "confirm_model", "allow_session"}:
        raise BandError("INVALID_INPUT")
    if not re.fullmatch("[0-9a-f]{16}", request.get("device_id", "")):
        raise BandError("SELECT_DEVICE")
    devices = [d for d in paired_devices() if d.identifier == request["device_id"]]
    one_session = request.get("allow_session") == "SPP"
    if not devices and one_session and "." in request.get("auth_key", ""):
        _, remembered, _ = saved_address(request["device_id"], request["auth_key"])
        if remembered is not None:
            devices = [recall(remembered)]
    if len(devices) != 1:
        raise BandError("DEVICE_NOT_FOUND")
    target = devices[0]
    # Windows fConnected describes the device, not ownership of our RFCOMM
    # service. Only a native, address-bound resume may try the app channel.
    resume=(action=="link" and one_session and getattr(stream,"resume",False) is True
            and getattr(stream,"join",False) is True and callable(getattr(stream,"wait_for_port",None)))
    if target.connected and not resume:
        raise BandError("DEVICE_BUSY")
    nfc = target.model_confirmed or request.get("confirm_model") == "N66"
    if action != "check" and not nfc:
        raise BandError("CONFIRM_MODEL")
    if action != "check" and request.get("confirm") != PACKAGE:
        raise BandError("CONFIRM_" + action.upper())
    if not target.paired and not one_session:
        raise BandError("PAIRING_REQUIRED")
    key, saved, client = saved_address(request["device_id"], request.pop("auth_key", ""))
    if resume and saved is None:
        raise BandError("SAVED_AUTH_UNAVAILABLE")
    if saved is not None and saved.address != target.address:
        raise BandError("DEVICE_CHANGED")
    if action != "check":
        verified_bundle(preview=preview)
    from .transport import run
    redial=(getattr(stream,"wait_for_port",None) if action=="link" and
            getattr(stream,"join",False) is True else None)
    cancel=getattr(stream,"dial_cancelled",None) if action=="link" else None
    return run(target, key, client_id=client, install=action == "install",before_redial=redial,resume=resume,cancel=cancel,
               nfc_confirmed=nfc, allow_session=one_session, launch=action == "open",
               update=action == "update" or preview, preview=preview, link=callback, progress=progress)


def reply(argv, stream) -> dict:
    try:
        if len(argv) != 1:
            raise BandError("USAGE")
        action = argv[0]
        request = read_request(stream) if action in ("check", "install", "open", "update", "preview-update", "face", "link") else {}
        return {"ok": True, **execute(action, request, stream=stream, emit=emit_event)}
    except BandError as ex:
        code = str(ex)
        return {"ok": False, "error": code if re.fullmatch(r"[A-Z0-9_]{2,48}", code) else "FAILED"}
    except TimeoutError:
        return {"ok": False, "error": "TIMEOUT"}
    except OSError:
        return {"ok": False, "error": "TRANSPORT_ERROR"}
    except ImportError:
        return {"ok": False, "error": "DEPENDENCY_MISSING"}
    except Exception:
        return {"ok": False, "error": "INTERNAL_ERROR"}


def emit_event(event: dict):
    print(json.dumps({"ok": True, **event}, ensure_ascii=True, separators=(",", ":")), flush=True)


def main() -> int:
    # A link session reads additional lines from a dedicated worker thread.
    # Use raw FileIO so it cannot hold a buffered reader lock at shutdown.
    source = getattr(sys.stdin.buffer, "raw", sys.stdin.buffer) if sys.argv[1:] == ["link"] else sys.stdin.buffer
    result = reply(sys.argv[1:], source)
    print(json.dumps(result, ensure_ascii=True, separators=(",", ":")), flush=True)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
