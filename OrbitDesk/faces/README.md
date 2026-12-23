# 星眸桌搭 · 表情库

[离线动画画廊](画廊.html) 可切换八套表情，按桌搭朝向预览。每个状态有八帧，可以暂停或逐帧查看。

| 套装 | ID | 眼睛与嘴的特点 |
|---|---|---|
| 星眸 | `orbit-v8` | 保留最初的蓝眼动画 |
| 橘灯猫 | `amber-cat` | 琥珀猫瞳、弯弯的笑眼 |
| 潮汐像素 | `tidal-byte` | 青蓝色阶梯像素 |
| 萤芽 | `sprout-glow` | 薄荷绿瞳孔和柠檬黄星光 |
| 霓虹故障 | `neon-fault` | 锐角黄粉眼，局部错位、分色与切片 |
| 数字雨 | `code-rain` | 绿色数字沿眼形流动 |
| 星糖大眼 | `luma-pupil` | 柔和立体虹膜与高光 |
| 终端光标 | `prompt-cursor` | 以 `>_` 等字符和闪动光标传递神态 |

![霓虹故障、数字雨、星糖大眼、终端光标，依次为待机、思考、工作、等待、完成、中断](design-sheet.png)
![无框的橘灯猫、潮汐像素、萤芽](refresh.png)

v13 使用手环内原有的三套素材。升级到 v16 后，可通过编号直接选用上面八套。旧「萤芽」示例按文件摘要匹配，程序保留原文件，换用无框内置版。手动选择优先结束轮测。正常通话中，接通前显示等待，Dot 倾听时思考，说话时工作。正常结束短暂显示完成，已确认的异常显示中断。通话以外默认待机。另行开启工作事件或主动预览时可切换表情。

电脑导入只写本机。手环同步需电脑直连，在支持图片缓存的版本上另点「同步到手环」确认。v16 可更换自定义表情，不必为每套表情重装应用。手环仅保留一套自定义缓存。每张 PNG 最多 28 KiB，48 张合计最多 1 MiB。电脑能预览的表情可能超过手环的限制。手机途径不传图。回执只说明应用报告使用了对应表情，不能读回屏幕像素。

[创作包](../creator/README.md) 提供独立示例「桃心脉冲」，ID 与内置表情不同。

## 创作与导入

复制 [Codex 创作提示词](PROMPT.md)，写好主题后交给 Codex。收到 `.orbitface` 文件后先验证，再导入。原创设计请使用新 ID，避免覆盖已有作品。各状态文件名前缀、时间和方向均在提示词中列明。

下列命令在本目录运行。运行时只用 Python 3.12 标准库。可以在子命令之前加 `--library 文件夹`，将本次操作限制在独立的测试库。

```powershell
python -I -B facepacks.py catalog
python -I -B facepacks.py prompt
python -I -B facepacks.py verify .\新作品.orbitface
python -I -B facepacks.py import .\新作品.orbitface
python -I -B facepacks.py choose amber-cat
python -I -B facepacks.py preview amber-cat .\橘灯猫预览.html
python -I -B facepacks.py gallery .\对比.html orbit-v8 amber-cat tidal-byte
python -I -B facepacks.py copy amber-cat .\橘灯猫.orbitface
python -I -B facepacks.py export amber-cat .\新帧目录
python -I -B facepacks.py bundle .\设计目录 .\新套装.orbitface
```

### 桌面程序对接

- 正常命令向标准输出写入单行 UTF-8 JSON。成功返回 `ok=true` 和退出码 0，失败返回 `ok=false`、`error` 和退出码 1。帮助文本可用 `--help` 查看。程序内调用 `facepacks.run(argv)` 时直接返回业务字段，异常请处理 `Invalid` 和 `OSError`。
- `catalog` 返回 `selected`、`packs`、`skipped`。每个包记录 ID、名称、作者、是否内置和规范化后的 SHA-256。验证结果不代表作者身份。
- `frames amber-cat --state idle` 返回 `states`、`labels`、`delays` 三个等长数组，以及 `frames.idle` 下的 8 个 PNG data URL。省略 `--state` 可一次加载六种状态。帧图按顺时针旋转后的竖屏方向存储，桌面横屏预览时逆时针旋转 90°。界面请直接渲染明文名称，不将其拼接为 HTML。
- `choose` 原子更新本地选择并返回 `applied_to_device=false`。`export` 只接受一个全新目录，父目录须已存在。输出 48 张经过验证的 PNG，包含原状态文件名，不会导出清单或可执行文件。
- 默认使用 `%LOCALAPPDATA%\OrbitDesk\faces`。自定义包保存在 `packs`，上限 32 个。关闭桌面程序后可在该目录移除不再需要的自定义包。已选包丢失或损坏时优先回退到星眸。

### 文件约定与验证边界

文件使用无注释 ZIP，条目为 `pack.json` 和 48 张 `frames/{状态}-{序号}.png`。只接受自然顺序的普通 ZIP 文件头，存储或 Deflate 压缩，禁止附加字段、目录项、重名、链接、路径穿越、重解析点和其他文件。附带系统元数据的普通压缩工具可能被拒绝，推荐使用 `bundle` 生成。

清单限制 1 KiB，整包和展开总量分别限制 1.5 MiB，每张 PNG 限制 96 KiB。只接受 192×490、8 位 RGB、非隔行静态 PNG，限定数据块并检查 CRC、解压大小和扫描行滤波参数。包内不允许动画时序和脚本。导入按固定白名单重新打包，不运行任何包内代码。库中每次加载都会重新验证。具体硬件安装空间和签名兼容性需在构建与设备端另行确认。

### 开发与验证

运行 `python -B -m unittest discover -s . -q`。源码树中会与 `work/vela-diag` 的帧图和状态时长逐项核对。开发用 `make_stock.py` 调用 Node.js 22 的 `eye-motion.cjs` 绘制七套原创表情，重建时还需要原始 v8 目录。它不会覆盖已有的同名不同内容文件。发布应用只需 `facepacks.py`、`builtins`、`PROMPT.md` 和 `preview.html`。独立的画廊和设计图可选。
