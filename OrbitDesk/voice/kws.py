"""Offline Mandarin, English and mixed wake-word detection for Dot, with no audio device access.

Feed one continuous 16 kHz mono signed PCM16-LE stream per Detector. Reset
between sessions, after playback or after interruption of the input stream.
The caller controls microphone consent, lifetime and the activation cooldown.
"""

from hashlib import sha256
from . import TOOLS
from functools import lru_cache
from collections import deque
import math
import json
import re


_DIR = TOOLS/"kws-model"
_PREFIX = "-epoch-12-avg-2-chunk-16-left-64.int8.onnx"
# Extracted from the official k2-fsa WenetSpeech 3.3M 2024-01-01 KWS release.
_FILES = {
    "tokens.txt": "72316508d9119696145abc6f1f8cdc46287535c34e5ce7e595f845cb1499cf2e",
    "encoder" + _PREFIX: "dd784973fc9d2fabb3b800d6dcd20fc3b0ca84f8e2415afe54b032878e447f4d",
    "decoder" + _PREFIX: "ed83454004d5bd16d831eaf00adcd181ed7734886aab6ef440f3ffa5aa3cfe3b",
    "joiner" + _PREFIX: "f79760052b87239e325f0567c752ad3130b30d92effb847d4307743c20c59a24",
}
_WORDS = frozenset(("你好咪咪", "你好米米"))
_TABLE_SHA="8fc5d9f5f04251e7d7edc30dbe8eaabafa24c38ae2f598320cf3c1dd365535b1"

@lru_cache(maxsize=1)
def syllables():
    data=(_DIR/"hanzi.json").read_bytes()
    if sha256(data).hexdigest()!=_TABLE_SHA:raise ValueError("PHRASE_TABLE")
    return json.loads(data)

_BI = TOOLS/"kws-bilingual"
_BI_FILES = {
    "tokens.txt":"2d3f32311f9b692b964da3c90e830258d3e78e013cb0c992dbfb15cd5a1a71b0",
    "encoder-epoch-13-avg-2-chunk-16-left-64.int8.onnx":"408bbd740838c42d5bf6d1c5b80b3c88b616c7860b92d980328b5b068c76ae48",
    "decoder-epoch-13-avg-2-chunk-16-left-64.onnx":"63a22dd60f40fff082ac3e09afa507f6787da36df76ded2fbe145fa233e22c21",
    "joiner-epoch-13-avg-2-chunk-16-left-64.int8.onnx":"190d4067b4cc20b72a42a1916e69d92052000fb7051a427ebb1bc72a69207dc1",
}
_PHONE_SHA="9a303b41eb5e429025ab51a0481e0a571a2c26a1aff3f3698d7571928d23a11a"
_NAMES={"CODEX":"K OW1 D EH2 K S","GPT":"JH IY1 P IY1 T IY1","AI":"EY1 AY1",
        "OPENAI":"OW1 P AH0 N EY1 AY1","CHATGPT":"CH AE1 T JH IY1 P IY1 T IY1"}
_LATIN=re.compile("[a-zA-Z]")
@lru_cache(maxsize=1)
def _lexicon():
    raw=(_BI/"phones.txt").read_bytes()
    if sha256(raw).hexdigest()!=_PHONE_SHA:raise ValueError("PHRASE_TABLE")
    return raw

@lru_cache(maxsize=1)
def _bi_tokens():
    raw=(_BI/"tokens.txt").read_bytes()
    if sha256(raw).hexdigest()!=_BI_FILES["tokens.txt"]:raise ValueError("PHRASE_TABLE")
    return frozenset(line.split()[0] for line in raw.decode("utf8").splitlines() if line.strip())

def _english(part):
    word=part.upper()
    if word in _NAMES:return _NAMES[word]
    # The newline delimits whole words. No user text enters a keyword label.
    raw=_lexicon()
    head=b"\n"+word.encode("ascii")+b" "
    pos=raw.find(head)
    if pos<0:raise ValueError("UNKNOWN_PRONUNCIATION")
    start=pos+len(head)
    return raw[start:raw.index(b"\n",start)].decode("ascii")

