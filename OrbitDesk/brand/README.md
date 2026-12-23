# 星眸桌搭应用图标

原图由内置 ImageGen 生成。黄色头盔和青蓝色眼睛在切换外壳后仍保持一致。图标不指示麦克风、通话或电量状态。程序不会从网络下载图片。

- [透明 PNG 原图](orbit.png) 为 1312 × 1199，保留生成时的透明通道与比例。
- [Windows 图标](OrbitDesk.ico) 包含 16、20、24、28、32、36、40、48、56、60、64、72、96、128、256 像素的 32 位图像。小尺寸保留传统遮罩。256 像素使用 PNG 帧。
- [侧栏标识](orbit-128.png) 与 ICO 的 128 像素帧来自同一尺寸转换。

用 Windows PowerShell 5.1 在项目根目录执行以下命令可重新封装。普通构建直接使用已封装的文件。程序窗口和通知区域从进程的内嵌资源选择尺寸。Windows 资源管理器和开始菜单可从程序的图标资源中提取相同图像。

```powershell
powershell.exe -NoProfile -NonInteractive -File .\OrbitDesk\brand\encode.ps1
```

构建后可用 [图标测试](../qa/test_brand.ps1) 的 `-Portable` 和 `-Installer` 分别指定解压后的目录与安装程序路径。测试会检查五个程序的图标并输出一张原尺寸对照图。

## 生成提示词

```text
Create a production-ready transparent Windows app icon for 星眸桌搭 (Orbit Desk), an app for a cheerful tiny robot desk companion. A single original 2.5D minimalist industrial mascot emblem showing ONLY A HELMET HEAD from the exact straight-on front, no shoulders or body. On a square transparent canvas, one bold smooth silhouette, precious few elements. The outer helmet is a rich bright lightning-yellow injection molded shell with a softly domed crown and slightly tapering rounded lower corners, near-square with width just 1.10 times height. A single narrow satin charcoal black racing stripe centered vertically from the top edge of the crown straight down to the faceplate. The very large faceplate is a simple continuous jet-black horizontal rounded capsule visor inset into the yellow, nearly filling its width, with an extremely subtle dark grey bevel. Inside the visor, two large luminous solid light cyan upright round pill eyes spaced apart, with a very small soft cyan upward curve smile centered low between them. Keep eyes extremely graphic, no pupils, no eyelashes; it must read perfectly at 16px. Purposefully harmonious proportions matching a premium black and blue Chinese smart-home OS icon, very restrained soft studio highlight on the yellow material, clean expertly antialiased edges. Strong graphic vector-like shapes, simplified and tactile. Symmetric centered. Yellow helmet silhouette fills approx 94% of full canvas width. No backdrop, tile, stickers, lettering, markings, numbers, stars, external shadow, props, antennas, ears, text, chromed parts, or extra icons. Alpha transparent around the silhouette. Only one isolated finished icon.
```
