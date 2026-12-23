"""Aggregate brief work/think alternations in RAM. Keep attention and Dot immediate."""


class WorkPace:
    """Merge only the return to thinking during a burst of tool work.

    Call note once per real signal. Polls must never prolong the hold.
    A long-running tool keeps its real working state. All higher-priority
    states, including actions that require attention, clear the hold.
    """
    def __init__(self):
        self.reset()

    def reset(self):
        self.last=None
        self.until=None
        self.streak=0

    def note(self,name,now):
        if name=="working":
            recent=self.last is not None and 0<=now-self.last<20
            self.streak=min(3,self.streak+1) if recent else 1
            self.last=now
            self.until=now+(2.5,10,15)[self.streak-1]
        elif name!="thinking":
            self.reset()

    def choose(self,name,now):
        if self.last is not None and now<self.last:self.reset()
        if name=="thinking" and self.last is not None and now<self.until:
            return "working"
        return name


class WorkFeed:
    """Track observed work changes only, before call and preview priorities.

    The two counters compare the same local samples. They are not numbers of
    transmitted packets. Publish a new immutable pair from the reader thread.
    """
    def __init__(self):
        self.guard=WorkPace()
        self.sample=None
        self.last=None
        self.totals=(0,0)

    @property
    def counts(self):
        raw,shown=self.totals
        return dict(raw=raw,shown=shown)

    def apply(self,job,wall,tick):
        if not job:
            self.guard.reset()
            self.sample=self.last=None
            return None
        sample=(job["state"],job["at"])
        name,at=sample
        if sample!=self.sample:
            # Re-reading an unchanged job from the worker cannot extend it.
            if self.sample and at<self.sample[1]:self.guard.reset()
            self.guard.note(name,tick-(wall-at))
            self.sample=sample
        visible=self.guard.choose(name,tick)
        if self.last:
            raw,shown=self.totals
            self.totals=(raw+int(self.last[0]!=name),shown+int(self.last[1]!=visible))
        self.last=(name,visible)
        # Retain the real timestamp so a held state can never revive a stale job.
        return {"state":visible,"at":at}