def _phones(word):
    if not _LATIN.search(word):return " ".join(syllables()[c] for c in word)
    parts=re.findall("[a-zA-Z]+|[\u4e00-\u9fff]",word)
    result=[]
    english=chinese=count=0
    for part in parts:
        if part.isascii():
            phone=_english(part)
            english+=1
            count+=sum(p[-1].isdigit() for p in phone.split())
        else:
            phone=syllables()[part]
            chinese+=1
            count+=1
        result.extend(phone.split())
    if not (1<=english<=6 and 2<=count<=12 and chinese<=8 and len(result)<=40 and set(result)<=_bi_tokens()):
        raise ValueError("UNSUPPORTED_SOUND")
    return " ".join(result)

def supported(word):
    if type(word) is not str or not 1<=len(word)<=40:return False
    if not _LATIN.search(word):
        return 2<=len(word)<=8 and all(c in syllables() for c in word)
    if not re.fullmatch(r"[a-zA-Z\u4e00-\u9fff]+(?: [a-zA-Z\u4e00-\u9fff]+)*",word):return False
    try:return bool(_phones(word))
    except (OSError,KeyError,ValueError):return False


def supported_near(word, near):
    """A competing phrase must have a different pronunciation from every trigger."""
    if not supported(word) or not supported(near):
        return False
    active = _WORDS if word in _WORDS else (word,)
    return _phones(near) not in {_phones(x) for x in active}


def detector_args(options):
    args={}
    if "nearWord" in options:args["near_word"]=options["nearWord"]
    if options.get("strictWake") is True:args["strict"]=True
    if options.get("sensitiveWake") is True:args["sensitive"]=True
    return args


