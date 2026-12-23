"""Offline wake-word longevity checks, using only generated signals in RAM.

No device, account, profile, web host, recording, speaker or dial functions.
Use the same 100 ms chunks as the station. This is an accelerated detector
check, not a measurement of actual microphone use or call latency.
"""
from __future__ import annotations
import json
import math
import os
import sys

B=1600
WARM=21
IDLE=17941
WORDS=("你好星眸","你好星星")


def plan(quick=False):
    if type(quick) is not bool:raise ValueError('Invalid plan')
    for noise,sid in enumerate((26,35,14)):
        for mode in (False,True):
            for i in (0,1):
                yield dict(word=i,sid=sid,strict=mode,noise=noise,seed=11+4*noise+2*mode+i)
            if quick:return


def voice(tts,text,speaker):
    from scipy.signal import resample_poly
    import numpy as np
    gen=tts.generate(text,sid=speaker,speed=1.)
    if gen.sample_rate!=24000:raise ValueError('Needs 24 kHz test model')
    data=resample_poly(np.asarray(gen.samples,dtype='float64'),2,3)
    out=np.pad(data,(0,16000+(-len(data))%B))
    return out*min(.8/(np.max(abs(out))+1e-7),1.)


def block(wave,at,kind,seed):
    import numpy as np
    if kind==0:
        if wave is None:return bytes(2*B)
        y=wave
    else:
        rng=np.random.default_rng(seed+at%100000*133)
        phase=(np.arange(B,dtype=np.float64)+at*B)/16000
        hum=np.sin(2*np.pi*100*phase)+.56*np.sin(2*np.pi*510*phase)
        y=(rng.normal(size=B)+.4*hum)*.0018
        if kind==2:
            y*=1.5+.45*math.sin(.12*at)
            if at%77 in (1,5,6,8,40,46):
                y+=rng.normal(size=B)*.027*np.exp(-np.arange(B)/256)
        if wave is not None:y+=wave
    return np.rint(np.clip(y,-1,.9999)*32768).astype('<i2').tobytes()


def trial(det,wav,before,noise,seed):
    if (type(before) is not int or before<0 or type(noise) is not int or noise not in (0,1,2)
            or not len(wav) or len(wav)%B or len(wav)//B+before>=18000):
        raise ValueError('Invalid frame plan')
    steps=len(wav)//B
    det.reset()
    false=0
    marks=[]
    try:
        for i in range(-before,steps):
            buf=block(wav[i*B:(i+1)*B] if i>=0 else None,i,noise,seed)
            if det.feed(buf):
                if i<0:false+=1
                else:marks.append((i+1)*100)
    finally:
        det.reset()
    return dict(false=false,marks=marks,blocks=before+steps)


def compare(quick=False):
    from OrbitDesk.voice.kws import Detector
    from OrbitDesk.qa.repeat_compare import source
    tts=source()
    for case in plan(quick):
        word=WORDS[case["word"]]
        det=Detector(word,strict=case["strict"])
        wave=voice(tts,word[:2]+"，"+word[2:]+"。",case['sid'])
        try:
            warm=trial(det,wave,WARM,case['noise'],case['seed'])
            longer=trial(det,wave,341 if quick else IDLE,case['noise'],case['seed'])
        finally:wave.fill(0)
        yield dict(case,warm=warm,longer=longer,synthetic=True)


def main():
    if sys.argv[1:] not in (['--quick'],['--full']):raise SystemExit('Choose --quick or --full')
    for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[key]='1'
    if os.name=='nt':
        import ctypes as c
        k=c.windll.kernel32
        k.GetCurrentProcess.restype=c.c_void_p
        k.SetPriorityClass.argtypes=[c.c_void_p,c.c_ulong]
        if not k.SetPriorityClass(k.GetCurrentProcess(),0x4000):raise OSError('Priority')
    for result in compare(sys.argv[1]=='--quick'):
        print(json.dumps(result,separators=(',',':')),flush=True)


if __name__=='__main__':main()
