# 星眸桌搭 · 表情创作包

这里有一套可直接导入的原创表情「桃心脉冲」，还有生成同样格式作品的示例和检查工具。所有文件都用于本机创作，表情包内仅含静态 PNG 和清单。

## 试用现成表情

- 在电脑上打开星眸桌搭，进入「表情库 → 导入 ZIP」，选解压后的 `peach-pulse.orbitface`。整个创作包不能作为表情包导入。
- 如果需要离线预览，可查看 `preview-peach.html`。六种状态从左到右依次为待机、思考、工作、等待、完成、中断，可以暂停和逐帧检查。
- 在表情库中选择导入作品即可预览。要放到手环上，请先电脑直连桌宠 v16，点「同步到手环」并单独确认，之后更换合规表情无需再安装应用。v13 只支持三套旧内置表情。传输时保持桌宠在前台，只在回执通过后才确认应用已使用这套素材。

## 发给 Codex

把下方文字连同本目录的 `PROMPT.md` 发给 Codex，将方括号里的内容改成你想要的主题。

> 请在这个目录旁新建一个作品文件夹，按 PROMPT.md 设计一套原创桌搭表情。主题为【我喜欢的主题】。参考 sample 的文件结构和 example.cjs 的几何动画思路，只画眼睛与嘴，不加脸框和装饰。使用全新 ID。请用 facepacks.py 打包验证，生成离线预览，说明是否符合 v16 的帧大小和总量限制。不要覆盖原文件、操作手环或改动真实表情库。

## 自行检查

示例设计位于 `sample`，可在副本上换掉 ID、名称、作者和全部 48 帧。注意磁盘中的图片是竖向 192×490，正向预览才是横向 490×192。表情包校验和预览只需 Python 3.12 标准库。以下命令从解压后的创作包目录运行，首次运行时目标文件均应不存在。

```powershell
python -I -B facepacks.py bundle sample sample-copy.orbitface
python -I -B facepacks.py verify sample-copy.orbitface
python -I -B facepacks.py --library temp-preview import sample-copy.orbitface
python -I -B facepacks.py --library temp-preview preview peach-pulse preview-copy.html
```

检查输出中的 `watch_ready`、`image_bytes` 和 `largest`。建议同时做肉眼检查。不能用体积合格代替真机测试。若以后继续创作，换用新目录和新 ID。工具拒绝覆盖已有作品、脚本、错误方向、超限文件或缺失帧。

绘图示例另需 Node.js 22.2 或更高版本。复制整个创作包，在副本中修改 `example.cjs` 的 `face()` 和 `sprout.py` 的 ID、名称、作者。运行 `python -I -B sprout.py 新作品` 得到目录，再按上面命令打包。预览现成作品和打包不需要 Node.js，无需安装第三方包。
