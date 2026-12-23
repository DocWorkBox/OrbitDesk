"""Offline paired resynthesis. No microphone, account, playback or recording.

An optional local Kokoro model generates public test phrases in RAM. Three
disjoint groups of synthetic voices, two signal variants, and 20 ms input
blocks (100 ms for the optional near-phrase comparison). Do not use this as a measured physical device false activation rate.
"""
from __future__ import annotations

import json
import os
import sys
from OrbitDesk.qa.wake_compare import VOICES, CHECK_VOICES, ROOT

BASE="你好宝宝"
NEIGHBOURS=("你好小宝","你好保保","你好宝呀","你好暴雨","这个包包真好看")


def voice_groups():
    other=tuple(i for i in range(103) if i not in set(VOICES+CHECK_VOICES))
    return VOICES[:20],CHECK_VOICES,other[:20]


def phrases(group,word=BASE,controls=NEIGHBOURS):
    similar,homophone,different,near,free=controls
    cases=dict(wake=word[:2]+"，"+word[2:],chain=word+"现在几点了",partial=word[:-1],
               mixed=similar,other="小猫你怎么又跑到客厅来了",close=homophone)
    if group!=1:
        cases.update(nickname="你好吗"+word[2:]+"还没来",quick="你好嘛",different=different,
                     near=near,free=free,cross="我对你好吗明明想喝水")
    if group==2:
        cases.update(wake=word,chain=word[:2]+"，"+word[2:]+"，你听得到吗",partial=word[:2]+"，"+word[2])
    return cases


def decoder_paths(detector):
    """Apply a benchmark control to every path that can trigger the detector."""
    while detector is not None:
        yield detector
        detector=detector._standard


def comparison(word,near,guard):
    from OrbitDesk.voice import kws as k
    if guard:
        # Both sides include the same user-selected competing grammar.
        # Only the second stream is disabled in the baseline decoder.
        engines=[k.Detector(word,near_word=near,strict=choice)
                 for choice in (False,False,True,True)]
        if any(path._veto is None for d in engines for path in decoder_paths(d)):
            raise ValueError("Choose an additional competing pronunciation")
        for baseline in engines[::2]:
            for path in decoder_paths(baseline):
                path._veto=None
        return engines,["clips","normal","normal_guard","strict","strict_guard"]
    engines=[k.Detector(word,strict=choice) for choice in (False,False,True,True)]
    for baseline in engines[::2]:
        for path in decoder_paths(baseline):
            path._tail=None
    return engines,["clips","normal_score","normal_tail","strict_score","strict_tail"]


def compare(word=BASE,controls=NEIGHBOURS,*,count=24,hold=False,guard=False):
    from OrbitDesk.voice import kws as k
    if (type(count) is not int or not 1<=count<=24 or type(hold) is not bool or type(guard) is not bool or
            not k.supported(word) or len(word)!=4 or word[-1]!=word[-2] or
            type(controls) is not tuple or len(controls)!=5 or
            (guard and not k.supported_near(word,controls[3])) or
            any(type(x) is not str or not 1<=len(x)<=18 or
                not all('\u4e00'<=c<='\u9fff' for c in x) for x in controls)):
        raise ValueError('invalid synthetic test parameters')
    import numpy as np
    from scipy.signal import butter, resample_poly, sosfilt
    from OrbitDesk.qa.session import synth_model
    engines,columns=comparison(word,controls[3],guard)
    block=3200 if guard else 640
    filt=butter(4,(300,3400),btype="bandpass",fs=16000,output="sos")

    def hits(det,raw):
        det.reset()
        try:
            return int(any(det.feed(raw[s:s+block]) for s in range(0,len(raw),block)))
        finally:det.reset()

    result=[]
    for group,voices in enumerate(voice_groups()):
        rng=np.random.default_rng(135+group)
        tts=synth_model()
        stats={}
        for j,sid in enumerate(voices[:count]):
            speed=(1.03,.95,1.12,.91)[j%4]
            for kind,phrase in phrases(group,word,controls).items():
                a=tts.generate(phrase+"。",sid=sid,speed=speed)
                wave=resample_poly(np.array(a.samples,dtype=np.float32),16000,a.sample_rate)
                signal=np.r_[np.zeros(3200),wave,np.zeros(20000)]
                y=sosfilt(filt,signal)
                y=y+np.r_[np.zeros(89),y[:-89]]*.18+np.r_[np.zeros(585),y[:-585]]*.22
                y=y/(abs(y).max()+1e-5)
                snr=12 if j%3!=2 else 16
                if group==2:snr=11 if j%2==1 else 18
                sim=y+rng.normal(0,np.sqrt((y**2).mean())*10**(-snr/20),y.shape)
                for channel,data in enumerate((signal,sim)):
                    pad=(j*317+channel*531)%5040+(76800 if hold else 0)
                    raw=bytes(2*pad)+(np.clip(data,-1,.9999)*32768).astype("<i2").tobytes()
                    flags=[hits(d,raw) for d in engines]
                    pairs=((0,1),(2,3))
                    if any(flags[b] and not flags[a] for a,b in pairs):raise AssertionError("extra activation")
                    row=stats.setdefault(kind,[0]*len(columns))
                    stats[kind]=[a+b for a,b in zip(row,(1,*flags))]
        result.append(stats)
        del tts
    return dict(mode="synthetic",prefixed=hold,columns=columns,groups=result)


if __name__=="__main__":
    os.environ["OPENBLAS_NUM_THREADS"]=os.environ["OMP_NUM_THREADS"]="1"
    if set(sys.argv[1:])-{"--quick","--hold","--guard"}:raise SystemExit("Optional arguments: --quick --hold --guard")
    print(json.dumps(compare(count=1 if "--quick" in sys.argv else 24,hold="--hold" in sys.argv,guard="--guard" in sys.argv)))
