"""Test the WebMeter stop signal through the real Python child controller."""
from pathlib import Path
import statistics
import time

from OrbitDesk.worker import web


def check():
    exe=Path(__file__).resolve().parents[1]/".build"/"TestMeterStop.exe"
    delays=[]
    for i in range(16):
        pipe=web.Pipe(exe)
        try:
            if pipe.receive()!="READY":raise AssertionError("Fixture was not ready")
            if i%4==0 and pipe.receive()!="SAMPLE":raise AssertionError("Missing periodic sample")
            if i%2:time.sleep(.04)
        finally:
            at=time.perf_counter()
            pipe.close()
            elapsed=round((time.perf_counter()-at)*1000,1)
        if pipe.reader.is_alive() or pipe.proc.returncode or elapsed>900:
            raise AssertionError((pipe.reader.is_alive(),pipe.proc.returncode,elapsed))
        delays.append(elapsed)
    print("Meter EOF checks",len(delays),"median ms",round(statistics.median(delays),1),"max ms",max(delays))


if __name__=="__main__":
    check()
