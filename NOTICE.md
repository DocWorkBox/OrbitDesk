# 许可与来源

## 原创软件

© 2026 DocWorkBox。仓库中由 DocWorkBox 编写的软件源代码与配套技术文档采用 [MIT 许可](LICENSE)。这包括 Windows 端、手环端的原创实现、测试、工具和建模脚本。另有声明的组件保留各自的许可。根目录的 MIT 许可不改变这些声明。

## 视听素材与标识

- 《Awakened》成片、片中人声、音乐、剪辑、预览动图、海报及宣传图片单列为展示素材。公开下载与播放不代表另行授权提取声音、重混配乐或用于其他产品的宣传。它们不适用根目录的 MIT 许可。
- 客户端截图仅展示操作。品牌标识、设备外观、第三方标志及其商标权益归相应权利人所有。项目名称与这些品牌的关联仅用于说明兼容性。
- 闪电黄、太空银的模型与预览图依据实物外观独立制作。并未随附厂商 CAD、用户的原始产品照片或录音工程。桌面场景海报和客户端图标使用生成式图像工具辅助制作。
- 软件功能依赖的外部服务由用户自行登录和授权。项目不提供第三方账号或服务权益。

## 随包组件

Windows 发行包中的 `notices` 目录保留依赖的许可与声明。以下列出主要组件，具体版本、文件和校验值见[构建说明](OrbitDesk/BUILD.md)及锁定文件。

| 组件 | 来源和声明 |
| --- | --- |
| 界面字体 | 本软件使用 MiSans 字体，字体版权归小米科技有限责任公司及相关权利人所有。Windows 应用内嵌字体，附带 `notices/MiSans-License.pdf`。本仓库不单独提供原始字体。请从[小米字体页面](https://hyperos.mi.com/font/download)取得并阅读适用许可。 |
| 图标与 3D 预览 | [Microsoft Fluent System Icons](docs/notices/Fluent-System-Icons.txt) 与 [Three.js 及加载器](OrbitDesk/ui/three/LICENSE.txt) 保留 MIT 许可。 |
| 登录与通话窗口 | [Microsoft Edge WebView2 SDK 条款](docs/notices/WebView2-LICENSE.txt)与[声明](docs/notices/WebView2-NOTICE.txt)。系统 WebView2 运行时需单独具备。独立窗口思路参考 [ChatBubble](https://github.com/AndreasAagaard/chat-bubble)。 |
| 关键词识别 | [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) 的[中文模型](work/ptt/kws-model/VERIFY.md)和[中英模型](work/ptt/kws-bilingual/VERIFY.md)采用 [Apache 2.0](work/ptt/kws-model/LICENSE)。[中英模型授权说明](https://github.com/k2-fsa/sherpa-onnx/issues/3802#issuecomment-7663255872)。选取量化模型与所需词表，未附示例语音。 |
| 读音数据 | [pypinyin](work/ptt/kws-model/pypinyin-LICENSE.txt) 和 [CMUdict](work/ptt/kws-bilingual/CMU-LICENSE.txt)。中英文拼读表加工方式见各模型的核验文件。 |
| 推理与运行环境 | [ONNX Runtime 许可](OrbitDesk/voice/notices/ONNXRuntime-1.28.2-LICENSE.txt)与[第三方声明](OrbitDesk/voice/notices/ONNXRuntime-1.28.2-ThirdPartyNotices.txt)。CPython、PyInstaller、NumPy 等保留原声明，见 Windows 发行包及[构建依赖](OrbitDesk/windows-build.lock)。 |
| 手环授权导入 | [mifit](docs/notices/mifit-LICENSE.txt) 及其 [Mi-Fitness-Sync 声明](docs/notices/mifit-THIRD_PARTY_NOTICES.txt)。二维码处理采用 [ZXing.Net](OrbitDesk/band/upstream/ZXing.Net-0.16.11-LICENSE.txt)，见[贡献者名单](OrbitDesk/band/upstream/ZXing.Net-0.16.11-CREDITS.txt)。 |
| 手环互操作 | 参考 [Soodok/xiaomi-band9-mcp](OrbitDesk/band/upstream/sources.json) 的公开文档，保留[许可](OrbitDesk/band/upstream/LICENSE.Soodok)。其他公开协议参考资料列于[引用索引](OrbitDesk/band/upstream/protocol-index.json)。 |
| 手环开发 | 使用小米 Vela 快应用工具链。构建依赖在 [package-lock.json](OrbitDesk/watch/package-lock.json) 锁定，开发者安装的工具链及其依赖按各自的许可使用。 |

[返回项目首页](README.md)
