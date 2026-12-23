"""Private command pipes. Only public read-only device data on loopback."""
import os
from pathlib import Path
import subprocess
import sys
import json
import time
import re
import hashlib

FROZEN = getattr(sys,"frozen",False)
HERE = Path(__file__).resolve().parent
APP_DIR=Path(sys.executable).resolve().parent.parent if FROZEN else HERE
if not FROZEN:
    sys.path[:0]=[str(HERE.parent), str(HERE/"band"/".deps")]
if FROZEN or __name__=="__main__":
    os.environ["ORBIT_PACKAGED"]="1"
    from OrbitDesk.localdata import local_data
    try:local_data()
    except (OSError,ValueError):
        if sys.argv[1:] in (["--request"],["--request-progress"]):
            sys.stdout.buffer.write(b'{"ok":false,"error":"LOCAL_STORAGE"}\n')
            sys.exit(0)
        sys.exit(17)

from OrbitDesk import VERSION
from OrbitDesk.band import BandError, dry_run, PACKAGE as PET_PACKAGE, VERSION as PET_VERSION
from OrbitDesk.band.__main__ import execute as band_exec
from OrbitDesk.faces import facepacks
from OrbitDesk.voice import station, web, audio
from OrbitDesk import live, events, wordcheck, docks, localplugin, usbview, dock_battery
from OrbitDesk import observations, releases, buttoncheck

ROOT = web.HOME
SETTINGS = ROOT/"settings.json"
HANDSET = web.HOST/"DotSetup.exe"

class Refused(Exception):pass


def check_desktop(root):
    """Compare the local contents with the installed manifest. No network or repair."""
    try:
        marker=root/"OrbitDesk.package"
        if (root.is_symlink() or root.is_junction() or marker.is_symlink()
                or not marker.is_file() or marker.stat().st_size>1048576):raise ValueError()
        rows=marker.read_text("utf8").splitlines()
        if not 4<=len(rows)<=1800 or rows[0]!="OrbitDesk-Windows-x64":raise ValueError()
        files={}
        for line in rows[1:]:
            entry=re.fullmatch(r"([a-f0-9]{64})  ([^:\\\x00-\x1f]{1,420})",line)
            if not entry:raise ValueError()
            digest,rel=entry.groups()
            if (rel in files or any(part in ("",".","..") or part.rstrip(" .")!=part
                                    for part in rel.split("/"))):raise ValueError()
            files[rel]=digest
        if not {"OrbitDesk.exe","engine/OrbitWorker.exe","ui/index.html"}<=set(files):raise ValueError()
        count=size=0
        def fail(_):raise ValueError()
        for here,dirs,names in os.walk(root,topdown=True,onerror=fail,followlinks=False):
            for name in dirs+names:
                p=Path(here)/name
                if p.is_symlink() or p.is_junction():raise ValueError()
            for name in names:
                p=Path(here)/name
                if p==marker:continue
                expected=files.pop(p.relative_to(root).as_posix(),None)
                if not expected or not p.is_file():raise ValueError()
                count+=1;size+=p.stat().st_size
                if size>340_000_000:raise ValueError()
                with p.open("rb") as f:
                    if hashlib.file_digest(f,"sha256").hexdigest()!=expected:raise ValueError()
        if files:raise ValueError()
        return {"files":count,"size":size}
    except (OSError,ValueError,UnicodeError):raise Refused("DESKTOP_INTEGRITY") from None


def atomic(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".%s.tmp"%os.getpid())
    with tmp.open("x",encoding="utf-8") as f:
        json.dump(obj,f,ensure_ascii=False)
    os.replace(tmp,path)


def read_settings():
    d=web.settings()
    config={"keyword":d["keyword"],"key":d["key"],"autostart":d.get("autostart") is True}
    if "nearWord" in d:config["nearWord"]=d["nearWord"]
    for key in ("reconnect","workEvents","quietStandby","strictWake","sensitiveWake","muteKeyTone","longReplyWait"):
        if d.get(key) is True:config[key]=True
    return config


