"""One reported pending light, an immediate success and new animation."""
import json
import unittest
from OrbitDesk.band import health
from OrbitDesk.qa import replay


def rows():
    base=dict(v=8,phase=1,reason=0,fail=0,pending=0,gap=0,state="thinking",private="private")
    return [dict(base,monotonic_ms=host,ms=ms,seq=seq,event=event,light=light,ok=ok,frames=frame)
            for host,ms,seq,event,light,ok,frame in (
               (0,7472710,1892,"state","held",2965,40902),
               (2156,7475169,1893,"light","pending",2965,40909),
               (2156,7475193,1894,"light","held",2966,40909),
               (5390,7478607,1895,"state","held",2967,40925))]


def apply(inputs,route="direct",tracker=None):
    counter=tracker or health.Tracker()
    d={"route":route}
    for r in inputs:counter.note_ms(d,r,r["monotonic_ms"])
    return d


class RefreshTests(unittest.TestCase):
    summary=dict(count=1,settle_ms=24,next_ms=3414)

    def test_timing_comes_from_band_not_batched_windows_arrival(self):
        for route in ("direct","phone"):
            for version,build in ((8,None),(9,None),(10,None),(9,11),(10,12),(9,13),(10,14),(10,15)):
                sample=rows()
                for r in sample:
                    r["v"]=version
                    if build:r["build"]=build
                d=apply(sample,route)
                self.assertNotIn("private",json.dumps(d))
                self.assertNotIn("thinking",json.dumps(d))
                for running in (False,True):
                    result=health.view(d,running,6)
                    self.assertEqual(result["refresh_waits"],self.summary)
                    self.assertEqual(result["hides"],0)
                    self.assertEqual(result["missed_callbacks"],0)
                    self.assertEqual(result["recoveries"],0)
                    self.assertEqual(result["incidents"],[])
                    self.assertEqual(result["frame_run_sec"],3 if running else None)
                self.assertEqual(replay.evaluate(sample,history=True)["refresh_waits"],self.summary)

    def test_need_four_adjacent_records_and_follow_up_frames(self):
        sample=rows()
        for i in range(4):
            d=apply(sample[:i]+sample[i+1:])
            self.assertIsNone(health.view(d,False,7)["refresh_waits"])
        for i,value in (
                (0,dict(reason=3)),(0,dict(event="gap")),(0,dict(event="resume")),
                (0,dict(event="hide")),(0,dict(event="exit")),(0,dict(ok=0)),
                (0,dict(frames=0)),(1,dict(phase=2)),(1,dict(seq=1)),
                (1,dict(light="failed")),(1,dict(event="state")),(1,dict(reason=3)),
                (1,dict(pending=1)),(1,dict(ms=0)),(1,dict(gap=10)),
                (2,dict(v=9)),(2,dict(build=11)),(2,dict(light="unsupported")),
                (2,dict(monotonic_ms=2111)),(2,dict(fail=1)),(2,dict(ok=2967)),
                (2,dict(ms=7477669)),(2,dict(frames=40000)),
                (3,dict(light="pending")),(3,dict(frames=40909)),(3,dict(event="exit")),
                (3,dict(monotonic_ms=22156)),(3,dict(ms=7495193))):
            with self.subTest(index=i,change=value):
                changed=rows()
                changed[i].update(value)
                self.assertIsNone(health.view(apply(changed),False,25)["refresh_waits"])

    def test_second_wait_updates_last_without_changing_failure_counters(self):
        s=rows()
        for i,row in enumerate(rows()[1:]):
            s.append(dict(row,monotonic_ms=6000+1000*i,seq=1896+i,frames=41000+10*i,
                          ms=7479000+[0,15,1234][i],ok=2967+i))
        d=health.view(apply(s),False,9)
        self.assertEqual(d["refresh_waits"],dict(count=2,settle_ms=15,next_ms=1219))
        self.assertEqual(d["failed_hides"],0)

    def test_last_hide_reason_is_retained_on_foreground_resumption(self):
        for reason in (1,4,5,6):
            s=[dict(r,phase=3,reason=reason) for r in rows()]
            self.assertEqual(health.view(apply(s),False,6)["refresh_waits"],self.summary)
            s[-1]["reason"]=0
            self.assertIsNone(health.view(apply(s),False,6)["refresh_waits"])
        for reason in (2,3,99):
            s=[dict(r,phase=3,reason=reason) for r in rows()]
            self.assertIsNone(health.view(apply(s),False,6)["refresh_waits"])

    def test_export_whitelists_valid_values(self):
        for raw in (None,True,[],{},dict(count=0),dict(self.summary,count=-1),
                    dict(self.summary,settle_ms=True),dict(self.summary,settle_ms=2500),
                    dict(self.summary,next_ms=20000),dict(self.summary,count=2**54)):
            self.assertIsNone(health.view({"refresh_waits":raw},False,2)["refresh_waits"])
        safe=health.view({"refresh_waits":dict(self.summary,private="not allowed")},False,3)
        self.assertEqual(safe["refresh_waits"],self.summary)

    def test_zero_times_and_nonzero_previous_misses(self):
        case=rows()
        case[2]["ms"]=case[1]["ms"]
        self.assertEqual(health.view(apply(case),False,6)["refresh_waits"]["settle_ms"],0)
        for row in case:row["pending"]=1
        self.assertIsNone(health.view(apply(case),False,6)["refresh_waits"])


if __name__=="__main__":unittest.main()
