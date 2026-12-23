"""Address and retry tests with generated speech only. No input devices,
audio output, network, credentials, recordings or transcription.
Run with python -B -m OrbitDesk.qa.address_compare [--quick].
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict


def compare(ids, keywords="你好咪咪"):
    from OrbitDesk.qa.session import synth_model
    from OrbitDesk.voice.kws import Detector
    import numpy as np
    from scipy.signal import resample_poly, butter, sosfilt
    tts=synth_model()
    rng=np.random.default_rng(13391)
    band=butter(3,[260,3450],btype="bandpass",fs=16000,output="sos")
    standard=Detector(keywords)
    sensitive=Detector(keywords,sensitive=True)
    counts=defaultdict(lambda:dict(samples=0,standard=0,sensitive=0,lost=0))
    name=keywords[2:]
    names={"name":name,"full":"你好，"+name,"joined":keywords,
           "hi":"嗨，"+name, "follow":name+"，现在几点了", "single":name[-1],
           "cut":keywords[:-1], "conversation":"听说他们家的小猫"+name+"在睡觉",
           "other":"我们晚上吃什么", "finish":"好了，请结束通话",
           "unrelated":"我告诉你一个秘密", "unclear":"你好明明","room":"我明明已经说过了",
           "mini":"你要迷你版吗"}
    for j,sid in enumerate(ids):
        data={}
        for key,word in names.items():
            wave=tts.generate(word+"。",sid=sid,speed=(.98,1.04,1.10,.93)[j%4])
            y=resample_poly(np.array(wave.samples,dtype=np.float32),16000,wave.sample_rate)
            y=y/(abs(y).max()+1e-7)*.3
            idx=np.flatnonzero(abs(y)>.013)
            if len(idx)<8:raise ValueError("No simulated speech")
            data[key]=y[max(0,idx[0]-800):idx[-1]+600]
        data["soft"]=data["full"].copy()
        data["soft"][-2400:]*=.18
        data["retry"]=np.r_[data["unclear"],data["full"]]
        for group,y in data.items():
            signal=sosfilt(band,np.r_[np.zeros(6900+(j*511)%3400),y,np.zeros(15500)])
            signal+=np.r_[np.zeros(295),signal[:-295]]*.14
            noise=rng.normal(0,(.0016,.003,.002,.0008)[j%4],len(signal))
            raw=(np.clip(signal+noise,-1,.9999)*32768).astype('<i2').tobytes()
            results=[]
            for engine in (standard,sensitive):
                engine.reset()
                try:
                    results.append(any(engine.feed(raw[p:p+3200]) for p in range(0,len(raw),3200)))
                finally:engine.reset()
            a,b=results
            row=counts[group]
            row["samples"]+=1
            row["standard"]+=int(a)
            row["sensitive"]+=int(b)
            row["lost"]+=int(a and not b)
        if any(x["lost"] for x in counts.values()):
            raise RuntimeError("A stronger profile dropped a standard hit")
    return dict(source="synthetic",profiles=["standard","sensitive"],groups=dict(counts))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--quick",action="store_true")
    parser.add_argument("--default",action="store_true")
    opt=parser.parse_args()
    voices=[7,10,16,24,31,39,47,60,72,77,87,94]
    print(json.dumps(compare(voices[:2] if opt.quick else voices,"你好星眸" if opt.default else "你好咪咪")))
