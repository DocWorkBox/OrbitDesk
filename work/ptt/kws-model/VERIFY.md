# Dot 本地唤醒词验证

当前模型使用 [sherpa-onnx 中文关键词识别](https://k2-fsa.github.io/sherpa/onnx/kws/pretrained_models/index.html)中的 WenetSpeech 3.3M 2024-01-01 INT8 版。压缩包的 SHA-256 为 `b2f7c89690dc8ce4c6ed6afeab7cd800c36ad1421fb6b6302b4a4b194cf7f35f`，来源为[官方发布页](https://github.com/k2-fsa/sherpa-onnx/releases/tag/kws-models)。加载前核对三个 ONNX 文件、tokens.txt 和汉字读音表。字表只接收程序支持的常用汉字。保留的旧词表用于兼容用户自己选择过的唤醒词。

新用户默认唤醒词为「你好，星眸」。Dot 昵称只用于独立窗口中核对通话对象。两项分别设置。每次更换词语后，新建识别器才能生效。

## 离线检查

在项目根目录执行。第一条使用模拟识别结果和数字静音。第二条需要另备本机 Kokoro 中英文合成模型、NumPy、SciPy 及 sherpa-onnx。可选模型只用于测试，不包含在产品内。全程不使用真实麦克风、扬声器、登录或网络，不保存音频。

~~~powershell
python -B -m unittest OrbitDesk.voice.test_kws -q
python -B -m OrbitDesk.qa.wake_compare --quick
~~~

去掉 `--quick` 后可比较 24 种合成声线，每句各测原音与带噪窄带版本。正例包括完整唤醒词及紧接提问，反例包括易混短语、少最后一字和日常短句。每次比较只输出聚合统计。对照结果不适用于估计真实房间的误触概率。

## 什么会影响实际识别

- 语速、停顿、设备音质和室内回声都会改变识别结果。叠字结尾尤其容易在没说完时触发。
- 易混短语只参与模型竞争，命中时丢弃已识别的上下文。填写与唤醒词发音非常接近的短语可能造成漏听，需分别试读后决定是否保留。
- 检测器不能鉴别说话人。待机只接收所选桌搭的声音，拨号前仍需有效授权、在线设备及匹配的 Dot。通话时暂停本地检测。输入中断后调用 `Detector.reset()`，防止两段不相连的声音拼接触发。
- 实机测试请进入「按键与唤醒」，先用「开麦测试 10 秒」核对。这个测试只在本机运行，不拨号或保存短语。
