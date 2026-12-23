# Offline bilingual wake model

Orbit Desk selects this local model when the requested phrase or optional competing phrase contains English. No microphone data is part of the files.

- [Upstream archive](https://github.com/k2-fsa/sherpa-onnx/releases/download/kws-models/sherpa-onnx-kws-zipformer-zh-en-3M-2025-12-20.tar.bz2) · sherpa-onnx KWS · zh-en 3M (2025-12-20)
- [Model card](https://modelscope.cn/models/pkufool/icefall-kws-zipformer-zh-en-3M-2025-12-20) · [Project](https://github.com/k2-fsa/sherpa-onnx) · [Documentation](https://k2-fsa.github.io/sherpa/onnx/kws/pretrained_models/)
- Archive SHA-256 `68447f4fbc67e70eee3a93961f36e81e98f47aef73ce7e7ca00885c6cd3616a6`
- The encoder and joiner are the upstream int8 variants. The decoder and tokens are unchanged. OrbitDesk/voice/kws.py pins all four hashes. The archive's example sound clips, full dictionaries and other models are excluded.
- [CMUdict](https://github.com/cmusphinx/cmudict) · source cmudict.dict SHA-256 `81917843c7f44ce2b094ac63873c2c7a4cf802040792c455ba3ca406891c3d22`. The original license accompanies this data as CMU-LICENSE.txt.
- To reproduce phones.txt, remove comments beginning with # then split on whitespace. Keep rows whose spelling matches `[a-z]+` and whose nonempty pronunciation contains only tokens in tokens.txt. Uppercase the spelling and keep the first occurrence. Sort by spelling and write one ASCII space between fields, one LF before the first row and one LF after every row. This yields 117493 entries with SHA-256 `9a303b41eb5e429025ab51a0481e0a571a2c26a1aff3f3698d7571928d23a11a`.