def validate_settings(args):
    if (set(args)-{"reconnect","workEvents","quietStandby","nearWord","strictWake","sensitiveWake","muteKeyTone","longReplyWait"}!={"keyword","key","autostart"} or type(args["autostart"])!=bool or
            any(type(args.get(k,False)) is not bool for k in ("reconnect","workEvents","quietStandby","strictWake","sensitiveWake","muteKeyTone","longReplyWait")) or
            (args.get("strictWake") and args.get("sensitiveWake")) or
            args["key"] not in web.KEYS or not web.supported_word(args["keyword"])):
        raise Refused("INVALID_SETTINGS")
    if "nearWord" in args and not web.supported_near(args["keyword"],args["nearWord"]):
        raise Refused("INVALID_NEAR_WORD")
    return args


def port_state(sample,key):
    n=sample.get(key)
    checked=sample.get("ok") is True or (key in ("dock_mics","dock_speakers") and audio.ports_only(sample))
    if not checked or type(n) is not int or n<0:return "unknown"
    return ("missing","ready")[n] if n<=1 else "multiple"


def status(scan=False,*,detail=False,export=False):
    devices=[]
    band_error=None
    try:devices=band_exec("discover" if scan else "enumerate",{})["devices"]
    except (BandError,OSError):band_error="RADIO_UNAVAILABLE"
    d={}
    elected=docks.chosen(web.HOME)
    try:
        if elected and docks.configure(web.HOME):d=audio.snapshot()
    except (OSError,ValueError,subprocess.SubprocessError):pass
    listener=station.status()
    voice={k:listener.get(k,0) for k in ("running","state","hits","duplex","output_signal","web","last_result","call_ui_and_audio","reconnects","key_hits","tray_hits","panel_hits","last_trigger")}
    voice["bound"]=web.BIND.is_file()
    voice["attempt"]=station.call_timing(listener.get("attempt"))
    voice["panel_only"]=bool(listener.get("running")) and listener.get("panel_only") is True
    voice["running"]=bool(listener.get("running")) and (voice["panel_only"] or not listener.get("disabled",False))
    inputs,outputs=port_state(d,"dock_mics"),port_state(d,"dock_speakers")
    stamped=listener.get("at")
    recent=voice["running"] and type(stamped) is int and 0<=time.time()-stamped<17
    voice["fresh"]=recent
    if (not export and recent and listener.get("key_event") in ("PLAY_ONLY","PLAY","PAUSE_SEEN","PAUSE")
            and type(listener.get("key_event_at")) is int and 0<=time.time()-listener["key_event_at"]<3600):
        voice["key_event"]=listener["key_event"]
        voice["key_event_at"]=listener["key_event_at"]
        if voice["key_event"] in ("PAUSE","PLAY") and listener.get("key_tone") in ("sent","unavailable"):
            voice["key_tone"]=listener["key_tone"]
    if not export:
        voice["key_test_supported"]=bool(recent and listener.get("key_test_supported") is True)
        voice["local_checks"]=bool(recent and listener.get("local_checks") is True)
        voice["input_available"]=bool(voice["local_checks"] and voice["state"] in station.LOCAL_CHECK_STATES)
        changes=listener.get("wake_updates")
        if recent and type(changes) is int and 0<changes<=99999:voice["wake_updates"]=changes
        voice["dual_ready"]=bool(recent and listener.get("dual_ready") is True and voice["state"]=="LOCAL_KEYWORD"
                                 and listener.get("key_status")=="READY" and listener.get("key_action") in ("call","face")
                                 and not voice["panel_only"] and voice["web"] is True and voice["bound"])
    voice["setup"]=station.setup_timing(listener.get("setup")) if (
        recent and voice["web"] is True and not voice["panel_only"]
        and voice["state"] in ("LOCAL_KEYWORD","BUTTON_READY")) else {}
    voice.update(station.key_summary(listener.get("key_status") if recent else None,listener.get("key_action")))
    limited=audio.ports_only(d)
    online=(limited or audio.valid(d)) and inputs==outputs=="ready"
    # Dot uses the elected physical endpoints. A default role is informational.
    dock={"online":online,"safe":online and not limited and audio.valid_roles(d),
          "suffix":elected,"mic":inputs,"speaker":outputs}
    if not export:
        if online:dock["default_output"]=audio.output_hint(d)
        if not dock["safe"]:voice["dual_ready"]=False
        if online and not dock["safe"]:dock["meter_pending"]=True
    hint=listener.get("hint")
    if (not export and voice["fresh"] and voice["state"]=="LOCAL_KEYWORD" and voice["web"] is True
            and voice["bound"] and not voice["panel_only"] and dock["safe"]
            and type(hint) is str and hint in station.HINTS):
        voice["hint"]=hint
    if detail:dock["usb"]=usbview.safe_display(usbview.snapshot(),export=export)
    if detail and not export and online and elected:
        percent=dock_battery.percent(elected)
        if type(percent) is int and 0<=percent<=100:dock["battery"]=percent
    link=live.info()
    if export:
        for k in ("custom_sha256","gesture","gesture_at","command_stage","command_face","previous_end"):link.pop(k,None)
    linked=link["running"] and link.get("route")=="direct" and link["state"] in ("LINKED","SENT","ACK","RECOVERING")
    result={"appVersion":VERSION,
        "band":{"devices":devices,"authenticated":linked,"installed":linked,"error":band_error,"link":link},
        "dock":dock,
        "voice":voice,"settings":read_settings()}
    if not export:
        result["updates"]=releases.info(ROOT)
        # Unknown port readings do not prove a disconnect. A deliberately
        # paused voice service is idle. Only actual port loss affects the face.
        face=live.call_face(time.time(),listener) if recent else None
        if elected and (inputs in ("missing","multiple") or outputs in ("missing","multiple")):
            face="interrupted"
        if face:voice["expression"]=face
        ended=listener.get("face_ended_at")
        if face=="done" and type(ended) in (int,float) and listener.get("state")!="FACE":
            remaining=live.END_SMILE-(time.time()-ended)
            if 0<remaining<=live.END_SMILE:voice["expression_ms"]=max(1,round(remaining*1000))
        if linked:
            for row in devices:
                if live.session_matches(row.get("device_id"),link):
                    row["live_session"]=True
                    if live.update_matches(row.get("device_id"),link):row["live_update"]=True
        try:result["selected_pack"]=facepacks.Library().preference()
        except (facepacks.Invalid,OSError):result["selected_pack"]=None
    return result


