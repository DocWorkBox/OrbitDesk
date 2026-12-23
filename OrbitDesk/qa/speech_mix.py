"""Offline end-to-end wake checks. No microphone, device, account, network or recorded files."""
from pathlib import Path
import sys
from functools import lru_cache
import tempfile
import argparse
base=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(base))

def main():
    import sherpa_onnx as so,numpy as np
    from scipy.signal import resample_poly
    from OrbitDesk.voice.kws import Detector
    p=argparse.ArgumentParser()
    p.add_argument("--voices",type=int,nargs="+",default=[0,1,4,6,12])
    p.add_argument("--mode",choices=["normal","strict","sensitive"],default="normal")
    args=p.parse_args()
    d=base/"work"/"dotvoice"/"kokoro-int8-multi-lang-v1_1"
    # The stock synthetic voice dictionary omits these two proper names.
    # These phonemes are only for the independent local speech synthesizer.
    tmp=tempfile.TemporaryDirectory()
    add=Path(tmp.name)/"test-voices.txt"
    add.write_text("mimi m ˈ i m i\nminnie m ˈ ɪ n i\n",encoding="utf8")
    config=so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(
        kokoro=so.OfflineTtsKokoroModelConfig(model=str(d/"model.int8.onnx"),voices=str(d/"voices.bin"),
        tokens=str(d/"tokens.txt"),lexicon=",".join([str(add),str(d/"lexicon-us-en.txt"),str(d/"lexicon-zh.txt")]),
        data_dir=str(d/"espeak-ng-data"),dict_dir=str(d/"dict"),lang="en-us"),num_threads=2,provider="cpu"))
    tts=so.OfflineTts(config)
    print("synth voices",tts.num_speakers,"selected",args.voices,flush=True)
    @lru_cache(maxsize=100)
    def wav(text,sid):
        y=tts.generate(text,sid=sid,speed=1)
        buf=resample_poly(np.array(y.samples,dtype=np.float32),16000,y.sample_rate)
        assert len(buf)>3000 and max(abs(buf))>.01
        return bytes(6400)+(np.clip(buf,-1,.9999)*32768).astype("<i2").tobytes()+bytes(43200)
    def hit(spot,text,sid):
        raw=wav(text,sid)
        spot.reset()
        return any(spot.feed(raw[i:i+3200]) for i in range(0,len(raw),3200))
    terms=[("Hey Mimi","Hey Mimi.","Hey Minnie."),("Hello Dot","Hello Dot.","Hello Duck."),
           ("你好 Dot","你好 Dot。","你好 dog。"),("Hey Dot","Hey Dot.","Hey darling."),("Hello Mimi","Hello Mimi.","Hello Jimmy.")]
    negatives=("Turn on the light.","Hello there.","Hey what is up?","今天天气怎么样。","A little different.")
    for word,positive,similar in terms:
        spot=Detector(word,sensitive=args.mode=="sensitive",strict=args.mode=="strict")
        ok=[hit(spot,positive,sid) for sid in args.voices]
        near=sum(hit(spot,similar,sid) for sid in args.voices)
        wrong=sum(hit(spot,y,sid) for y in negatives for sid in args.voices)
        print(args.mode,word,"correct",sum(ok),"/",len(ok),"near",near,"/",len(ok),"other",wrong,"/",len(negatives)*len(ok),flush=True)
    tmp.cleanup()
    print("done",flush=True)

if __name__=="__main__":main()
