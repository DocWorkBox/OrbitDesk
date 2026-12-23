"""Offline smoke test for the frozen account helper. Never request a login."""
import json
from pathlib import Path
import subprocess
import sys


def main():
    if len(sys.argv) != 2:
        raise SystemExit("supply the staged OrbitWorker.exe")
    worker=Path(sys.argv[1]).absolute()
    if (worker.resolve()!=worker or worker.name!="OrbitWorker.exe" or not worker.is_file()
            or worker.parent.name!="engine"):
        raise SystemExit("unexpected worker path")
    for case in (b'{"command":"begin","consent":false,"target":""}\r\n',
                 b'{"command":"review","consent":false,"target":""}\r\n',b''):
        run=subprocess.run([str(worker),"--owner-window"],cwd=worker.parent,
            input=case,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW,timeout=15)
        if run.returncode!=2 or run.stderr or len(run.stdout)>96:
            raise SystemExit("unrecognized owner cancellation")
        try:
            ok=json.loads(run.stdout)=={"event":"failed","error":"CANCELLED"}
        except (ValueError, UnicodeError):
            ok=False
        if not ok:raise SystemExit("unexpected owner IPC response")
    print("OWNER_PIPE_OK declined login, declined comparison, EOF")


if __name__=="__main__":main()
