"""Synthetic Mandarin sensitivity regression. No profiles, audio endpoints, files or calls."""
from __future__ import annotations

import argparse
import json
import os


def compare(*,repeat=False,count=6):
    from OrbitDesk.voice.kws import Detector
    from OrbitDesk.qa.session import synth_model
    from OrbitDesk.qa.wake_compare import CHECK_VOICES
    import numpy as np
    from scipy.signal import butter, resample_poly, sosfilt

    if count not in range(1,len(CHECK_VOICES)+1):
        raise ValueError("count")
    word="你好咪咪" if repeat else "你好星眸"
    examples={"standalone":word, "pause":word[:2]+"，"+word[2:],
              "running":word+"现在几点了", "quiet":word, "short":word[:-1],
              "fragment":word[:2]+"，"+word[2:-1],"near":"你好明明" if repeat else "你好星空",
              "tones":"你好秘密" if repeat else "你好星球",
              "other":"你好小米", "room":"你看这只小猫咪真好看"}
    models=[Detector(word), Detector(word,sensitive=True)]
    tts=synth_model()
    rng=np.random.default_rng(431)
    band=butter(4,(300,3400),btype="bandpass",fs=16000,output="sos")
    rows={}
    for j,speaker in enumerate(CHECK_VOICES[:count]):
        for label,phrase in examples.items():
            speed=(1.04,.93,1.13,.99)[j%4]+(.09 if label=="running" else 0)
            clip=tts.generate(phrase+"。",sid=speaker,speed=speed)
            wave=resample_poly(np.array(clip.samples,dtype=np.float32),16000,clip.sample_rate)
            wav=wave/(abs(wave).max()+1e-5)*(.04 if label=="quiet" else .35)
            direct=np.r_[np.zeros(4800+(j*709)%4100),wav,np.zeros(16000)]
            y=sosfilt(band,direct)
            y=y+np.r_[np.zeros(89),y[:-89]]*.18+np.r_[np.zeros(585),y[:-585]]*.22
            snr=(8,12,16,10)[j%4]
            simulated=y+rng.normal(0,np.sqrt((y**2).mean())*10**(-snr/20),y.shape)
            row=rows.setdefault(label,dict(clips=0,normal=0,sensitive=0,gained=0,lost=0))
            for samples in (direct,simulated):
                pcm=(np.clip(samples,-1,.9999)*32768).astype("<i2").tobytes()
                hits=[]
                for model in models:
                    model.reset()
                    hits.append(any(model.feed(pcm[p:p+3200]) for p in range(0,len(pcm),3200)))
                    model.reset()
                a,b=hits
                row["clips"]+=1
                row["normal"]+=a
                row["sensitive"]+=b
                row["gained"]+=int(b and not a)
                row["lost"]+=int(a and not b)
    return dict(mode="synthetic",voices=count,repeat=repeat,groups=rows)


if __name__=="__main__":
    os.environ["OPENBLAS_NUM_THREADS"]=os.environ["OMP_NUM_THREADS"]="1"
    cli=argparse.ArgumentParser()
    cli.add_argument("--repeat",action="store_true")
    cli.add_argument("--count",type=int,choices=range(1,25),default=6)
    print(json.dumps(compare(**vars(cli.parse_args()))))