def check_access(args):
    """Two bounded Windows states, without account, device selection or capture."""
    if args:raise Refused("INVALID_ARGUMENTS")
    try:
        probe=subprocess.run([str(web.BASE/"DockWakeInput.exe"),"--check-access"],cwd=web.BASE,
             stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
             creationflags=audio.FLAGS,timeout=6)
        if probe.returncode==0:
            row=re.fullmatch(rb"ORBIT_SETUP_V1 (READY|MISSING|OFF|DISABLED|NO_CLASSIC|UNKNOWN) "
                             rb"(ALLOWED|DENIED_USER|DENIED_SYSTEM|PROMPT|UNKNOWN)\r?\n",probe.stdout)
            if row:return dict(radio=row[1].decode("ascii"),mic=row[2].decode("ascii"))
    except (OSError,subprocess.SubprocessError):
        pass
    return dict(radio="UNKNOWN",mic="UNKNOWN")


def inspect_dot(args):
    """No start, dial or authentication arguments. The muted host returns one code."""
    if args:raise Refused("INVALID_ARGUMENTS")
    if not web.BIND.is_file():raise Refused("NOT_BOUND")
    if not HANDSET.is_file():raise Refused("MISSING_HOST")
    state=station.status()
    if state.get("running") and (state.get("state")!="DOCK_OFFLINE" or state.get("panel_only")):
        raise Refused("STOP_FIRST")
    try:
        proc=subprocess.run([str(HANDSET),"--check-binding"],cwd=HANDSET.parent,
            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
            creationflags=audio.FLAGS,timeout=31)
        return dict(check={0:"verified",4:"busy",5:"invalid",7:"login",8:"mismatch",
                           9:"missing",10:"uncertain",11:"permission",12:"certificate"}.get(proc.returncode,"unavailable"))
    except (OSError,subprocess.SubprocessError):return dict(check="unavailable")


