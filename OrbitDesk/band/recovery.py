"""Recovery only within an already authenticated foreground link.

Use arrival times from monotonic(), never an external log or persisted events.
"""
from __future__ import annotations

WAIT = 15
EXPIRE = 20
COOLDOWN = 15 * 60
RECEIPT_MAX_AGE = 20
VERIFY_LIMIT = 60


def held(ack):
    # 'pending' in v8-v15 is a cumulative count of missed callbacks during
    # this foreground phase. A currently pending lamp has light='pending'.
    return (ack.get("event") in ("state", "beat", "light", "resume", "show")
            and ack.get("light")=="held" and ack["frames"]>0 and ack["ok"]>0
            and ack["phase"]>0)


def healthy(ack):
    """Conservative check if this is the only available receipt."""
    return held(ack) and ack["pending"]==0


class HoldEvidence:
    """Require new positive evidence after any missed callback.

    Use consecutive held reports in one phase, with the same cumulative
    timeout/error counters and an increase in both frames and successful
    callbacks. Never extend a run back to the first post-timeout sample.
    """
    def __init__(self):
        self.previous=self.base=None
        self.proven=False

    def observe(self,row,stamp):
        prev,base,prior=self.previous,self.base,self.proven
        self.previous=self.base=None
        self.proven=False
        if not held(row):return False
        self.previous=self.base=(row,stamp)
        if row["pending"]==0:
            self.proven=True
        elif prev and adjacent(prev[0],row,stamp-prev[1]):
            if (base and 0<=stamp-base[1]<RECEIPT_MAX_AGE*1000
                    and 0<=row["ms"]-base[0]["ms"]<RECEIPT_MAX_AGE*1000):
                advanced=row["ok"]>base[0]["ok"] and row["frames"]>base[0]["frames"]
                if not advanced:self.base=base
                self.proven=prior or advanced
        return self.proven


def adjacent(prev, row, elapsed_ms):
    """Consecutive receipts on the same phase with fresh host and device clocks."""
    return (row["phase"] == prev["phase"] and row["seq"] == prev["seq"] + 1
            and all(row.get(k)==prev.get(k) for k in ("v","build","pending","fail","gap"))
            and row["ok"] >= prev["ok"] and row["frames"] >= prev["frames"]
            and 0 <= elapsed_ms < RECEIPT_MAX_AGE * 1000
            and 0 <= row["ms"] - prev["ms"] < RECEIPT_MAX_AGE * 1000)


def failed_step(prev, row, elapsed_ms, first):
    """Allow one adjacent error receipt, only within a single stopped frame.

    A failed lamp request alone is never a trigger or proof of a live app.
    Require a good receipt, a new failed request and a non-exit hide with
    unchanged counters, while both clocks remain close.
    """
    return (prev is not None and prev.get("reason") == 0
            and row.get("event") == ("light" if first else "hide")
            and row.get("reason") == (0 if first else 1)
            and row.get("light") == "failed" and row["pending"] == prev["pending"]
            and row["seq"] == prev["seq"] + 1
            and all(k in row and row[k] == prev.get(k)
                    for k in ("v", "frames", "ok", "phase", "gap"))
            and row.get("build") == prev.get("build")
            and type(prev.get("fail")) is int
            and row.get("fail") == prev["fail"] + int(first)
            and 0 <= elapsed_ms <= 1000 and 0 <= row["ms"] - prev["ms"] <= 1000)



RETURN_LIMIT = 90


class ReturnWindow:
    """Follow the same app through a temporary overlay without issuing commands.

    The sequence in the deployed app is monotonic across onShow. A second
    hide before the first brightness callback is possible. It must never
    extend the initial deadline, reset an action budget or count as a return.
    """
    def __init__(self,hidden,now):
        self.last=hidden,now
        self.bounced=False

    def step(self,row,now):
        previous,then=self.last
        self.last=row,now
        delta=1000*(now-then)
        if (delta<0 or row["seq"]!=previous["seq"]+1 or row.get("reason")!=1
                or any(row.get(k)!=previous.get(k) for k in ("v","build"))):
            return "stale"
        if previous["event"]=="hide":
            if (row["event"]!="resume" or row["phase"]!=previous["phase"]+1
                    or row.get("light")!="pending" or not 0<=row["ms"]<5000 or
                    any(row.get(k)!=0 for k in ("frames","ok","fail","pending"))):
                return "hide"
            return None
        if not adjacent(previous,row,delta):return "stale"
        if row["event"]=="hide":
            if (self.bounced or previous["event"]!="resume" or delta>1500
                    or row["ms"]-previous["ms"]>1500 or row["frames"]>1
                    or row.get("light")!="pending" or row.get("ok")!=0):
                return "hide"
            self.bounced=True
            return None
        if (previous["event"]=="resume" and row["event"]=="light"
                and row["ms"]<1500 and row["frames"]==0 and row["light"]=="held"
                and row["ok"]==1 and row["pending"]==row["fail"]==0):
            # Synchronous brightness callback, before onShow draws frame 1.
            # Do not treat it as either a fault or proof of new animation.
            return None
        if row["event"] not in ("light","state","beat") or not healthy(row):
            return "hide"
        if healthy(previous) and row["frames"]>previous["frames"]:
            return "returned"
        return None

