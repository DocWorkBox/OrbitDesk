"""Paired synthetic check for the optional competing phrase.

Only local models and generated signals. No account, station, microphone,
speaker, internet or audio files. No phrase or PCM is returned by compare().
"""
from __future__ import annotations
from pathlib import Path
import json
import os
import sys

VOICES=(5,12,23,37,46,56,59,68,73,80,92,99,3,8,21,29,43,50,60,66,71,82,90,98)
CHECK_VOICES=(4,18,20,27,44,51,63,67,79,84,91,102,0,11,30,22,38,54,65,72,77,81,86,95)
ROOT=Path(__file__).resolve().parents[2]/"work"/"ptt"


def compare(word="你好星眸",near="你好星球",count=24,*,strict=False,close="你好星空"):
    if type(count) is not int or not 1<=count<=len(VOICES):
        raise ValueError("invalid number of voices")
    from OrbitDesk.voice import kws as k
    if (type(strict) is not bool or not k.supported_near(word,near) or
            type(close) is not str or (strict and not k.supported_near(word,close))):
        raise ValueError("invalid sample pair")
    import numpy as np
    from scipy.signal import resample_poly, butter, sosfilt
    from OrbitDesk.qa.session import synth_model
    tts=synth_model()
    rng=np.random.default_rng(135)
    engines=(k.Detector(word),k.Detector(word,strict=True) if strict else k.Detector(word,near_word=near))
    voice_filter=butter(4,(300,3400),btype="bandpass",fs=16000,output="sos")

    def degraded(signal,snr):
        y=sosfilt(voice_filter,signal)
        y=y+np.r_[np.zeros(89),y[:-89]]*.18+np.r_[np.zeros(585),y[:-585]]*.22
        y=y/(abs(y).max()+1e-5)
        return y+rng.normal(0,np.sqrt((y**2).mean())*10**(-snr/20),y.shape)

    def hits(detector,raw):
        detector.reset()
        try:
            return int(any(detector.feed(raw[j:j+640]) for j in range(0,len(raw),640)))
        finally:
            detector.reset()

    items={"wake":word[:2]+"，"+word[2:],"follow":word+"你能听到吗",
           "confusable":near[:2]+"，"+near[2:],"short":word[:-1],"control":"现在几点钟"}
    if strict:
        items={"wake":word[:2]+"，"+word[2:],"follow":word+"现在几点了","fragment":word[:-1],
               "similar":near,"control":"小猫你怎么又跑到客厅来了","close":close}
    variant="strict" if strict else "with_competitor"
    speeds=(1.03,.95,1.12,.91) if strict else (1,.92,1.13)
    stats={kind:{"clips":0,"original":0,variant:0,"lost":0,"gained":0} for kind in items}
    for i,sid in enumerate((CHECK_VOICES if strict else VOICES)[:count]):
        for kind,phrase in items.items():
            audio=tts.generate(phrase+"。",sid=sid,speed=speeds[i%len(speeds)])
            wave=resample_poly(np.array(audio.samples,dtype=np.float32),16000,audio.sample_rate)
            signal=np.r_[np.zeros(3200),wave,np.zeros(20000)]
            for y in (signal,degraded(signal,12 if strict and i%3!=2 else 16)):
                pcm=(np.clip(y,-1,.9999)*32768).astype("<i2").tobytes()
                a,b=(hits(d,pcm) for d in engines)
                row=stats[kind]
                row["clips"]+=1;row["original"]+=a;row[variant]+=b
                row["lost"]+=int(a and not b);row["gained"]+=int(b and not a)
    return dict(mode="synthetic",voices=count,stats=stats)


if __name__=="__main__":
    os.environ["OPENBLAS_NUM_THREADS"]=os.environ["OMP_NUM_THREADS"]="1"
    if set(sys.argv[1:])-{"--strict","--quick"}:
        raise SystemExit("Optional arguments: --quick --strict")
    print(json.dumps(compare(count=3 if "--quick" in sys.argv else 24,strict="--strict" in sys.argv)))