def spawn(which):
    if which=="setupDot":
        if station.running() and web.BIND.exists():raise Refused("STOP_FIRST")
        if not HANDSET.is_file():raise Refused("MISSING_HOST")
        p=subprocess.Popen([str(HANDSET),"--setup"],cwd=HANDSET.parent,stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=audio.FLAGS)
        return {"opened":True}
    if not web.BIND.is_file():raise Refused("NOT_BOUND")
    if web.settings().get("_invalid"):raise Refused("SETTINGS_UNAVAILABLE")
    if station.running():return {"running":True}
    if FROZEN:
        cmd=[sys.executable,"--standby"]
    else:cmd=[sys.executable,"-B",str(HERE/"worker.py"),"--standby"]
    p=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,creationflags=audio.FLAGS)
    for _ in range(25):
        if station.running():return {"running":True}
        if p.poll() is not None:break
        time.sleep(.12)
    raise Refused("START_FAILED")


def band_request(action,query,**kwargs):
    """Translate only errors from the Bluetooth boundary, never from local file operations."""
    try:return band_exec(action,query,**kwargs)
    except TimeoutError:raise BandError("LINK_TIMEOUT") from None
    except OSError:raise BandError("TRANSPORT_ERROR") from None


def resume_updated_pet(result,approval):
    """Re-open only a read-back verified stable update. Never retry the write."""
    if (result.get("authenticated") is not True or result.get("installed") is not True or
            result.get("package")!=PET_PACKAGE or result.get("bundle_version")!=PET_VERSION or
            result.get("installed_version")!=PET_VERSION or result.get("verification")!="version_confirmed"):
        raise Refused("INSTALL_UNVERIFIED")
    # Let Windows release the completed transfer before the foreground session.
    join={k:approval[k] for k in ("device_id","auth_key","confirmed","observe_only") if k in approval}
    try:
        options=dict(join=True)
        # For an update handed over by the same live device, reuse its
        # address-bound resume flow. Windows can still report its own
        # completed transfer as connected. Never extend this to a raw key.
        if (approval.get("pause_current") is True and approval.get("link_after") is True
                and approval.get("confirmed") is True):
            from OrbitDesk.band.windows import saved_address
            try:_,target,_=saved_address(approval["device_id"],approval["auth_key"])
            except BandError:return dict(result,link_pending=True)
            if target is not None:options["resume"]=True
        # A clean transfer already closed its socket. Try immediately. A busy
        # Windows channel may still need the full release window, never a rewrite.
        for delay in (0,1.,2.,3.,4.,4.5,5.):
            if delay:time.sleep(delay)
            try:
                outcome=live.start(join.copy(),**options)
            except BandError as exc:
                if str(exc)=="DEVICE_BUSY":continue
                break
            view=outcome.get("link") or {}
            if (outcome.get("authenticated") is True and outcome.get("installed") is True and
                    view.get("running") is True and view.get("route")=="direct" and
                    view.get("state") in ("LINKED","SENT","ACK")):
                return dict(result,link=view)
            break
    except (OSError,ValueError,subprocess.SubprocessError):
        pass
    finally:join.clear()
    return dict(result,link_pending=True)