class TailEnergy:
    """Repeated endings only. Look for a final token predicted in silence.

    Both modes reject a repeated ending that has fallen back to a
    steady background following stronger speech. Regular mode also
    checks for a clear drop in both peak and mean power. If timing
    cannot be checked, retain the regular decoder's original result.
    Strict mode still requires positive evidence from the full window.

    Bounded 10 ms power sums without PCM, shared with no other process. The
    power samples are indexed from our stream start. The native decoder may
    independently rebase token time on long runs of blanks.
    """
    def __init__(self,*,strict=True,sensitive=False):
        self.strict=strict
        self.sensitive=sensitive
        self.power=deque(maxlen=140)
        self.clear()

    def clear(self):
        self.power.clear()
        self.count=self.part=self.decoded=self.base=0
        self.partial=0.

    def add(self, samples):
        start=0
        while start<len(samples):
            part=samples[start:start+160-self.part]
            self.partial+=float(part.dot(part))
            start+=len(part)
            self.part+=len(part)
            if self.part==160:
                self.power.append(self.partial)
                self.count+=1
                self.partial=0.
                self.part=0

    def next_segment(self):
        # reset_stream() resets token timestamps at the consumed 32-frame
        # boundary, leaving lookahead and partial samples in the same input.
        self.base=self.decoded

    def _offset(self, timestamp):
        if (type(timestamp) not in (int,float) or not math.isfinite(timestamp)
                or timestamp<=0 or timestamp>self.count/100):
            return None
        tick=self.base+round(100*timestamp)
        if self.decoded-tick>=160:
            # sherpa-onnx 2.0.3 resets the encoder after >1.5 s of blanks.
            # Python omits segment start_time. All resets are on the pinned
            # Zipformer2's 32-frame boundaries, so token phase is retained.
            # A hit requires >1 trailing blanks, i.e. two 40 ms steps.
            # The last symbol is in [end-40, end-12] in 10 ms ticks.
            if tick%4 or abs(self.base+timestamp*100-tick)>.25:return None
            lag=12+(self.decoded-tick-12)%32
            if self.decoded-tick-lag<160:return None
            tick=self.decoded-lag
        at=tick-(self.count-len(self.power))
        return at if at>=32 and at+2<=len(self.power) else None

    def call_sign(self,timings):
        """Accept the recognized name anywhere, including in running speech."""
        if len(timings)<2 or any(type(t) not in (int,float) or not math.isfinite(t)
                                 or t<0 for t in timings):return False
        if round((timings[-1]-timings[0])*100)<12:return False
        return self.evidence(timings[-1],relaxed=True)

    @staticmethod
    def _noise_only(values,at):
        # Estimate the quiet level from the bounded power history. A run of
        # near-steady hiss can pass the relative test when both windows have
        # dropped to background. Require stronger earlier audio as well, so a
        # single impulse, a sustained vowel or missing contrast is not enough.
        final=values[at-6:at+2]
        floor=sorted(values)[len(values)//10]
        if max(final)>floor*1.6 or sum(final)>len(final)*floor*1.35:
            return False
        return sum(p>floor*4 for p in values[:at-6])>=6

    def evidence(self, timestamp,*,relaxed=False):
        # At the most permissive level the native keyword match owns
        # the decision. A quiet trailing vowel, speech before the name
        # or another word straight after it must not veto the match.
        if relaxed:
            return any(self.power)
        at=self._offset(timestamp)
        if at is None:return not self.strict and not self.sensitive
        values=list(self.power)
        if self._noise_only(values,at):return False
        if self.sensitive:
            # With more candidate paths a single strong vowel can produce
            # a second token as it fades. Check the last vowel itself at
            # the decoder timestamp using power already in this callback.
            baseline=values[at-26:at-8]
            vowel=values[at-2:at+5]
            return sum(vowel)>0 and sum(vowel)/len(vowel)>sum(baseline)/len(baseline)*10**(-1.21)
        reference=values[at-32:at-10]
        final=values[at-6:at+2]
        # Compare powers, not amplitudes. Use only samples already available
        # when decoding. No extra block of audio or trailing delay is needed.
        if not self.strict:
            threshold=10**(-1.6)
            return (max(reference)<=0 or max(final)>max(reference)*threshold
                    or sum(final)/len(final)>sum(reference)/len(reference)*threshold)
        before=sum(reference)/len(reference)
        return before>0 and sum(final)/len(final)>before*10**(-1.2)


class NearVeto:
    """Secondary stream for a user-selected distractor. It can only reject.

    The primary grammar stays unchanged. Both streams receive the same
    samples in one callback. A stronger competitor is useful only when
    the primary decoder proposes a wake. Never carry a rejection beyond
    one further decode step or a stream/session reset.
    """
    def __init__(self,spotter,grammar):
        self.spotter=spotter
        self.grammar=grammar
        self.reset()

    def reset(self):
        self.stream=self.spotter.create_stream(self.grammar)
        self.remaining=0

    def observe(self,samples):
        self.stream.accept_waveform(16000,samples)
        while self.spotter.is_ready(self.stream):
            self.spotter.decode_stream(self.stream)
            label=self.spotter.get_result(self.stream)
            self.remaining=max(0,self.remaining-1)
            if label:
                self.remaining=2 if label=="IGNORE0" else 0
                self.spotter.reset_stream(self.stream)

    def rejects(self):
        return self.remaining>0


class Detector:
    """Stateful streaming keyword spotter. Use from a single thread."""

    # Only the explicit, local word test installs this callback. Never pass
    # tokens, amplitudes, raw audio or timestamps to it.
    on_reject=None
    # A separate, optional display callback accepts exactly three labels,
    # only while a live standby lease is processing eligible blocks.
    on_activity=None

    def __init__(self,keyword=None,near_word=None,*,strict=False,sensitive=False):
        import numpy as np
        import sherpa_onnx

        if type(strict) is not bool or type(sensitive) is not bool or (strict and sensitive):
            raise ValueError("INVALID_SETTINGS")
        if keyword is None:keyword="你好星眸"
        if not supported(keyword):raise ValueError("INVALID_WAKE_WORD")
        if near_word is not None and not supported_near(keyword,near_word):
            raise ValueError("INVALID_NEAR_WORD")
        bilingual=bool(_LATIN.search(keyword) or (near_word and _LATIN.search(near_word)))
        model=_BI if bilingual else _DIR
        files=_BI_FILES if bilingual else _FILES
        for name,digest in files.items():
            if sha256((model/name).read_bytes()).hexdigest()!=digest:
                raise ValueError(f"KWS model checksum mismatch: {name}")
        def weights(kind):
            return str(model/next(name for name in files if name.startswith(kind+"-")))
        # Strict is the original single path. Standard retains it and adds
        # the previous wide beam. Sensitive keeps both and adds one path
        # for a softer or shortened address. All share one microphone lease.
        wide=not strict
        self._standard=Detector(keyword,near_word,strict=not sensitive) if wide else None
        file=None if bilingual else {"你好咪咪":"legacy-keywords.txt","你好米米":"legacy-keywords.txt",
              "你好小咪":"hello-xiaomi.txt","小咪你好":"xiaomi-hello.txt"}.get(keyword)
        label="WAKE" if bilingual else keyword
        self.words = _WORDS if file=="legacy-keywords.txt" else frozenset((label,))
        self._repeated=all(w[-2]==w[-1] for w in self.words)
        # If an explicit competing phrase is set, require its full context.
        # Otherwise use the same nickname as the settings page. A greeting
        # must leave at least two syllables. Other names may use the last two.
        self._short=bool(sensitive and not bilingual and near_word is None and
                         len(keyword)>=(4 if keyword.startswith("你好") else 3))
        self._tail=TailEnergy(strict=False,sensitive=wide) if self._repeated or self._short else None
        self.extra=None
        veto_grammar=None
        if file is None:
            # Only allowlisted phonemes go to the encoder. The model requires
            # a base file. Its non-waking entry is never accepted as a trigger.
            file="base.txt"
            if bilingual and any(not set(_phones(w).split())<=_bi_tokens() for w in (keyword,near_word) if w):
                raise ValueError("INVALID_WAKE_WORD")
            phones=_phones(keyword)
            self.extra=phones+" @"+label
            if bilingual:
                # The primary label is constant. Add only known acoustic
                # competitors, never a second nickname or a command.
                distractor=None
                if phones.endswith(" D AA1 T"):
                    mixed=any(not ch.isascii() for ch in keyword)
                    prefix=phones[:-7]
                    if mixed:self.extra+="/"+prefix+"D AO1 T @WAKE"
                    distractor=prefix+("D AO1 G" if mixed else "D AH1 K")
                elif phones.endswith(" M IY1 M IY0"):
                    distractor=phones[:-len("M IY1 M IY0")]+"M IH1 N IY0"
                if distractor and (near_word is None or _phones(near_word)!=distractor):
                    self.extra+="/"+distractor+" :0.1 @IGNORE1"
        if (wide and not sensitive and file=="legacy-keywords.txt" and
                (near_word is None or _phones(near_word)!=_phones("你好秘密"))):
            # Wider search retains more tone variants. Let the decoder
            # reject the frequent fourth-tone collision, never add a wake.
            self.extra=_phones("你好秘密")+" :0.1 @IGNORE1"
        if self._short:
            names=sorted({_phones(w[2:] if w.startswith("你好") else w[-2:]) for w in self.words})
            entries=[p+" :1.65 @CALLSIGN" for p in names]
            self.extra="/".join(([self.extra] if self.extra else [])+entries)
        if near_word is not None:
            # Only validated table tokens enter the grammar. Never accept the
            # second label as an activation. Avoid a duplicate built-in entry.
            if file!="legacy-keywords.txt" or _phones(near_word)!=_phones("你好明明"):
                context=(self.extra+"/" if self.extra else "")+_phones(near_word)
                self.extra=context+" :0.1 @IGNORE0"
                veto_grammar=context+" :1.4 @IGNORE0"
        if not (_DIR / file).is_file():
            raise FileNotFoundError(_DIR / file)
        self._np = np
        self._spotter = sherpa_onnx.KeywordSpotter(
            tokens=str(model/"tokens.txt"),
            encoder=weights("encoder"),
            decoder=weights("decoder"),
            joiner=weights("joiner"),
            keywords_file=str(_DIR / file),
            keywords_score=(1.55 if sensitive else 1.4 if wide else 1.6) if bilingual else (1.78 if sensitive else 1.6),
            keywords_threshold=(0.12 if sensitive else 0.14 if wide else 0.215) if bilingual else (0.185 if sensitive else 0.215 if wide else 0.25),
            num_trailing_blanks=1, max_active_paths=(12 if bilingual else 16) if wide else 8,
            sample_rate=16000, feature_dim=80, num_threads=1, provider="cpu",
        )
        self._stream=self._new_stream()
        self._relaxed=sensitive
        self._carry=b""
        self._veto=NearVeto(self._spotter,veto_grammar) if veto_grammar else None

    def _new_stream(self):
        if getattr(self,"extra",None):return self._spotter.create_stream(self.extra)
        return self._spotter.create_stream()

    def reset(self) -> None:
        """Discard all prior audio context, including any partial sample."""
        if getattr(self,"_standard",None) is not None:self._standard.reset()
        if getattr(self,"_tail",None) is not None:self._tail.clear()
        self._stream = self._new_stream()
        if getattr(self,"_veto",None) is not None:self._veto.reset()
        self._carry = b""

    def feed(self, pcm16le_mono_16khz_bytes: bytes) -> bool:
        """Return True once on activation and discard the rest of this block."""
        baseline=getattr(self,"_standard",None)
        if baseline is None:return self._feed(pcm16le_mono_16khz_bytes)
        if baseline.feed(pcm16le_mono_16khz_bytes) or self._feed(pcm16le_mono_16khz_bytes):
            # One trigger owns this block. Do not let the companion emit it
            # again after the call ends, even for split PCM samples.
            self.reset()
            return True
        return False

    @staticmethod
    def _notify(callback,label):
        # A status hint cannot own the input stream or veto a recognition.
        if callback is not None:
            try:callback(label)
            except Exception:pass

    def _feed(self, pcm16le_mono_16khz_bytes: bytes) -> bool:
        data = memoryview(pcm16le_mono_16khz_bytes).cast("B")
        if self._carry:
            data = memoryview(self._carry + data.tobytes())
        end = len(data) & ~1
        self._carry = data[end:].tobytes()
        np = self._np
        tail=getattr(self,"_tail",None)
        veto=getattr(self,"_veto",None)
        for start in range(0, end, 3200):
            block = data[start:min(start + 3200, end)]
            samples = np.frombuffer(block, dtype="<i2").astype(np.float32)
            samples *= 1.0 / 32768.0
            try:
                if (self.on_activity is not None and len(samples)>=160
                        and samples.dot(samples)>=len(samples)*.005**2):
                    self._notify(self.on_activity,"SOUND")
                if tail is not None:tail.add(samples)
                self._stream.accept_waveform(16000, samples)
                if veto is not None:veto.observe(samples)
            finally:
                samples.fill(0)
            while self._spotter.is_ready(self._stream):
                self._spotter.decode_stream(self._stream)
                if tail is None:
                    result = self._spotter.get_result(self._stream)
                else:
                    # Reading a keyword consumes it. Get its label and timing
                    # in a single native call, with no second transcription.
                    tail.decoded+=32
                    record=self._spotter.keyword_spotter.get_result(self._stream)
                    result=record.keyword.strip()
                if result:
                    short=result=="CALLSIGN" and getattr(self,"_short",False)
                    allowed=result in self.words or short
                    reason="SIMILAR" if result=="IGNORE1" or (veto is not None and result=="IGNORE0") else None
                    if tail is not None and allowed:
                        timings=record.timestamps
                        if short:
                            allowed=tail.call_sign(timings)
                        elif getattr(self,"_repeated",True):
                            stamp=timings[-1] if timings else None
                            allowed=tail.evidence(stamp,relaxed=getattr(self,"_relaxed",False))
                        if not allowed:reason="ENDING"
                    if allowed and veto is not None and veto.rejects():
                        allowed=False
                        reason="SIMILAR"
                    if allowed:
                        self.reset()
                        return True
                    # Keep the same feature stream, including unread frames
                    # and any odd byte. Only the consumed hypothesis ends.
                    self._spotter.reset_stream(self._stream)
                    if tail is not None:tail.next_segment()
                    if veto is not None:veto.remaining=0
                    if reason:self._notify(self.on_reject,reason)
                    if not reason and result=="你好明明" and self.words==_WORDS:reason="SIMILAR"
                    if reason:self._notify(self.on_activity,reason)
                    break
        return False
