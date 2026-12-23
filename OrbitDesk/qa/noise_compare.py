"""Matched, synthetic, offline regression for background at repeated endings.

Use with the optional local test voice model. This loads no profile, device
or browser. Neither phrase text nor speech leaves the process. All detectors
receive the same 100 ms blocks as the live keyword station.
"""
from __future__ import annotations
import json
import os
import sys
from OrbitDesk.qa import repeat_compare as rc
from OrbitDesk.qa import wake_compare as wc
from OrbitDesk.voice.kws import Detector,supported
from OrbitDesk.qa.tail_compare import decoder_paths

WORDS=("你好甜甜","你好欢欢","早上好豆豆","你好圆圆")
VOICES=tuple(i for i in range(103) if i not in wc.VOICES+wc.CHECK_VOICES+rc.VOICES)
CHANNELS=("clean","band_noise","room_noise")
COLUMNS=("clips","previous","current","previous_strict","current_strict")


def utterances(word):
    wake=word[:2]+"，"+word[2:]
    return dict(wake=wake,connected=word+"今天星期几",short=wake[:-1],cut=word[:-1])


def detectors(word):
    group=[Detector(word,strict=mode) for mode in (False,False,True,True)]
    # Keep the primary decoder, previous peak/mean checks, timing rules
    # and language model unchanged. Only disable the new background veto.
    for d in group[::2]:
        for path in decoder_paths(d):
            path._tail._noise_only=lambda values,at:False
    return group


def signals(wave,seed,bandpass):
    import numpy as np
    rng=np.random.default_rng(seed)
    clean=np.pad(wave,(3200+seed*827%5120,22400))
    phone=bandpass(clean)
    wet=phone+np.pad(phone[:-113],(113,0))*.15+np.pad(phone[:-533],(533,0))*.20
    n=rng.normal(size=len(clean))
    drift=np.convolve(rng.normal(size=len(clean)),np.ones(13)/13,mode="same")
    for z,noise in ((clean,None),(wet,n),(wet,.24*n+drift)):
        if noise is not None:
            db=(10,14,17,21)[seed%4]
            scale=np.sqrt(np.mean(z*z))/max(1.e-9,np.std(noise))*10**(-db/20)
            z=z+noise*scale
        yield np.rint(np.clip(z,-1,.99994)*32768).astype("<i2")


def add(row,ticks):
    for x,y in ((0,1),(2,3)):
        if ticks[y] and ticks[x]!=ticks[y]:raise AssertionError("New or shifted activation")
    row[0]+=1
    for i,tick in enumerate(ticks,1):row[i]+=int(bool(tick))


def compare(words=WORDS,count=10,progress=None):
    if (type(count) is not int or not 1<=count<=len(VOICES) or type(words) is not tuple
            or not 1<=len(words)<=8 or not all(supported(w) and w[-1]==w[-2] for w in words)
            or len(set(words))!=len(words)):
        raise ValueError("Unsupported set of repeated endings")
    import numpy as np
    from scipy.signal import resample_poly,butter,sosfilt
    filt=butter(4,(300,3400),btype="bandpass",fs=16000,output="sos")
    def bandpass(samples):return sosfilt(filt,samples)
    tts=rc.source()
    groups=[]
    for i,word in enumerate(words):
        models=detectors(word)
        stats={name:{} for name in CHANNELS}
        for j in range(count):
            sid=VOICES[(i*count+j)%len(VOICES)]
            speed=(.89,1.05,.98,1.17,1.1)[(i+j)%5]
            for k,(name,phrase) in enumerate(utterances(word).items()):
                t=tts.generate(phrase+"。",sid=sid,speed=speed)
                if t.sample_rate!=24000:raise ValueError("Need 24 kHz model")
                wave=resample_poly(np.asarray(t.samples,dtype=np.float64),2,3)
                try:
                    for chan,pcm in zip(CHANNELS,signals(wave,2077+773*sid+21*i+13*k,bandpass)):
                        try:
                            ticks=[rc.detect(model,pcm,1600) for model in models]
                            add(stats[chan].setdefault(name,[0]*len(COLUMNS)),ticks)
                        finally:pcm.fill(0)
                finally:wave.fill(0)
            if progress:progress(i,j)
        groups.append(stats)
    return dict(mode="synthetic",columns=COLUMNS,groups=groups)


if __name__=="__main__":
    if sys.argv[1:] not in (["--quick"],["--full"]):raise SystemExit("Choose --quick or --full")
    for env in ("OPENBLAS_NUM_THREADS","OMP_NUM_THREADS","MKL_NUM_THREADS"):os.environ[env]="1"
    print(json.dumps(compare(count=1 if "--quick" in sys.argv else 10),separators=(",",":")))
