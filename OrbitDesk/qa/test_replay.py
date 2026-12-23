"""Local tracker replay. No radio or app needed."""
import io
import json
import unittest

from OrbitDesk.band.test_health import ack
from OrbitDesk.qa import replay


def sample(at, seq=1, frames=10, **extra):
    return dict(ack(**dict(dict(seq=seq,ms=at+100,frames=frames),**extra)),monotonic_ms=100000+at)


class TestReplay(unittest.TestCase):
    def test_passive_diagnostic_replay_requires_fresh_followup(self):
        def trace(at):
            def make(offset,seq,ms,frames,ok,phase,kind):
                return sample(at+offset,seq,frames,ok=ok,phase=phase,event=kind,reason=int(phase>1 or kind=="hide"),
                              ms=ms,light="held" if ok else "pending",pending=0,fail=0,gap=0,extra="private")
            return [make(0,100,50000,500,15,1,"beat"),
                    make(1000,101,51000,508,16,1,"hide"),
                    make(64000,102,1,0,0,2,"resume"),
                    make(64018,103,18,1,0,2,"hide"),
                    make(64300,104,2,0,0,3,"resume"),
                    make(64320,105,23,1,1,3,"light"),
                    make(69350,106,5050,48,2,3,"beat")]
        rows=trace(0)
        self.assertNotIn("passive",replay.evaluate(rows))
        sim=replay.evaluate(rows,passive=True)["passive"]
        self.assertEqual(sim,dict(windows=1,returned=1,expired=0,cancelled=0,waiting=0,
                                  last_ms=[68350],simulated=True))
        self.assertNotIn("private",str(sim))
        self.assertEqual(replay.evaluate(rows[:-1],passive=True)["passive"]["waiting"],1)
        later=dict(rows[2],monotonic_ms=191000)
        expiry=replay.evaluate([*rows[:2],later],passive=True)["passive"]
        self.assertEqual((expiry["expired"],expiry["returned"],expiry["waiting"]),(1,0,0))
        stopped=replay.evaluate([*rows[:2],dict(rows[2],event="exit",reason=3)],passive=True)["passive"]
        self.assertEqual((stopped["cancelled"],stopped["returned"]),(1,0))
        observed=replay.evaluate([x for i in range(10) for x in trace(i*100000)],passive=True)["passive"]
        self.assertEqual(observed["returned"],10)
        self.assertEqual(observed["last_ms"],[68350]*6)
        with self.assertRaises(ValueError):replay.evaluate(rows,passive=1)

    def test_traffic_separates_observed_counts_and_ignores_private_fields(self):
        rows=[sample(0,521,private="private"),sample(10,522,event="beat"),
              sample(11,523,event="hide",reason=1),sample(23,4,ms=1),sample(24,6,ms=2)]
        self.assertNotIn("traffic",replay.evaluate(rows,history=True))
        data=replay.evaluate(rows,traffic=True)
        self.assertEqual(data["traffic"],[dict(states=1,beats=1,first=521,missing=0,last="hide",ms=111),
                                         dict(states=2,beats=0,first=4,missing=1,last="state",ms=2)])
        self.assertNotIn("private",str(data))
        self.assertEqual(data["phases"],2)
        data=replay.evaluate(rows,traffic=True,history=True)
        self.assertIn("incidents",data)
        self.assertEqual(data["phases"],2)
        with self.assertRaises(ValueError):replay.evaluate(rows,traffic=1)

    def test_short_wait_does_not_reset_volume_and_history_is_bounded(self):
        rows=[]
        for i in range(15):
            rows+=[sample(100*i,7,phase=i+1,ms=20),sample(100*i+1,8,event='light',light='pending',phase=i+1,ms=21),
                   sample(100*i+2,9,event='state',phase=i+1,ms=22)]
        data=replay.evaluate(rows,traffic=True)
        self.assertEqual(data["phases"],15)
        self.assertEqual(len(data["traffic"]),8)
        self.assertEqual(data["traffic"][-1],dict(states=2,beats=0,first=7,missing=0,last="state",ms=22))

    def test_history_is_opt_in_and_limited_to_relative_delays(self):
        rows=[sample(0),sample(85,2,event="light",fail=1,light="failed",code=-212),
              sample(100,3,event="hide",reason=1,fail=1,light="failed",uid="private"),
              sample(15100,4,2,phase=2,ms=13),sample(16200,5,20,phase=2,ms=1150)]
        self.assertNotIn("incidents",replay.evaluate(rows))
        data=replay.evaluate(rows,history=True)
        self.assertEqual(data["incidents"],[dict(kind="hide",offset_ms=100,phase_ms=200,
                            failed_ms=15,code=-212,new_frames_ms=16100)])
        self.assertEqual(data["missed_callbacks"],0)
        self.assertNotIn("private",str(data))
        self.assertNotIn("phase_ms",str(replay.evaluate(rows)))
        rows[1]["code"]="private"
        self.assertNotIn("code",replay.evaluate(rows,history=True)["incidents"][0])

    def test_replays_healthy_progress_without_exposing_other_input(self):
        rows=[sample(0,alias="unrelated test name"),sample(1050,2,11),sample(2000,3,11),
              sample(3600,4,20),sample(3690,5,20,event="hide",reason=1),
              sample(65000,1,1,ms=12),sample(66500,2,2,ms=1012)]
        obj=replay.evaluate(rows)
        self.assertEqual(obj,dict(receipts=7,runs=2,longest_run_ms=3600,hidden=1))
        self.assertNotIn("unrelated",str(obj))
        stream=io.BytesIO(("\n".join(map(json.dumps,rows))+"\n").encode())
        self.assertEqual(obj,replay.evaluate(replay.read(stream)))

    def test_failure_immediately_before_hide_reported_with_band_time(self):
        rows=[sample(0),sample(85,2,event="light",fail=1,light="failed"),
              sample(100,3,event="hide",reason=1,fail=1,light="failed")]
        self.assertEqual(replay.evaluate(rows),dict(receipts=3,runs=0,longest_run_ms=None,
            hidden=1,failed_hides=1,failed_hide_ms=15))

    def test_only_valid_records_and_single_clock(self):
        for invalid in [dict(monotonic_ms=0),dict(monotonic_ms=True),dict(seq=0.2),dict(v=7),
                        dict(event="system-command"),dict(pending=10**18),dict(ms=-1),dict(light={})]:
            with self.assertRaises(ValueError):
                replay.evaluate([sample(0),{**sample(1,2,11),**invalid}])
        for raw in (b"bad\n",b'{"v":8}',b'[]\n',b"1"*4200+b"\n",b""):
            with self.assertRaises(ValueError):
                replay.evaluate(replay.read(io.BytesIO(raw)))

    def test_no_credit_for_held_but_not_progressing(self):
        for field in (dict(event="gap"),dict(ok=0),dict(light="failed"),
                      dict(seq=3),dict(phase=2),dict(ms=21000),dict(pending=1)):
            report=replay.evaluate([sample(0),dict(sample(8000,2,11),**field)])
            self.assertEqual(report['runs'],0)
            self.assertIsNone(report['longest_run_ms'])

    def test_replay_never_joins_two_builds_of_the_same_wire_version(self):
        for wire,release in ((9,11),(10,12)):
            a=sample(0,v=wire,build=release)
            b=sample(1000,2,20,v=wire,build=release,level=148,levelAge=50)
            hidden=sample(2200,3,21,v=wire,build=release,event="hide",reason=1,level=148,levelAge=1250)
            result=replay.evaluate([a,b,hidden])
            self.assertEqual(result,dict(receipts=3,runs=1,longest_run_ms=1000,hidden=1,
                    build=release,level_receipts=2,display_before_hide={"value":148,"seconds":1}))
            for other in (sample(2000,3,33,v=wire),dict(b,build=release+1),
                          dict(b,build=wire),dict(b,build=True),dict(b,build=None),
                          dict(b,levelAge=45001),dict(b,level=-1),dict(b,levelAge=1101),
                          dict(b,level=True),dict(b,level=256)):
                with self.assertRaises(ValueError):replay.evaluate([a,other])
            with self.assertRaises(ValueError):replay.evaluate([dict(sample(0),build=release)])
            with self.assertRaises(ValueError):replay.evaluate([dict(sample(0,v=wire),level=23,levelAge=0)])

    def test_tight_clock_comparisons_after_long_uptime(self):
        prior=829399999
        rows=[sample(prior),sample(prior+19999,2,88)]
        v=replay.evaluate(rows)
        self.assertEqual(v["longest_run_ms"],19999)
        self.assertIsNone(replay.evaluate([sample(prior),sample(prior+20000,2,88)])["longest_run_ms"])


if __name__=="__main__":unittest.main()