def dispatch(action,args,*,progress=None):
    # The v15 route is available only in source-mode regression tests.
    if action in ("previewBand","verifyPreview") and getattr(sys,"frozen",False):
        raise Refused("UNKNOWN_ACTION")
    if not isinstance(args,dict):raise Refused("INVALID_ARGUMENTS")
    if action=="devices":
        if args:raise Refused("INVALID_ARGUMENTS")
        return observations.devices(dict(status(detail=True),ok=True))
    if action in ("status","scan"):
        if args and (set(args)!={"detail"} or type(args["detail"]) is not bool):
            raise Refused("INVALID_ARGUMENTS")
        return status(action=="scan",detail=args.get("detail",False))
    if action=="releaseInfo":
        if args:raise Refused("INVALID_ARGUMENTS")
        return releases.info(ROOT)
    if action=="saveRelease":
        if set(args)!={"auto"} or type(args["auto"]) is not bool:raise Refused("INVALID_ARGUMENTS")
        return {"updates":releases.save(ROOT,args["auto"])}
    if action in ("checkRelease","autoRelease"):
        if args:raise Refused("INVALID_ARGUMENTS")
        listener=station.status()
        if listener.get("running") and listener.get("state") not in ("LOCAL_KEYWORD","BUTTON_READY","OFF"):
            raise Refused("BUSY")
        return {"updates":releases.check(ROOT,background=action=="autoRelease")}
    if action=="checkAccess":return check_access(args)
    if action=="dockHistory":
        if (set(args)!={"suffix"} or type(args["suffix"]) is not str or
                not docks.SUFFIX.fullmatch(args["suffix"])):raise Refused("INVALID_ARGUMENTS")
        from OrbitDesk import dock_history
        target=args["suffix"]
        if docks.chosen(web.HOME)!=target or docks.configure(web.HOME,strict=True)!=target:
            raise Refused("DOCK_CHANGED")
        info=dock_history.inspect(target)
        if docks.chosen(web.HOME)!=target:raise Refused("DOCK_CHANGED")
        return info
    if action=="bandHistory":
        if (set(args)!={"device_id"} or type(args["device_id"]) is not str or
                not re.fullmatch("[0-9a-f]{16}",args["device_id"])):
            raise Refused("SELECT_DEVICE")
        from OrbitDesk.band import link_history
        return link_history.inspect(args["device_id"])
    if action=="listDocks":
        if args:raise Refused("INVALID_ARGUMENTS")
        return {"docks":docks.options()}
    if action=="selectDock":
        return docks.select(web.HOME,args,web.BIND.is_file,atomic)
    if action in ("reconnect","start","setupDot","inspectDot"):
        if not docks.chosen(web.HOME):raise Refused("CHOOSE_DOCK")
        if not docks.configure(web.HOME,strict=True):raise Refused("DOCK_CHANGED")
    if action=="inspectDot":return inspect_dot(args)
    if action=="verifyPackage":return dry_run()
    if action=="verifyPreview":return dry_run(preview=True)
    if action=="syncPack":return live.publish(args)
    if action=="cancelSync":return live.cancel_publish()
    if action=="codexConfig":
        if args or not FROZEN:raise Refused("INVALID_ARGUMENTS")
        return {"toml":events.configuration(sys.executable)}
    if action in ("codexPlugin","codexPluginAdd","codexPluginRemove"):
        if not FROZEN:raise Refused("INVALID_ARGUMENTS")
        if action=="codexPlugin":
            if args:raise Refused("INVALID_ARGUMENTS")
            check_desktop(APP_DIR)
            return dict(localplugin.export(ROOT,sys.executable),direct=localplugin.supported(localplugin.default_cli()))
        if set(args)!={"confirmed"} or args["confirmed"] is not True:raise Refused("CANCELLED")
        check_desktop(APP_DIR)
        execute=localplugin.commands(localplugin.default_cli(),ROOT)
        return localplugin.manage(ROOT,sys.executable,"add" if action=="codexPluginAdd" else "remove",execute)
    if action=="verifyDesktop":
        if args:raise Refused("INVALID_ARGUMENTS")
        return check_desktop(APP_DIR)
    if action=="reconnect":
        if args:raise Refused("INVALID_ARGUMENTS")
        error=station.reconnect()
        if error:raise Refused(error)
        return {"requested":True}
    if action=="unbindDot":
        if set(args)!={"confirmed"} or args["confirmed"] is not True:raise Refused("CANCELLED")
        station.ROOT.mkdir(parents=True,exist_ok=True)
        try:
            with station.local.exclusive(station.LOCK):
                folder=web.HOME/"Dot"
                folder.mkdir(exist_ok=True,parents=True)
                old=web.HOME.parent/"OrbitMimi"
                if any(p.is_symlink() or p.is_junction() for p in (folder,old,web.HOME)):raise Refused("IO_ERROR")
                (folder/"unbound").touch()
                for path in (folder/"choice.v3",folder/"choice.v2",old/"mimi.v1"):
                    path.unlink(missing_ok=True)
                return {"bound":False}
        except station.local.Failure:raise Refused("STOP_FIRST") from None
    if action=="settings":
        d=validate_settings(args)
        if read_settings().get("quietStandby",False)!=d.get("quietStandby",False):
            if station.running():raise Refused("STOP_FIRST")
            station.ROOT.mkdir(parents=True,exist_ok=True)
            try:
                with station.local.exclusive(station.LOCK):atomic(SETTINGS,d)
            except station.local.Failure:raise Refused("STOP_FIRST") from None
        else:atomic(SETTINGS,d)
        if d.get("workEvents") is not True and live.WORK.exists():live.WORK.unlink(missing_ok=True)
        return {"settings":d}
    if action in ("setupDot","start"):return spawn(action)
    if action in ("stop","hangup"):
        station.main(action)
        return {}
    if action=="pairLocalBand":
        if live.running():raise Refused("BUSY")
        from OrbitDesk.band import enroll
        return enroll.first_use(args)
    if action=="resumeBand":return live.start(args,join=True,resume=True)
    if action=="connectBand":return live.start(args,join=True)
    if action=="linkBand":return live.start(args)
    if action in ("listPhones","linkPhone") and live.relay is None:raise Refused("UNKNOWN_ACTION")
    if action=="listPhones":
        if args:raise Refused("INVALID_ARGUMENTS")
        return {"phones":live.relay.listing()}
    if action=="linkPhone":return live.start(args,phone=True)
    if action=="unlinkBand":return live.stop()
    if action=="sendFace":return live.preview(args.get("state"))
    if action=="setMotion":
        if set(args)=={"enabled"}:return live.set_motion(args["enabled"])
        if set(args)!={"enabled","level"} or type(args["level"]) is not int:raise Refused("INVALID_ARGUMENTS")
        return live.set_motion(args["enabled"],args["level"])
    if action in ("testFaces","cancelFaces"):
        if args:raise Refused("INVALID_ARGUMENTS")
        return live.test_faces(stop=action=="cancelFaces")
    if action in ("checkBand","installBand","openBand","updateBand","previewBand"):
        resume=action=="updateBand" and args.get("link_after") is True
        pause=resume and args.get("pause_current") is True
        schema={"device_id","auth_key","confirmed"}
        if pause:schema.add("pause_current")
        if resume:
            schema.add("link_after")
            if args.get("observe_only") is True:schema.add("observe_only")
        if set(args)!=schema or args.get("confirmed") is not True:raise Refused("CANCELLED")
        if pause:
            from OrbitDesk.band.windows import saved_address
            saved_address(args["device_id"],args["auth_key"])
            live.pause_for_update(args["device_id"])
        elif resume and live.running():raise Refused("BUSY")
        q=dict(device_id=args["device_id"],auth_key=args["auth_key"],allow_session="SPP",confirm_model="N66")
        if action!="checkBand":q["confirm"]="com.local.orbitpet"
        if action=="previewBand":
            q["preview"]="v15"
            return band_request("preview-update",q,progress=progress)
        if action in ("installBand","updateBand"):
            if pause:
                # The previous link has closed. Wait only on Windows' cached
                # connected flag. No second upload attempt is permitted.
                from OrbitDesk.band.windows import paired_devices
                for check in range(41):
                    if check:time.sleep(.5)
                    try:rows=paired_devices()
                    except OSError:raise BandError("RADIO_UNAVAILABLE") from None
                    if not any(d.identifier==args["device_id"] and d.connected for d in rows):break
                else:raise BandError("UPDATE_RELEASE_TIMEOUT")
            result=band_request("install" if action=="installBand" else "update",q,progress=progress)
            return resume_updated_pet(result,args) if resume else result
        return band_request("check" if action=="checkBand" else "open",q)
    if action=="prompt":return facepacks.run([action])
    if action=="catalog":
        result=facepacks.run([action])
        result["packs"].sort(key=lambda p:facepacks.STOCK_SLOTS.get(p["id"],99))
        return result
    if action in ("frames","choose"):
        identifier=args.get("id","")
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}",identifier):raise Refused("INVALID_ID")
        more=[]
        if action=="frames":
            state=args.get("state","idle")
            if state not in facepacks.STATES:raise Refused("INVALID_STATE")
            more=["--state",state]
        result=facepacks.run([action,identifier,*more])
        if action=="choose" and result.get("selected")==identifier:
            live.stop_sweep_for_selection()
        return result
    if action=="importPack":
        src=Path(args["source"])
        if not src.is_absolute() or str(src).startswith("\\\\"):raise Refused("LOCAL_FILE_REQUIRED")
        return facepacks.run(["import",str(src)])
    if action=="exportDiagnostics":
        d=status(detail=True,export=True)
        d["band"]["devices"]=[{k:x[k] for k in ("paired","connected")} for x in d["band"]["devices"]]
        d["settings"].pop("keyword",None)
        d["settings"].pop("nearWord",None)
        d["dock"].pop("suffix",None)
        return {"report":d}
    raise Refused("UNKNOWN_ACTION")


