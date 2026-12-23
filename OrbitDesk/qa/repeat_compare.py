"""Offline streaming regression of repeated endings, without any device.

An optional local Kokoro model renders fixed phrases in RAM. The regular
decoder is checked twice on every clip, with and without the power check.
Only counts leave the test. The optional strict engine has its own scoring.
"""
from pathlib import Path
import json
import os
import sys

WORDS=("你好宝宝","你好星星","你好丁丁","你好糖糖","你好花花","你好团团","你好小小","你好小熊熊")
VOICES=tuple(range(2,103,4))


def phrases(word):
    base=word[:2]+"，"+word[2:]
    return (("wake",base),("chain",base+"请说一下现在的时间"),("partial",base[:-1]),
            ("continuation",base[:-1]+"你好"),("near",base[:-1]+"呢"))


def add(stats,kind,offsets):
    original,guarded=offsets[:2]
    if guarded and guarded!=original:
        raise AssertionError("Unexpected new or shifted regular trigger")
    row=stats.setdefault(kind,[0]*(1+len(offsets)))
    row[0]+=1
    for i,ms in enumerate(offsets):row[i+1]+=int(bool(ms))


def source():
    import sherpa_onnx as so
    lib=Path(__file__).resolve().parents[2]/"work"/"dotvoice"/"kokoro-int8-multi-lang-v1_1"
    if not (lib/"model.int8.onnx").is_file():raise RuntimeError("Optional local Kokoro test model missing")
    k=so.OfflineTtsKokoroModelConfig(model=str(lib/"model.int8.onnx"),voices=str(lib/"voices.bin"),
        tokens=str(lib/"tokens.txt"),lexicon=str(lib/"lexicon-zh.txt")+","+str(lib/"lexicon-us-en.txt"))
    model=so.OfflineTtsModelConfig(kokoro=k,num_threads=1,provider="cpu",debug=False)
    config=so.OfflineTtsConfig(model=model,max_num_sentences=1,silence_scale=.2)
    if not config.validate():raise RuntimeError("Missing local model components")
    return so.OfflineTts(config)


def variant(audio,version,seed):
    import numpy as np
    from scipy.signal import resample_poly
    rng=np.random.default_rng(seed)
    w=audio.copy()
    if version:
        w=resample_poly(resample_poly(w,1,2),2,1)[:len(w)]
        shift=433+seed%382
        w[shift:]+=w[:-shift]*.28
    n=round((.23+(seed%20)*.014)*16000)
    sig=np.pad(w,(n,17000))
    if version:
        noise=rng.normal(0,1,len(sig))
        wind=np.convolve(rng.normal(0,1,len(sig)),np.ones(15)/15,mode="same")
        mix=noise*.18+wind
        sig+=mix*(np.sqrt(np.mean(w*w))/np.std(mix))*10**(-(.05*(9+seed%14)))
    return np.rint(np.clip(sig,-1,.99994)*32768).astype("<i2")


def detect(det,arr,chunk):
    det.reset()
    try:
        for off in range(0,len(arr),chunk):
            if det.feed(arr[off:off+chunk].tobytes()):return min(len(arr),off+chunk)
        return 0
    finally:det.reset()


def compare(*,quick=False,strict=False,progress=None):
    if type(quick) is not bool or type(strict) is not bool:raise ValueError("Invalid benchmark options")
    from OrbitDesk.voice.kws import Detector
    from OrbitDesk.qa.tail_compare import decoder_paths
    import numpy as np
    from scipy.signal import resample_poly
    tts=source()
    modes=["clips","original","regular"]+(["strict"] if strict else [])
    groups=[]
    for wi,word in enumerate(WORDS):
        models=[Detector(word),Detector(word)]
        for path in decoder_paths(models[0]):
            path._tail=None
        if strict:models.append(Detector(word,strict=True))
        channels=[{},{}]
        for sid in (VOICES[:1] if quick else VOICES):
            for i,(name,phrase) in enumerate(phrases(word)):
                seed=(sid+1)*500+wi*10+i
                speed=(.84,.96,1.03,1.12,1.23)[(sid+wi)%5]
                generated=tts.generate(phrase,sid=sid,speed=speed)
                if generated.sample_rate!=24000:raise ValueError("Unsupported sample rate")
                audio=resample_poly(np.array(generated.samples,dtype=np.float64),2,3)
                try:
                    for j,stats in enumerate(channels):
                        pcm=variant(audio,j,seed)
                        chunk=(1600,512,960,1280)[seed%4]
                        try:add(stats,name,[detect(m,pcm,chunk) for m in models])
                        finally:pcm.fill(0)
                finally:audio.fill(0)
        groups.append(channels)
        if progress:progress(wi+1)
    return dict(mode="synthetic",columns=modes,channels=["clean","mixed"],groups=groups)


if __name__=="__main__":
    if set(sys.argv[1:])-{"--quick","--strict"}:raise SystemExit("Optional arguments: --quick --strict")
    os.environ["OPENBLAS_NUM_THREADS"]=os.environ["OMP_NUM_THREADS"]="1"
    print(json.dumps(compare(quick="--quick" in sys.argv,strict="--strict" in sys.argv,
        progress=lambda n:print("Group",n,"of",len(WORDS),file=sys.stderr,flush=True))))
