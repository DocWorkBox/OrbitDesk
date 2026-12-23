<p align="center">
  <img src="docs/media/orbit-desk.jpg" width="100%" alt="星眸桌搭 Orbit Desk，闪电黄与太空银两款桌搭并排亮起眼睛">
</p>

<h1 align="center">星眸桌搭 · Orbit Desk</h1>

<p align="center">把小米手环 9 NFC 放上多功能桌搭，让你的 Dot 有一双会回应的眼睛。</p>

<p align="center">
  <a href="https://github.com/DocWorkBox/OrbitDesk/releases/download/v1.0.0/OrbitDesk-1.0.0-win64.zip"><b>下载免安装版</b></a>　 · 　
  <a href="https://github.com/DocWorkBox/OrbitDesk/releases/download/v1.0.0/OrbitDesk-Setup-1.0.0-x64.exe">下载安装器</a>　 · 　
  <a href="https://github.com/DocWorkBox/OrbitDesk/releases/latest">最新版本</a>　 · 　
  <a href="OrbitDesk/guides/Start.md">首次设置</a>
</p>

<p align="center">Windows 11 x64　 · 　电脑端 1.0.0　 · 　手环端 V1.0.2　 · 　MIT</p>

## 先听它回答

说出你给 Dot 设的唤醒词，或者短按桌搭的麦克风键。手环在等待接通时露出问号，听你说话时若有所思，回答时亮起进度灯。挂断后，它会笑一下。

<p align="center">
  <a href="https://github.com/DocWorkBox/OrbitDesk/releases/download/v1.0.0/OrbitDesk-Awakened-1080p.mp4"><img src="docs/media/in-action.gif" width="100%" alt="演示片段：唤醒、倾听、回答、切换表情、摇晃微笑。点击下载有声完整版"></a>
</p>

**《Awakened》 · 36.8 秒**　片头是一次真实唤醒录音。上方为无声节选，完整版保留通话回应和音乐。

[小体积 MP4](docs/media/Awakened.mp4)　·　[1080p 有声版](https://github.com/DocWorkBox/OrbitDesk/releases/download/v1.0.0/OrbitDesk-Awakened-1080p.mp4)　·　[4K 有声版](https://github.com/DocWorkBox/OrbitDesk/releases/download/v1.0.0/OrbitDesk-Awakened-4K.mp4)　·　[五张海报](docs/SHOWCASE.md)

## 先让眼睛亮起来

需要一台有蓝牙和 WebView2 运行时的 Windows 11 x64 电脑。手环与底座分别连接，**日常使用无需 AstroBox**。想先试表情，可以稍后再绑定 Dot。

1. **打开星眸**　将免安装 ZIP 完整解压，双击 `OrbitDesk.exe`，进入「总览 → 设置向导」。安装器与免安装版二选一。两者共用当前 Windows 用户的设置。
2. **直连手环**　在「设备连接」从原小米账号导入已绑定的小米手环 9 NFC 版（N66），核对尾号。留意手环上的确认请求。按提示安装内置的「星眸桌宠」并联动。若停在应用列表，点开一次桌宠。**无需另下 RPK，也不用刷固件。**
3. **连接桌搭**　长按底座电源键约 2 秒开机。首次配对时双击电源键，在 Windows 蓝牙中连接音箱，再在星眸中选中它。将普通媒体的默认输出留在显示器或日常音箱。
4. **绑定自己的 Dot**　在「Dot 通话」的独立窗口登录 ChatGPT，打开个人 Dot 并确认绑定。账号须已有 Dot 通话功能。到「按键与唤醒」设好唤醒词，将麦克风键设为「发起通话」，保存并开启待机。

> **第一次连接前**　已激活手环请保留原有绑定。全新手环可能要先用小米运动健康激活。若另一个管理端仍占用连接，先正常断开它。不要为了重试而解绑或恢复出厂。桌宠升级后无法直接降级。Windows 文件未做发行者代码签名，请核对[发布页](https://github.com/DocWorkBox/OrbitDesk/releases/tag/v1.0.0)和[文件摘要](https://github.com/DocWorkBox/OrbitDesk/releases/download/v1.0.0/SHA256SUMS.txt)。

## 让它按你的习惯工作

| 想做什么 | 去哪里 |
| --- | --- |
| 用中文、英文或混合短语唤醒 | 「按键与唤醒」可调三档灵敏度。灵敏档可能接受简称、近音或句中称呼。也能关闭待机麦克风，仅通过按键或托盘呼叫。 |
| 给它换一双眼睛 | 「表情库」内置星眸、橘灯猫、潮汐像素、萤芽、霓虹故障、数字雨、星糖大眼和终端光标。也可以复制[创作提示词](OrbitDesk/faces/PROMPT.md)，自行生成表情包。 |
| 摇一摇让它笑 | 「设备连接 → 手环联动 → 动作互动」开启后，左右摇两下，约 2.4 秒后恢复。开关与灵敏度按手环记住。通话时优先显示通话状态。 |
| 看 Codex 在忙什么 | 可选的[本地 Codex 联动](OrbitDesk/README.md#跟随本地-codex)通过本机插件与 Hooks 接收工作状态。无需启用语音待机。 |
| 查看外观和版本 | 「总览」可旋转 3D 桌搭、开合面罩、切换闪电黄和太空银。版本提示位于右上方。「维护与诊断」可开启[每日检查](community/UPDATES.md)，默认关闭。 |

[![在星眸桌搭里预览完成笑脸和八套表情，点击查看其他界面](docs/media/faces.png)](docs/SHOWCASE.md)

## 使用边界与隐私

- 本地识别唤醒词。启用语音待机后，选中的麦克风会持续用于本地识别。误唤醒也可能发起通话，接通后的声音会发送给 ChatGPT。首次安装默认关闭待机。
- 按键使用 Windows 共享媒体控制。其他播放器可能优先响应，其他设备的播放或暂停键也可能触发。Dot 通话依赖网络、账号权限及服务网页，页面变动可能影响识别或接通。
- 已实测已激活手环直连、同签名升级、摇晃微笑、麦克风键及唤醒词通话。自定义图片缓存复用、全新手环本地首次绑定尚未完整实机验收。[查看验证记录与已知限制](docs/VALIDATION.md)。
- 这是 DocWorkBox 的独立社区项目，与小米、OpenAI 没有官方隶属关系。需要帮助时请先阅读[连接恢复](OrbitDesk/guides/Restore.md)和[隐私与反馈](SECURITY.md)。

## 给开发者

[从源码构建](community/BUILD-VERIFY.md)　·　[技术说明](OrbitDesk/README.md)　·　[手环与授权](community/DEVICE-PAIRING.md)　·　[手环应用构建](OrbitDesk/watchNext/README.md)　·　[桌搭模型](OrbitDesk/model3d/README.md)　·　[更新机制](community/UPDATES.md)

原创软件代码和配套技术文档采用 [MIT 许可](LICENSE)，署名 **DocWorkBox**。第三方组件、字体、视听素材与品牌标识的使用范围见[分项说明](NOTICE.md)。

[Doc 的 AI 教学](https://space.bilibili.com/12710942/)　·　[Doc 的个人主页](https://docworkbox.com/)