def upload_notice(out,sent,total):
    """Native progress pipe only. The final JSON result has its own channel."""
    if type(sent) is int and type(total) is int and 0<=sent<=total and 0<total<=2200:
        out.write(f"ORBIT_UPLOAD {sent} {total}\n".encode("ascii"))
        out.flush()


def handle(data,*,progress=None):
    try:
        if not isinstance(data,dict):raise Refused("INVALID_REQUEST")
        return dict(dispatch(data.get("action"),data.get("args",{}),progress=progress),ok=True)
    except (Refused,BandError,docks.Failure,localplugin.Failure) as ex:
        code=str(ex)
        return {"ok":False,"error":code if re.fullmatch("[A-Z_]{2,50}",code) else "FAILED"}
    except facepacks.Invalid:return {"ok":False,"error":"INVALID_PACK"}
    except (KeyError,TypeError,ValueError):return {"ok":False,"error":"INVALID_ARGUMENTS"}
    except OSError:return {"ok":False,"error":"IO_ERROR"}
    except Exception:return {"ok":False,"error":"WORKER_FAILED"}


def main():
    if sys.argv[1:]==["--prepare-desktop"]:
        if not FROZEN:return 2
        from OrbitDesk import desktop_update
        return desktop_update.run(APP_DIR,ROOT,check_desktop,sys.stdin.buffer,sys.stdout.buffer)
    if sys.argv[1:] == ["--owner-window"]:
        # Dedicated, bounded native dialogue. No access via the web dispatcher.
        from OrbitDesk.band.owner import main as owner_window
        return owner_window()
    if sys.argv[1:]==["--panel"]:
        if not FROZEN or not web.BIND.is_file() or not docks.configure(web.HOME,strict=True):return 5
        station.panel()
        return 0
    if sys.argv[1:] in (["--word-test"],["--key-test"]):
        if not docks.configure(web.HOME,strict=True):
            print('{"ok":false,"error":"'+('DOCK_CHANGED' if docks.chosen(web.HOME) else 'CHOOSE_DOCK')+'"}',flush=True)
            return 0
        return wordcheck.check_stdio(sys.stdin.buffer,sys.stdout.buffer,button=sys.argv[1]=="--key-test")
    if sys.argv[1:]==["--mcp"]:
        events.serve(sys.stdin.buffer,sys.stdout.buffer)
        return 0
    if sys.argv[1:]==["--link"]:
        if FROZEN:observations.start_local()
        live.serve(sys.stdin.buffer,sys.stdout.buffer)
        return 0
    if sys.argv[1:]==["--verify-offline"]:
        from OrbitDesk.voice.kws import Detector
        from OrbitDesk.band.transport import _digest
        for word in sorted(web.KWS):
            m=Detector(word)
            if m.feed(bytes(32000)):return 8
        print("KWS_OK",len(web.KWS),"BAND_OK",dry_run()["version"],"PACKS",len(facepacks.run(["catalog"])["packs"]))
        return 0
    if sys.argv[1:] in (["--standby"],["--login"],["--restore-standby"]):
        if not web.BIND.is_file():return 4
        login=sys.argv[1]=="--login"
        if login and not read_settings()["autostart"]:return 0
        if not docks.chosen(web.HOME):return 5
        if FROZEN:observations.start_local()
        station.main("login" if login or sys.argv[1]=="--restore-standby" else "start")
        return 0
    metered=sys.argv[1:]==["--request-progress"]
    if not metered and sys.argv[1:]!=["--request"]:return 2
    raw=sys.stdin.buffer.readline(32769)
    try:payload=json.loads(raw.decode("utf-8-sig")) if len(raw)<=32768 else {}
    except (ValueError,UnicodeError):payload={}
    if metered:
        if type(payload) is not dict or payload.get("action") not in ("installBand","updateBand","previewBand"):
            return 2
        result=handle(payload,progress=lambda n,m:upload_notice(sys.stderr.buffer,n,m))
    else:
        result=handle(payload)
    sys.stdout.buffer.write((json.dumps(result,ensure_ascii=False)+"\n").encode("utf-8"))
    return 0


if __name__=="__main__":sys.exit(main())
