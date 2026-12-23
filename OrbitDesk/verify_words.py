"""Silent synthetic acceptance lab. No sound devices, network or saved audio."""
import argparse
from pathlib import Path
import sys

BASE=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(BASE))
from OrbitDesk.voice.kws import Detector,supported

def check():
    from scipy.signal import resample_poly
    import numpy as np
    import sherpa_onnx as s
    parser=argparse.ArgumentParser()
    parser.add_argument("words",nargs="*",default=["你好桌搭","你好星眸","你好助手","小星你好","你好青禾","小舟小舟"])
    parser.add_argument("--speakers",type=int,nargs="+",default=[0,1,4,6,12])
    options=parser.parse_args()
    if not all(supported(w) for w in options.words):raise ValueError("unsupported test word")
    d=BASE/"work"/"dotvoice"/"kokoro-int8-multi-lang-v1_1"
    config=s.OfflineTtsConfig(model=s.OfflineTtsModelConfig(
       kokoro=s.OfflineTtsKokoroModelConfig(model=str(d/"model.int8.onnx"),voices=str(d/"voices.bin"),
         tokens=str(d/"tokens.txt"),lexicon=str(d/"lexicon-zh.txt"),data_dir=str(d/"espeak-ng-data"),
         dict_dir=str(d/"dict"),lang="zh"),num_threads=2,provider="cpu"))
    tts=s.OfflineTts(config)
    def test(det,text,sid):
        speech=tts.generate(text+"。",sid=sid,speed=1)
        samples=resample_poly(np.array(speech.samples,dtype=np.float32),16000,speech.sample_rate)
        raw=bytes(6400)+(np.clip(samples,-1,.9999)*32768).astype("<i2").tobytes()+bytes(40000)
        det.reset()
        return any(det.feed(raw[i:i+3200]) for i in range(0,len(raw),3200))
    for word in options.words:
        engine=Detector(word)
        positives=[word,word[:2]+"，"+word[2:]]
        negatives=["今天天气怎么样","下一首歌","你好世界","请帮我查一下"]
        true=sum(test(engine,s,sid) for s in positives for sid in options.speakers)
        false=sum(test(engine,s,sid) for s in negatives for sid in options.speakers)
        print(word,"hits",true,"/",len(positives)*len(options.speakers),"control hits",false,"/",len(negatives)*len(options.speakers),flush=True)

if __name__=="__main__":check()
