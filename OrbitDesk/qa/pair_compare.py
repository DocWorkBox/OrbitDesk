"""Run both local keyword modes over the same synthetic speech, without opening a device.

Optional release check. Requires the local Kokoro fixture and SciPy as described in BUILD.md.
No input files are interpreted as speech. Outputs contain totals only.
"""
from contextlib import ExitStack
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from OrbitDesk import worker
from OrbitDesk.voice import kws
from OrbitDesk.qa.session import IDLE, synth_model
from OrbitDesk.qa.repeat_compare import variant

WORDS=("你好星眸","你好星星","你好青禾")
CLOCK=16000


def samples(word):
    return (word,word[:-1],word[:2]+"，"+word[2:]+"现在几点了","今天是周末吗")


def check(word,pcm,strict,near=None):
    if type(strict) is not bool or not kws.supported(word):raise ValueError("word")
    cfg=dict(confirmed=True,keyword=word,strictWake=strict)
    if near is not None:cfg["nearWord"]=near
    # Independent full-clip passes set the reference for a paired pass.
    def baseline(flag):
        det=kws.Detector(word,**kws.detector_args(dict(cfg,strictWake=flag)))
        for start in range(0,len(pcm),1600):
            if det.feed(pcm[start:start+1600].tobytes()):return start//1600+1
        return 0
    chosen,other=baseline(strict),baseline(not strict)
    notices=[]
    blocks=[]
    api=worker.wordcheck
    station=worker.station
    tick=[0]
    def now():return tick[0]/10.
    def feed(det,mark,cancel):
        det.reset()
        try:
            if det.feed(bytes(3200)):raise AssertionError("pre-ready")
            mark.mark("LOCAL_KEYWORD")
            for n in range(100):
                if cancel():raise AssertionError("early stop")
                chunk=pcm[n*1600:n*1600+1600].tobytes()
                blocks.append(n)
                hit=det.feed(chunk)
                if hit:return "KEYWORD"
                tick[0]+=1
            if not cancel():raise AssertionError("late stop")
            return "PAUSED"
        finally:det.reset()
    with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
        home=Path(folder)
        def stub(obj,name,value):
            stack.enter_context(patch.object(obj,name,value))
        def forbidden(*a,**kw):raise AssertionError("live action")
        for name in ("ROOT","LOCK","STATUS","END_CALL"):stub(station,name,home/name)
        stub(station.call,"LOCK",home/"audio")
        stub(station.call,"snapshot",lambda:dict(IDLE))
        stub(station.call,"child",forbidden)
        stub(worker.web,"dial",forbidden)
        stub(worker.web,"Session",forbidden)
        stub(station,"listen",feed)
        actual=api.run(cfg,lambda:notices.append(True),lambda:False,now,compare=True)
        if (home/"STATUS").exists():raise AssertionError("unexpected report")
    if notices!=[True] or len(blocks)!=(chosen or 100):
        raise AssertionError("capture duration changed")
    if not actual.get("ok") or type(actual.get("detected")) is not bool or type(actual.get("alternate")) is not bool:
        raise AssertionError("invalid summary")
    if actual["detected"]!=bool(chosen) or actual["alternate"]!=bool(other and (not chosen or other<=chosen)):
        raise AssertionError("mismatched decoder results")
    if set(actual)-{"ok","detected","alternate","hint"} or actual.get("hint") not in (None,"SIMILAR","ENDING"):
        raise AssertionError("unexpected return data")
    return int(actual["detected"]),int(actual["alternate"])


def run(words=WORDS):
    import numpy as np
    from scipy.signal import resample_poly
    tts=synth_model()
    pairs=[0,0,0,0]
    for i,word in enumerate(words):
        for j,text in enumerate(samples(word)):
            utterance=tts.generate(text+"。",sid=(2+5*i+j)%20,speed=1)
            wave=resample_poly(np.asarray(utterance.samples,dtype=np.float32),CLOCK,utterance.sample_rate)
            for channel in (0,1):
                samples16=variant(wave,channel,2255+i*10+j)
                pad=10*CLOCK-len(samples16)
                if pad<0:raise AssertionError("overlong clip")
                pcm=np.pad(samples16,(0,pad))
                try:
                    for strict in (False,True):
                        a,b=check(word,pcm,strict,"你好星球" if word=="你好星星" else None)
                        pairs[a*2+b]+=1
                finally:pcm.fill(0)
    if not (pairs[0] and pairs[3]):raise AssertionError("not enough distinct controls")
    return {"tests":sum(pairs),"neither":pairs[0],"other_only":pairs[1],
            "selected_only":pairs[2],"both":pairs[3],"microphone":False,"calls":0}


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True))