class Recovery:
    def __init__(self, emit, *, observe_only=False):
        if type(observe_only) is not bool:raise ValueError("Invalid return mode")
        self.observe_only=observe_only
        self.window=None
        self.emit = emit
        self.evidence = HoldEvidence()
        self.last = self.lamp = None
        self.pending = None
        self.proving = None
        self.attempt = None

    def cancel(self, reason):
        if self.pending is not None:
            self.pending = None
            self.window=None
            self.emit("recovery_cancelled", reason=reason)

    def failed(self, reason):
        self.cancel(reason)
        if self.proving is not None:
            self.proving = None
            self.emit("recovery_failed", reason=reason)
        return reason

    def observe(self, row, now):
        """Return a stop reason for intentional exit or unsafe transitions."""
        if self.window is not None:
            if row["event"]=="exit" or row.get("reason")==3:return self.failed("exit")
            ended=self.expired(now)
            if ended:return ended
            verdict=self.window.step(row,now)
            if verdict=="returned":
                self.pending=self.window=None
                self.evidence.observe(row,now*1000)
                self.last=row,now
                self.emit("returned",screen_verified=False)
                return None
            return self.failed(verdict) if verdict else None
        self.cancel("new_receipt")
        confirmed = self.evidence.observe(row, now * 1000)
        previous, self.last = self.last, None
        interrupted, self.lamp = self.lamp, None
        if row["event"] == "exit" or row.get("reason") == 3:
            return self.failed("exit")
        if row["event"] == "hide":
            if self.proving is not None:
                return self.failed("hidden_again")
            if interrupted is not None:
                lamp, received = interrupted
                if failed_step(lamp, row, 1000*(now-received), False):
                    previous = interrupted
            if previous is None or row["reason"] != 1 or row.get("light")!=previous[0].get("light"):
                return "hide"
            prev, received = previous
            if not adjacent(prev,row,1000*(now-received)):
                self.emit("recovery_cancelled", reason="stale_or_missing")
                return "hide"
            if self.attempt is not None and now - self.attempt < COOLDOWN:
                self.emit("recovery_cancelled", reason="cooldown")
                return "cooldown"
            self.pending = (row, now)
            if self.observe_only:self.window=ReturnWindow(row,now)
            self.emit("recovery_wait", seconds=RETURN_LIMIT if self.observe_only else WAIT)
            return None
        if not confirmed:
            if previous is not None and self.proving is None:
                prev, received = previous
                if failed_step(prev, row, 1000*(now-received), True):
                    self.lamp = row, now
            return None
        self.last = row, now
        if self.proving is not None and previous is not None:
            prior, received = previous
            changed = (row["phase"] != self.proving["phase"] or
                       row["ms"] < self.proving["ms"] or row["seq"] < self.proving["seq"])
            if (changed and adjacent(prior,row,1000*(now-received))
                    and prior["frames"] < row["frames"]
                    and self.attempt <= received <= now <= self.attempt + VERIFY_LIMIT):
                self.proving = None
                self.emit("recovered", screen_verified=False)
        return None

    def expired(self, now):
        if self.window is not None:
            if not 0<=now-self.pending[1]<RETURN_LIMIT:
                return self.failed("not_returned")
            return None
        if self.proving is not None and now - self.attempt >= VERIFY_LIMIT:
            return self.failed("no_new_frames")
        if self.pending is not None and now - self.pending[1] >= EXPIRE:
            self.cancel("stale")
            return "stale"
        return None

    def reserve(self, now):
        """Called only after the live socket has been drained without a new receipt."""
        if self.observe_only:return False
        if self.pending is None or not WAIT <= now - self.pending[1] < EXPIRE:
            return False
        self.proving, self.attempt = self.pending[0], now
        self.pending = None
        return True
