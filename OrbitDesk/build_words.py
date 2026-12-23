"""Generate a local Mandarin syllable table. No account or microphone required."""
from pathlib import Path
import sys
import json
import shutil
import hashlib

base=Path(__file__).resolve().parent
model=base.parent/"work"/"ptt"/"kws-model"
deps=base/".build"/"phrase-tools"
sys.path.insert(0,str(deps))
from pypinyin import Style, lazy_pinyin
import pypinyin

if __name__=="__main__":
    assert pypinyin.__version__=="0.55.0"
    allowed={s.split()[0] for s in (model/"tokens.txt").read_text("utf8").splitlines()}
    mapping={}
    for n in range(0x4e00,0xa000):
        c=chr(n)
        initial=lazy_pinyin(c,style=Style.INITIALS,strict=False)[0]
        final=lazy_pinyin(c,style=Style.FINALS_TONE,strict=False)[0]
        if final in allowed and (not initial or initial in allowed):
            mapping[c]=(initial+" "+final).strip()
    assert len(mapping)>17000
    data=json.dumps(mapping,ensure_ascii=False,separators=(",",":")).encode("utf8")
    (model/"hanzi.json").write_bytes(data)
    shutil.copyfile(deps/"pypinyin-0.55.0.dist-info"/"licenses"/"LICENSE.txt",model/"pypinyin-LICENSE.txt")
    print(len(mapping),"characters",hashlib.sha256(data).hexdigest())
