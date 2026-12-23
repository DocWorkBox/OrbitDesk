# 本地构建与验收

源码包按项目目录布局保留 OrbitDesk、work/ptt 和生成手环应用用的 work/vela-diag。工作目录是这些文件夹的父目录。运行包本身不需要开发工具。

## 三维预览

客户端将 `model3d/OrbitDesk.glb` 编入程序资源。WebView2 只在本地页面向模型读取器共享只读缓冲区。解析前核对模型长度、网格、纹理类型和 URI 约束。全程使用本地 Three.js 0.181.2，库与加载器在 `ui/three`，随附 MIT 许可。离线构建使用源码包内固定文件。核验 npm 原始包与更新供应文件的入口见 `three_vendor.py`。外观比例为视觉拟合，详见[模型说明](model3d/README.md)。

运行 `node --test OrbitDesk/ui/test_model.cjs` 验证模型、纹理、运动和本地加载限制。验收窗口支持 `model` 场景，检查前后视图、转轴、开合、配色和放大画面。缺少硬件加速时需单独检查正面预览。

## 1.0.2 的验收范围

- 当前交付版本为 Windows 1.0.2 和星眸桌宠 V1.0.2。手环包名保持不变，versionName 为 1.0.2，versionCode 为 19。V1 和 V1.0.1 分别使用内部序号 17 和 18。历史测试数字只用于构建、回放和兼容性判断。
- 原始字体及许可从[小米的 MiSans 页面](https://hyperos.mi.com/font/download)取得。请先阅读并接受适用的许可。首次准备缓存会下载并验证字体。不希望联网时，按 `typography.py` 中的摘要核对 MiSans-Regular.ttf、MiSansVF.ttf 和 MiSans-License.pdf 三个原件，执行 `python -I -B OrbitDesk/typography.py --import-dir 目录`。已准备缓存时执行 `python -I -B OrbitDesk/typography.py` 可为本地编译复制资源。源代码不打包字体原件。不要把字体单独上传到 Releases。
- 原生界面使用进程内私有字体。主窗口通过只读共享内存读取完整可变字体，`--render-test` 的退出码 36 代表字体未就绪。验收模式只打开隔离的离屏窗口。可用 `ORBIT_TEST_SCENE=live` 搭配 `ORBIT_TEST_RELEASE=new`、`current` 或 `offline`，检查正式版提示、无更新和联网失败。无需提供实际仓库或联网。
- 「维护与诊断」使用固定公开仓库 `DocWorkBox/OrbitDesk`。首次可直接检查，每天自动检查默认关闭。只允许存储布尔开关，忽略其他旧来源的版本缓存与自动检查设置。通过 GitHub HTTPS 读取最近 30 条发布记录，忽略预发布和草稿，独立核对电脑与桌宠资源名。发布正文中的链接和安装命令不会被执行。固定来源、未发布、网络失败、通话中延迟与离线回归见 test_releases.py、test_worker.py 和 ui/test_ui.cjs。
- 电脑端在用户点击「立即更新」后才下载。发布工具对版本、完整 ZIP、安装清单和增量包信息签名。桌面端用内置公钥验签，在同级临时目录还原和自检。更新进程等原程序退出后切换目录。新窗口完成首屏渲染并回报后才确认成功。测试入口见 test_desktop_update.py、test_delta.py、test_update_feed.py、test_update_integration.py 和 qa/TestUpdateHandoff.cs。

- V1.0.2 可在直连期间启用[手环加速度计](https://iot.mi.com/vela/quickapp/zh/features/system/sensor.html)。手环测量静止基线后识别左右摇晃。识别成功播放「完成」笑脸约 2.4 秒。动作互动默认关闭，电脑按手环记住开关与灵敏度，收到新回执后恢复。脚本会校验带编号的回传，动作测试包括两种量纲、重复动作、通话优先、过期回调和关闭订阅。传感器动作的可靠性要在目标手环上复核。
- 桌宠 V1 采用八套内置素材及单独确认的可选图片缓存。电脑导入、手环切换及同步需分别核对回执。保留 v13 升级路径。安装后回到应用列表时，界面提示在手环打开桌宠。
- 正常通话按等待、思考、工作、完成和待机切换表情，故障优先中断。静置保亮、表情文件、错误恢复和真实显示分开验证。

- 总览和设备连接页各自显示电脑程序版本及桌宠运行版本。历史值来自上次有效回执，未联动时标为历史。连接刚刚建立、无回执时不显示当前运行版本。
- 同一时刻只显示一个可用的升级入口。已保存授权且正在同步的手环，须由机主确认升级。后台核对本轮联动和所选手环相符，再给这一轮发暂停信号，等待释放，验证应用身份和实际版本后升级。手机中转、其他客户端、通话、表情轮测、图片传输不会被接管。
- 蓝牙拨号超时、登录后超时、上传准备失败和写入后未确认分别报告。安装或升级的初次蓝牙拨号未建立、尚未发送数据时允许补试一次。安装包分片、认证请求和升级指令不会重发。
- 0.27.1 修正升级回读成功后自动回连和「验证并联动」的拨号超时。只在蓝牙套接字连接超时时等待同一设备释放通道。连续两次未见该通道被占用后才补拨，最多两次，首次拨号 75 秒后不再发起重试。停止信号、目标不一致、出现重复记录、查询失败、认证或写入已开始等情形会停止重试。
- 使用测试环境运行 `python -B -m unittest OrbitDesk.band.test_install.JoinDialTests` 复查两次拨号失败、端口占用、等待取消、登录超时和超出期限。实物在 0.27.0 中升级至 v16 后曾需再次验证联动，已完成一次真实 Dot 通话和表情确认。0.27.1 的补拨以模拟故障验证，未重复写入实物。

- 0.26.1 将内置套装改为点卡片即选择，旧版及过期回执不显示套装确认。手环 v13 升级经本人授权后可继续联动。安装结果不完整时禁止联动，启动失败也不重做升级。导入套装的文件传输仍需单独确认。
- 使用 `python -B -m OrbitDesk.qa.sensitivity_compare --repeat --count 6` 在内存中生成叠字口令、轻声、连读、缺字、相近读音和日常句，比较普通和灵敏两档。去掉 `--repeat` 可测试默认口令。测试使用下文的可选合成语音模型，不开麦克风、不访问个人账号。按短语分别核对命中次数，不能将合成表现当作实际房间的成功率。

- 确认一次后使用同一蓝牙会话完成验证、读取应用列表和启动。若未安装，返回安装提示。仅核对、仅验证、拒绝或超时不启动桌宠。机主可单独选择本机加密保存。真实手环首次独立导入和 60 分钟回执在 0.25.4 完成，0.26.0 合并操作的测试使用模拟账号和设备。
- [应用图标](brand/README.md)和[外壳模型](model/README.md)的生成过程均包含在源码中。Windows 图标可按同一文件重新封装。发布版默认包含 C++ 模型和手环内置动画，不包含用户个人提供的产品图、登录或授权资料。图标路径采用 Microsoft Fluent System Icons，许可随 ui/icons.svg 提供。
- 运行 `powershell.exe -NoProfile -File .\OrbitDesk\qa\capture_windows.ps1` 可离屏导出本项目的账号、手环、通话、安装和托盘图。完全使用临时空配置、占位网页及示例蓝牙尾号。运行前准备本机 SDK 缓存。离屏截图不等于桌面实际显示或用户已经授权。
- 解压便携包后，用其中的 OrbitDesk.exe 运行 `--render-test`。将 `ORBIT_TEST_DIR` 设为已有的空文件夹，可设置 `ORBIT_TEST_PAGES=1` 来导出完整页面，或 `ORBIT_TEST_EXPRESSIONS=1` 来检查六种表情。只在测试进程中设置 `ORBIT_TEST_COLOR=silver` 切换太空银、`ORBIT_TEST_SCENE=live` 或 `speaking` 使用合成的总览数据。常规进程忽略这些情景参数。
- 设置 `ORBIT_TEST_SCENE=live` 和 `ORBIT_TEST_RESUME=retry|dial|receipt|pause` 之一，依次验收重试入口、手环确认、等待桌宠回执和主动暂停。单独设置 `ORBIT_TEST_MOTION=shake|tap|off|unavailable` 核对动作互动。宽度不超过 530 个逻辑像素的底栏只用于极窄布局，离屏宽度可绕过正常窗口的最小尺寸。
- 原生参数 `--watch-band` 仅在桌面或语音待机存活时运行，不注册系统任务。它只跟随唯一的已保存授权及真实联动记录，尊重主动停止和每台设备的偏好。`--resume-band` 属于真实操作，可能向手环发出连接请求。两个参数都不能用于离屏测试，也不接受设备地址、授权码或任意应用。

- 原生扫码方式沿用依赖包的二维码请求参数。图片须来自小米账号主站的固定路径，与登录请求的服务名和本次票据一致，格式为小尺寸 PNG。只在匿名进程管道和内存中传递，不交给主界面脚本。图片、等待确认、服务回调和设备列表请求有独立的错误编号。网页选择会单独请求 HTML 入口。
- 登录窗口使用网页版初始请求，保留小米返回的完整入口和服务确认步骤。固定测试两个已观察的登录节点及各自的等待地址，阻止跨节点、仿冒地址与未授权请求。执行 `powershell.exe -NoProfile -NonInteractive -File .\OrbitDesk\qa\test_owner_surface.ps1` 会将域名替换成保留的 .invalid 域名，用内存文档检查私密 WebView2 的跳转、状态和关闭。仅测试工具使用替换过的副本。
- [WebView2 线程模型](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/threading-model)要求先结束网页回调，再创建新的模态网页。本地回归从项目 Desk.cs 提取同一消息接收方法，在 Windows 上用两个独立的 WebView2 实例模拟调用。检查 302、302、200 三段响应、离屏彩色标记、初始化和加载时限、回调退出、私密配置及释放。测试只检查自己生成的内存网页，星眸程序没有登录页采集功能。
- 执行 `python -B -m unittest OrbitDesk.test_observations` 测试本机状态服务。最后一项仅绑定回环随机端口并使用人工样本。检查空值、0%、来源、缓存过期、重复请求、多个候选、异常输入和跨站限制。

- 电脑直连版新增中国大陆区原绑定账号导入试验。使用 [mifit 0.4.1](https://pypi.org/project/mifit/0.4.1/) 的一次性登录及会话组件。上游为 MIT 许可，安装包附许可证和第三方说明。通过 [stage_provider.py](stage_provider.py) 按白名单选用依赖模块，使用空包初始化文件，不载入上游命令行、通用客户端或 MCP。来源和摘要见 [windows-provider.lock](windows-provider.lock)。尚未证明所有账号支持网页登录或返回设备授权。不要使用真实账号做自动化测试。
- 重建时强制执行模拟 HTTP 的账号测试，以及冻结程序的拒绝登录、拒绝核对和管道关闭测试。原生窗口可另运行 `powershell.exe -NoProfile -NonInteractive -File .\OrbitDesk\test_owner_window.ps1`。拒绝非预期来源、重复设备、错误目标和多余字段。核对进程只返回匹配信息，无法升级成连接请求。测试不使用个人账号、不向小米发出请求、不访问真实手环。

- 运行 `python -B -m unittest OrbitDesk.voice.test_arrival OrbitDesk.voice.test_return`、`node --test OrbitDesk/ui/test_ui.cjs` 和 `powershell.exe -NoProfile -NonInteractive -File .\OrbitDesk\test_dot_gate.ps1`。覆盖待机页面的网络失败、过期页面回调、退避时间、停止、绑定变更及重试后实际耗时。[WebView2 的导航事件](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/navigation-events)可能交叠，仅接收匹配本轮导航编号的结果。快速重试只用于准备待机，绝不重放呼叫。

- 离线核对从空设备列表导入过的已绑定设备。仅用户同意保存、私有验证成功且下次状态恰好包含同一个本机标识时，才保留此次验证结果。空结果、歧义、错误目标和待确认记录都需要重新核对。测试中不访问真实授权。
- 准备阶段还需 [ZXing.Net 0.16.11](https://www.nuget.org/packages/ZXing.Net/0.16.11)。只提取官方包中的 net48 库。包和 DLL 分别有锁定的 SHA-256。依赖缓存来自本机 NuGet 或项目的 wheelhouse-312。重新下载需显式使用 `--prepare`。包签名可用 [dotnet nuget verify](https://learn.microsoft.com/en-us/dotnet/core/tools/dotnet-nuget-verify) 复核，Apache 2.0 许可和作者信息随程序放在 notices 下。
- `powershell.exe -NoProfile -NonInteractive -File .\OrbitDesk\test_share.ps1` 使用虚构设备和随机测试授权，覆盖手动输入设备分享链接、型号与尾号间有空格、分享码中的重复参数、型号与地址不符、错误文件、图片边界、双码和离线匹配。测试不访问真实用户授权。数据格式参考已公开的[单台设备分享格式](https://github.com/OronCanopy/OronBox/blob/main/lib/src/features/devices/services/device_share_link.dart)和[早期电脑端分享选项](https://github.com/AstralSightStudios/AstroBox-Public/blob/616c5dbcc6653b8c124337122396d18226bfbd8c/src/components/DeviceConnectCard/DeviceConnectCard.tsx)，未捆绑其他管理器。新版管理器是否提供该选项需看实际版本。
- `python -B -m unittest OrbitDesk.voice.test_return` 和 `node --test work/ptt/webdot/test_dock.cjs` 覆盖挂断后的页面、音轨释放、残留播放会话和新的监听。只有上一通已核验的页面恢复到同一个 Dot，且 Windows 的输入已释放、播放器连续无信号，才可提前尝试清理。清理后复查音频状态。真实恢复耗时需在用户设备上测量。

- 运行 `python -B -X utf8 -m unittest OrbitDesk.band.test_decision OrbitDesk.band.test_book OrbitDesk.band.test_enroll OrbitDesk.qa.test_payload`。验证最终授权回报、已选地址复核、首次绑定的拒绝路径、授权暂存和发布文件检查。模拟手环不代表实机已放行。
- `powershell.exe -NoProfile -NonInteractive -File .\OrbitDesk\test_vault.ps1` 使用虚构设备，在独立临时目录核对 Python 生成的待核验记录能由 Windows 桌面端读取，失败时不会晋升为有效记录。
- `node --test OrbitDesk/ui/test_ui.cjs` 验证双电量、已保存 Dot 的待机状态和断开时撤销旧数值。WebView2 测试中的 68% 与 83% 仅为布局示例。
- 既有手环继续使用原有授权。用零售全新设备验证本地绑定时，须由所有者确认未绑定并允许保存，手环明确提供本地按键确认。收到服务器授权要求即停止。不得将已使用设备重置后充当新设备。

## Windows 工具链

本机使用 Windows 11 x64、.NET Framework 4.8 的 x64 C# 编译器、Windows SDK 10.0.26100.0（包含 UnionMetadata 下的 Windows.winmd）、Python 3.12、Node 22、Microsoft.Web.WebView2 1.0.3719.77。构建脚本从当前用户的 NuGet 缓存读取该版本。工作区所需 Python 库包括 PyInstaller 6.20.0、numpy 2.4.2、sherpa-onnx 2.0.3。手环通信依赖单独锁定在 band/requirements-win312.lock。正式对外分发前还应核实签名、软件许可、产品名、账号接入与隐私条款。

## 从源码包构建安装器

从已核实来源的发布包解压到普通本地目录，例如 C:\src\orbit。先在单独的可信渠道核对外部摘要。随包 SHA256SUMS.txt 便于检查文件损坏，不能证明发布者身份。脚本会运行源码和构建工具。临时目录隔离了构建依赖和输出，不提供安全沙箱。路径较长时请换到更短的本机目录。

在包含 OrbitDesk 和 work 的目录内，用 64 位 CPython 3.12 执行。已测试 Python 3.12.10 和 pip 25.0.1。保留 pip、venv 和上列 Windows 工具，在已安装 WebView2 Runtime 的环境运行。Node 仅用于另行运行测试和构建手环应用。

~~~powershell
python -I -B OrbitDesk/rebuild.py --prepare
python -I -B OrbitDesk/rebuild.py
~~~

第一行只准备依赖。脚本向 PyPI 下载 [Windows 依赖](windows-build.lock) 和 [手环通信依赖](band/requirements-win312.lock) 中指定的 18 个二进制包及一份[社区登录组件](windows-provider.lock)。WebView2 SDK 优先复用本地相同版本的 NuGet 包，缺失时向 NuGet 下载。所有包均按固定的 SHA-256 校验，缓存在 OrbitDesk/.build/wheelhouse-312。无网络的开发机可从可信的同架构开发机按原样复制该目录，直接从第二行开始。

第二行只用本地文件。脚本核对随包源码清单、依赖和 SDK，编译七个辅助程序，再构建后台服务、界面和安装器。每次创建临时 Python 环境和空的构建目录，不复用已编译的程序或用户登录配置。打包后自动校验安装内容，模拟更新、备份与拒绝异常目录。成功后，新目录 outputs/rebuild-随机名 下会有安装器、便携 ZIP 和本次构建的 SHA256SUMS.txt。构建不会安装程序，不会覆盖其他版本。编译时间和路径等信息会影响最终二进制摘要。请使用本次生成的清单核对产物。

默认 Windows 安装包不含手机中转模块或 APK。构建脚本不会因为 outputs 里残留历史测试包而启用手机功能。手动构建时必须显式向 build.ps1 传入 -WithPhone 才会包括它。两种包请使用不同的干净构建目录。

需要同捆手机实验包时，将已核验的 OrbitPhone-0.6.0-lab.apk 放到 outputs 目录，用下列命令替代第二行。缺失或摘要不符时会停止。测试签名仅用于开发验证。

~~~powershell
python -I -B OrbitDesk/rebuild.py --with-phone
~~~

维护者如需改动源码，请从已校验的源码复制一份开发树，保留原清单供对照并从开发树根目录移出旧的 SHA256SUMS.txt。更新版本、依赖或手机包时须先核验来源，更新相应摘要、测试与版本号，再用 source_archive.py 生成新发布清单。不要把临时目录、登录资料、设备授权、签名密钥或录音加入源码清单。

## 单独编译组件

下列命令用于逐步调试。它们会在开发树内生成程序和输出包，会覆盖同名构建产物。请在另一个已装好上述依赖的开发环境运行。依赖目录仅在开发机使用。

~~~powershell
python -m pip install --require-hashes --target OrbitDesk/band/.deps -r OrbitDesk/band/requirements-win312.lock
& .\work\ptt\build_keys.ps1
& .\work\ptt\build_reconnect.ps1
& .\work\ptt\build_wake.ps1
& .\work\ptt\build_meter.ps1
& .\work\ptt\webdot\build_meter.ps1
& .\work\ptt\webdot\build.ps1 -Target Setup
& .\work\ptt\webdot\build.ps1 -Target Voice
& .\OrbitDesk\build.ps1
& .\OrbitDesk\installer.ps1
~~~

桌面版从固定清单打包。安装器先解包到新目录并逐项验证，已存在其他程序、未识别目录或应用正在运行时停止替换。测试版没有发行代码签名。确认来源和 SHA-256 后再分发。

## 自动测试

### 低功耗广播检查

在项目根目录运行 `powershell.exe -NoProfile -File .\OrbitDesk\test_nearby.ps1`。该测试使用人工名称及时间戳，扫描器只运行预先取消的分支。WebView2 的两个尺寸还应分别报告 `NEARBY_OK 2 real_devices=0`，模拟广播后仍要求查找、授权和安装控件保持正确状态。可结合 `node --test OrbitDesk/ui/test_ui.cjs` 检查结果过期、切换页面、挂断可用性以及旧回包丢弃。

真实检查只由用户在星眸的设备页发起。窗口确认自身活动、当前无联动、语音状态和已选尾号，使用 [Windows LE 主动扫描](https://learn.microsoft.com/en-us/uwp/api/windows.devices.bluetooth.advertisement.bluetoothlescanningmode)约 6.5 秒。手环模式检查收到事件的时间、LocalName，以及 [MiBeacon](https://iot.mi.com/v2/new/doc/introduction/knowledge/explanation) 的 16 位服务头。只读取至多六字节，检查 0xFE95、长度、标志位和[产品编号](https://github.com/OronCanopy/OronBox/blob/ca4b604c8a7b211dc53c821e541fb77c550d6842/lib/src/device/xiaomi/xiaomi_device_catalog.dart)，不取地址或负载数据。没有新事件时为 quiet，收到新事件但无匹配为 none，其余有效结果为 band9、nfc、band9pid、nfcpid 或 dock。前两种手环名称同时出现时只提示存在 NFC 标记，不推断是同一设备。不得用结果构造直连地址或选中设备。该功能不经 worker、MCP 或普通状态轮询发起，导出不含检查结果。


### 只读检查 Windows 设置

设置向导的「检查 Windows」只发送不带参数的 checkAccess。后台调用与本地唤醒相同的 DockWakeInput.exe，并只允许固定的 --check-access。该分支不会创建录音管道，只向父进程返回两个状态码。蓝牙与麦克风权限并行检查，分别处理超时。系统检查和进程启动有独立超时，未得到可解释状态时显示「未确认」。测试可单独执行 `python -B -m unittest OrbitDesk.test_access OrbitDesk.qa.test_payload` 及 `node --test OrbitDesk/ui/test_ui.cjs`。使用模拟权限的两种窗口检查均要求 GUIDE_OK 4。

- 读取 [默认蓝牙适配器](https://learn.microsoft.com/en-us/uwp/api/windows.devices.bluetooth.bluetoothadapter.getdefaultasync)、[无线电状态](https://learn.microsoft.com/en-us/uwp/api/windows.devices.bluetooth.bluetoothadapter.getradioasync)及经典蓝牙能力。只反映默认适配器。未检测到适配器无法排除驱动或策略问题。未执行广播扫描和配对。
- 用 [AppCapability.CheckAccess](https://learn.microsoft.com/en-us/uwp/api/windows.security.authorization.appcapabilityaccess.appcapability.checkaccess) 查看唤醒进程对 microphone 的访问状态。[状态枚举的说明](https://learn.microsoft.com/en-us/uwp/api/windows.security.authorization.appcapabilityaccess.appcapabilityaccessstatus)区分查询与请求。查询不触发许可提示。此项只反映执行查询的程序，不代表内嵌通话窗口、网页或物理麦克风是否可用。没有声明和未知返回值均显示未确认。

### 桌搭音频历史与中断

运行 `python -B -m unittest OrbitDesk.test_dock_history OrbitDesk.band.test_link_history OrbitDesk.voice.test_interrupt OrbitDesk.voice.test_arrival`。图形界面只在用户点击「检查音频断开记录」后发起查询。一次请求只允许当前已选尾号，并在读取前复核已配对设备。筛选 Windows 的 Microsoft-Windows-Audio/Operational 事件 65，使用固定的名称形式，最长回看 24 小时。查询时间有上限，最多解析 512 条，缺失、截断或不可读取时给出受限提示。桌面入口与蓝牙验证检查共用 Windows 事件读取函数，调用者无法指定通道、表达式或时间范围。

只在麦克风和播放均曾稳定上线至少两秒，再于两秒内全部离线时计入一次。并行的普通输出和免提输出分别计算。before_s 为持续可观察到收放音均可用的整秒数，终点是这次中断中第一个端口断开的时刻。若有端口短暂断开并恢复，则重新开始计算。先按微秒比较事件间隔与稳定时间，只在输出时将端口时间差和恢复耗时取整至毫秒，避免同一批记录因查询时刻改变而产生一毫秒误差。恢复时间取所有已识别的端口消失至下一次麦克风和播放均上线并稳定至少两秒的起点。状态口径参见[Windows 音频端口状态](https://learn.microsoft.com/en-us/windows/win32/coreaudio/device-state-xxx-constants)。日志为辅助诊断，事件丢失、名称变化、时钟变化都可能影响统计。同名历史设备也可能出现在匹配记录里。

通话中的第一路丢失会立即停止媒体。若已建立双向音频且绑定、设置、进程状态仍一致，在初次检测约 400 毫秒后读取一个新快照。新读数超过三秒或有占用时保留首次判断。只有开关已开启、此前待机稳定、音频两路实测均离线满 15 秒、已选设备身份仍然对应，才可能发出一次请求。等待期间每两秒复核，检测到部分恢复则重计，读数失败则取消。诊断本身不会引发连接。

### 蓝牙验证检查

可单独执行 `python -B -m unittest OrbitDesk.band.test_link_history` 和 `node --test OrbitDesk/ui/test_ui.cjs`。测试仅使用内存中的模拟系统事件，检查目标筛选、重复事件、数量上限、缺失、时间范围、字段异常和界面清除。隐藏渲染模式也使用模拟事件，不触发真实的系统日志查询。本地实机核验须在自己的设备上单独执行。

### 手环查找的回归检查

在项目根目录运行 `python -B -m unittest OrbitDesk.band.test_band.CachedDiscovery -q` 与 `node --test OrbitDesk/ui/test_ui.cjs`。合成的 Windows 记录覆盖只有缓存、记录消失、发现时间前进或异常、出现另一只手环和同名目标重排。测试还检查查找状态的有效期，以及桌面显示的本机标识能否与原生确认窗口核对。测试不发起蓝牙查询。

### 一次运行离线检查

表情创作测试会用到 [Pillow](windows-tests.lock)。它只用于开发测试，不进入桌面程序。准备好上文的 18 个构建依赖和 Node 后，在项目根目录执行下面的命令。第一行从 PyPI 下载这一项额外依赖并核对摘要。离线开发机可直接复制准备好的 wheelhouse-312 目录，从第二行开始。单独的 Python 环境保存在 OrbitDesk/.build 下。

~~~powershell
python -I -B -m pip download --index-url https://pypi.org/simple --only-binary=:all: --require-hashes --no-deps --dest OrbitDesk/.build/wheelhouse-312 -r OrbitDesk/windows-tests.lock
python -I -B -m venv --without-pip OrbitDesk/.build/tests312
$py = '.\OrbitDesk\.build\tests312\Scripts\python.exe'
python -I -B -m pip --python $py install --no-index --find-links OrbitDesk/.build/wheelhouse-312 --only-binary=:all: --require-hashes --no-deps -r OrbitDesk/windows-build.lock -r OrbitDesk/band/requirements-win312.lock -r OrbitDesk/windows-tests.lock
& $py -B -c "from OrbitDesk.stage_provider import stage;from pathlib import Path;root=Path('OrbitDesk/.build').resolve();stage(root/'wheelhouse-312',root/'tests312/Lib/site-packages')"
~~~

最后一条准备命令只需在新建的测试环境中运行一次。它会核对摘要并在该环境中暂存登录测试所需的模块。缺少这些模块时，账号导入模拟会跳过，整套检查会判为未完成。

准备好 Windows 工具链和上文七个辅助程序后，运行下列第一条命令可一次完成人工合成的 MCP 进程测试、Python、JavaScript 和手环图片接收器模拟。运行第二条时还会编译 Windows 测试程序，分别在两种尺寸下检查本地模拟的 12 个 Dot 状态、4 种唤醒词测试结果、6 个手环选择场景和 4 种 Windows 设置检查结果，验证导出已校验的手机测试包。缺少 APK 时去掉 `--phone`，未准备好本机 Windows 构建环境时省略 `--native` 和 `--views`。

~~~powershell
& $py -B -m OrbitDesk.qa.offline
& $py -B -m OrbitDesk.qa.offline --native --views --phone
~~~

离线入口只加载开发树中测试目录的测试程序，使用临时的应用数据目录。发现跳过、取消、失败或不完整的汇总时返回错误。通话界面测试使用隔离的本地 WebView2、模拟状态和 150 毫秒状态响应延时，不登录、不启动待机、不调用实际设备。运行产物保存在 `OrbitDesk/.build`。真实手环、音频、账户和通话请按下方的独立验收步骤确认。

### 切换个人 Dot 时的身份检查

绑定、自检与呼叫都复用 work/ptt/webdot/identity.js。测试覆盖同一地址更换助手、已透明的昵称或通话入口、父元素淡出、隐藏子元素、拆分在多个元素中的可见昵称、旧标题与可见昵称不符。普通用户只需要填写所选昵称，大小写、空白和 Unicode 组合字符使用相同的比对规则。

### 用户目录与通用名称

打包时会核对桌面、手机和通话窗口的静态文字。单个助手显示为 Dot，列表入口显示为 Dots。运行时的个人昵称和自定唤醒词不受这项检查影响。只在兼容旧配置、旧文件名和相应测试时保留历史名称。

测试已核对过的完整发行文件时，让安装器和解压后的同版本便携目录都位于 outputs，再从项目根目录运行 `python -B -m OrbitDesk.qa.storage_probe`。测试会分别模拟本地目录缺失、相对路径或不存在，核对安装器、桌面应用、两个通话程序和后台进程共 15 项拒绝结果。随后使用临时的空白配置离屏检查 16 个界面，前后复核程序清单。不会安装、启动语音、申请网页权限或读写日常账号配置。

### 验证本地 MCP

运行 `python -B -m OrbitDesk.qa.mcp_probe`，核对真实的标准输入输出协议。用 `--packaged` 参数可测试 outputs 中已核实来源的同版便携包。测试先在空白临时目录建立模拟状态，检查停止、正常回执、过期、隐藏、恢复五种情况。仅在临时目录验证工作事件与表情预览开关，不读用户的配置，不注册工具或操作设备。

### 分项执行

~~~powershell
python -B -m unittest OrbitDesk.test_push OrbitDesk.band.test_theme OrbitDesk.test_events OrbitDesk.test_localplugin OrbitDesk.test_wordcheck OrbitDesk.test_live OrbitDesk.test_worker OrbitDesk.test_usbview OrbitDesk.test_keys OrbitDesk.test_dock OrbitDesk.test_docks OrbitDesk.test_panel OrbitDesk.test_standby OrbitDesk.test_phone OrbitDesk.phone.test_android OrbitDesk.band.test_health OrbitDesk.band.test_refresh OrbitDesk.band.test_power OrbitDesk.test_release OrbitDesk.faces.test_facepacks OrbitDesk.band.test_band OrbitDesk.band.test_recovery
powershell.exe -NoProfile -File OrbitDesk/test_panel.ps1
powershell.exe -NoProfile -File OrbitDesk/test_speaker.ps1
powershell.exe -NoProfile -File OrbitDesk/test_voice_pulse.ps1
powershell.exe -NoProfile -File OrbitDesk/qa/test_voice_view.ps1
& .\work\ptt\DockKeys.exe --self-test
powershell.exe -NoProfile -File OrbitDesk/test_binding.ps1
powershell.exe -NoProfile -File OrbitDesk/qa/test_binding_flow.ps1
node OrbitDesk/watch10/test-receiver.cjs
node --test OrbitDesk/ui/test_ui.cjs work/ptt/webdot/test_session.cjs work/ptt/webdot/test_dock.cjs
python -B OrbitDesk/worker.py --verify-offline
~~~

音箱配对测试使用模拟设备和配对响应。媒体键自检只测试状态变化，按键收发测试使用进程间管道与模拟事件，不占用 Windows 媒体会话。最后一条加载四个通用唤醒词和离线拼音字表，用数字静音检查误触发并检查 RPK、加密依赖和表情库。桌面进程的 --self-test 检查子进程和消息接口，--render-test 加载应用自己的本机首页，读取硬件可用状态。均不拨号。安装器支持 --verify-only 以在临时目录运行校验和自检，测试后可自行清理对应构建临时目录。

安装器的 --verify-update 在临时文件夹模拟两次部署，检查原位替换、备份、未知文件和改动文件的拒绝路径。构建结束前，qa/TestUpgrade.cs 会模拟三种安装中断、检查残留文件并验证备份完整性。只清理由临时解压创建的文件，未关闭的文件保留等待后续人工检查。--update-current-user 仅面向已安装并关闭进程的当前用户，保留原目录备份。0.2.0 可识别 0.1.0 已确认的个人绑定和唤醒词，无需把昵称或绑定信息写入发行包。

## 独立语音和打包检查

~~~powershell
python -B -m unittest OrbitDesk.voice.test_station OrbitDesk.voice.test_kws OrbitDesk.test_voice_boundary OrbitDesk.test_audio_policy OrbitDesk.qa.test_payload OrbitDesk.qa.test_rebuild -q
powershell.exe -NoProfile -File OrbitDesk/qa/test_dock_target.ps1
powershell.exe -NoProfile -File OrbitDesk/test_dot_gate.ps1
powershell.exe -NoProfile -File OrbitDesk/qa/test_meter_stop.ps1
python -B -m OrbitDesk.qa.payload
~~~

语音服务在 OrbitDesk/voice 内，使用桌搭的指定输入、系统媒体会话以及独立 WebView2。构建不需要旧版文字对讲服务或语音合成引擎。音频组件要求有已选择设备的尾号和本机容器标识摘要。默认不选设备。缺少有效选择时仅允许离线检查和配对清单枚举。手动更换设备需重新确认绑定。

DotCallMeter 和 WebMeter 在所选桌搭上分别统计其他程序的录音和播放会话。外接麦克风的独立录音不置位 `foreign_capture`。目标进程仍需逐个端口检查，使用其他输入或输出时保留 `other_capture` 或 `other_render`。系统锁屏、音频会话检测失败、端口不唯一或实际音频冲突时仍阻止新的呼叫。`dock_roles` 为桌搭在 Windows 中的默认播放角色位掩码，`unresolved_roles` 记录无法读取的角色。默认播放变化只触发界面提示，不再控制收音、播放或手环表情。

待机时只验证身份和页面。明确触发后，程序先复查 Windows 设备与麦克风占用，再请求页面临时授权以选择音频端点。选择完成后还要检查当前 Dot 和页头通话入口。页面变化、设备冲突、用户取消、管道关闭、超时都会停止呼叫。音频控制器先通知网页关闭输入，再回收计量进程。异常退出后的权限仍需下次启动时复核。独立验证模式 --verify-standby 不发起呼叫，也不枚举页面上的音频标签。

包内核验命令 `python -B -m OrbitDesk.qa.payload` 在 installer.ps1 完成后运行。打包前和打包后都会检查 PyInstaller 模块表、七个辅助程序、设备检测、隐私文件清单及 ONNX Runtime 与随附声明的摘要。验证可拦截旧版辅助程序混入发布包的情况，不能代替发行签名。

### 语音与按键

同一桌搭开麦前先等待媒体键会话就绪。启动超时或别的播放器接管时保留语音待机，`dual_ready` 只在语音已就绪且原媒体会话仍可接收时为真。将媒体键映射为呼叫后，暂停命令可能来自其他设备，系统不提供可信的按键来源。单纯播放、静音变化和麦克风振幅不能触发拨号。收放音仍须命中所选桌搭。

通话释放后，先回收当前页面的临时音频权限。收到 `RELOADING` 时等待同一绑定页面重新就绪，同时预热按键，等待过程不缓存触发。验收需要分别核对按键和语音入口的触发、通话界面、双向音频、实际放音、结束与恢复，不能仅用命中次数判断。

### 桌搭从离线到待机

`DotCallActivity.exe --await-dock` 只在已选择桌搭、当前用户已允许待机并且端口不全时运行。使用 [IMMNotificationClient](https://learn.microsoft.com/en-us/windows/win32/api/mmdeviceapi/nn-mmdeviceapi-immnotificationclient) 接收新增与启用事件。回调只通知工作线程。注册完成后先查一次，在两端分批就绪时进行短暂复查，丢失通知时每 5 秒复查。单轮最长 45 秒，父进程关闭输入管道时提前结束。不能订阅时沿用原来的 5 秒间隔。

检测到一对匹配端口只会唤醒外层状态检查。检查系统锁屏、设备和音频占用后才准备 Dot 窗口。载入窗口后再次核对本轮设置，变化时放弃这轮准备。只有本轮就绪后才显示耗时。page 是从首次通过本轮音频检查到 Dot 就绪的累计毫秒，ready 是从同一起点到本地检测器或手动待机就绪的累计毫秒。失去时效、切换阶段或关闭服务后不显示。两者都不计入通话耗时。

`voice.web.route_problem` 统一校验音频端口、进程归属和锁屏状态。发现异常时立即撤销本次网页音频，`attempt.issue` 只接受固定枚举，并且只在本轮结果为 ROUTE_CONFLICT 时输出。不把错误内容、设备名或进程标识写入状态。只有本轮已经建立双向音频，且 Windows 同时失去一对匹配端口，才保留原有的回连资格。新的快照、`same_target`、当前设置与原生辅助程序再次检查配对。失去任一条件都不主动连接。自动回连与是否允许语音唤醒无关，不得代用户选中。

音频输入继续使用同一条进程私有管道。只有经过两轮音频归属检查并确认待机后进入检测的帧才可产生界面提示。解码器向当前实例发出 SOUND、SIMILAR 或 ENDING，最近一次提示在内存中保留 5 秒，写入当前状态快照时只带枚举。提示不参与关键词判定，切换状态后清空，导出端过滤该字段。验证命令为 `python -B -m unittest OrbitDesk.voice.test_interrupt OrbitDesk.voice.test_return OrbitDesk.test_docks`。

~~~powershell
python -B -m unittest OrbitDesk.voice.test_arrival -q
& .\OrbitDesk\qa\test_arrivals.ps1
~~~

离线测试使用可控的时间和虚拟音频设备，不需要开机或连接底座。其中 499 种时序假定第二个端口在前一个之后 5 毫秒出现，另有 17,964 组让输入和输出先后或同时在线，两者的间隔从 0 到 4,900 毫秒。这里测量的是模拟端口就绪到触发复查的等待。真实耗时还包括 Windows 通知、网页载入和检测器准备。

## 手动通话和静音待机

绑定界面有两组独立测试。test_binding.ps1 只绘制原生控件并检查布局、昵称变更和授权失效。test_binding_flow.ps1 在离屏 WebView2 中使用独立临时目录、内存页面和模拟保存，验证完整交互。它不编译正式账号存储组件，页面只允许使用保留的 .invalid 测试域名，禁止真实网络、媒体和外部程序。两组测试都不发起通话。

DotVoice 的通话面板由 Windows 原生控件绘制。桌面程序与后台进程之间共用一个按当前用户和会话隔离的自动重置事件。它只通知已在运行的窗口显示面板，不传输参数和呼叫指令。单次模式通过 --panel 打开一个临时的等待进程。只有用户在面板点击呼叫后，私有管道收到新鲜的本次事件，才可在设备与会话复核通过后发起通话。MCP 与 --request 均没有直接拨号接口。按键待机不启动关键词解码器或收音进程，仍需在线音频设备和正确的绑定。

test_panel.ps1 编译隔离测试程序，使用单独的随机事件名。要求同一登录用户下的两个进程可以打开相同的 Windows 会话事件。在阻断进程间通信的沙箱中，这项测试可能返回 7。应在普通本机用户会话中单独验证。测试不打开网页或麦克风。

## 可选的 Android 中转

见 [手机互联说明](phone/README.md)。本机实验构建在 Windows 可执行文件中包含通过固定摘要核对的 Android 测试工具。桌面构建前可先运行 phone/build.py --lab-apk 及 --verify-lab，再运行 test_phone_kit.ps1。未准备 APK 时可以单独构建 Windows 程序，此时没有手机包导出按钮。更改 Android 源码后请独立核验新签名、版本号、许可范围、手环包摘要和内容，复核后再同步更新 PhoneKit.cs 与 build.ps1 的固定信息。

手机应用可以导出内置 v13 供已获小米开发对接权限的人使用。手环安装由开发对接版小米运动健康执行。手机没有静默安装、签发手环设备授权或申请存储管理权限的功能。跨进程模拟不能代替手机、手环和电脑同步在线的测试。

### 模拟手环页面短暂切换

下面的测试使用 Android 编译依赖和已固定的手环包。观察模式会在模拟手环的第三次状态回执后插入约 63 秒的虚拟暂停、短暂恢复再隐藏及一次已经过期的回调。两条路径都要收齐六种表情并正确退出。若已单独准备过历史 v8 包，加 --v8 可将其纳入测试。

~~~powershell
python -B -m unittest OrbitDesk.band.test_passive OrbitDesk.test_observer
python -B -m OrbitDesk.phone.integration
python -B -m OrbitDesk.phone.integration --observe
~~~

## 真机通话的只读验收

先在星眸桌搭里确认选中的桌搭、Dot 绑定及收音选项。开始通话前，在当前用户的终端运行一次下列命令。另开媒体时请使用平时的输出设备。在线通话会向 ChatGPT 发送声音。

~~~powershell
python -I -B OrbitDesk/qa/call_trial.py --trigger KEYWORD --seconds 180
~~~

程序只读星眸的短期状态，限时 1 至 1800 秒，默认 180 秒。它不发起通话，也不打开录音、网页、蓝牙设备或登录资料。换用 KEY、TRAY、PANEL 可分别检查桌搭按键、托盘和独立控制面板。需要在待机服务里提前启用对应入口。看到 READY 后，只触发一次，然后向 Dot 问一个问题。听到实际回答后结束通话，等到输出最后一行。

| 结果 | 含义 |
| --- | --- |
| WAIT 或 NOT_READY | 服务还未就绪或观察结束时仍未就绪。先看 station，例如 DOCK_OFFLINE 表示没有可用的指定桌搭音频设备 |
| NO_TRIGGER | 程序就绪后没有看到所选的新触发 |
| TRIGGER、DIAL、CAPTURE、DUPLEX | 依次表示出现了新触发、页面接受拨号、看到桌搭麦克风及同次通话的双向设备活动。采样时可能跳过短暂的中间状态 |
| SIGNAL | 本轮同时看到通话界面和桌搭输出信号，尚未证明声音内容或人耳实际听见 |
| COMPLETE | 已有上述信号且以 ENDED 或 STOPPED 结束。只有这个状态返回退出码 0 |
| OPEN_AT_CUTOFF 或 INTERRUPTED | 已看到界面和信号，但限时结束时未观察到挂断，或通话中途出现异常 |
| NO_PROOF 或 INVALIDATED | 本轮证据不足，或计数、时序、来源、待机心跳发生冲突。检查原因后重试 |

timing_ms 是同一轮相对触发时刻的毫秒数。旧记录的成功标志、其他入口的触发和过期状态不会算作这次成功。观察器不保存日志。结束观察不会挂断真实通话。需由本人确认是否听到目标 Dot 的回答、普通媒体是否仍在其他设备播放、手环是否显示预期表情。服务侧信号无法独立证明这三项。没有新触发或没有完整观察到结束时返回 2，Ctrl+C 可提前停止观察。

独立运行 python -B -m unittest OrbitDesk.qa.test_call_trial 检查记录判定。离线联调命令还会将每次写出的状态交给同一套判定逻辑，模拟通话和真实账号的验收要分别记录。

## 离线通话联调

先按上面的离线测试步骤准备 tests312 环境，确认 Node.js 已在 PATH 中。直连回放要用测试环境里的 `cryptography`，请使用下面指定的解释器。所有命令从项目根目录运行。

~~~powershell
$py = '.\OrbitDesk\.build\tests312\Scripts\python.exe'
powershell.exe -NoProfile -File OrbitDesk/qa/build.ps1
& $py -B -m OrbitDesk.qa.dotlab
& $py -B -m OrbitDesk.qa.session
~~~

第一条在独立目录编译测试宿主。第二条用 Windows WebView2 和内存中的虚构页面验证昵称、顶部通话按钮、音频路由及设备掉线。该宿主与用户登录目录分离，拒绝页面权限、外部资源和真实设备。第三条使用模拟按键、音频计量和本地的通话测试页，运行语音服务，记录各阶段耗时。它把正常和故障时的表情序列经 Windows 直连代码交给随包的 V1 编译页，逐次检查保亮回执和递增帧号。默认只需要电脑上的测试依赖和 Node.js，无需手机或 Java。输出 WINDOWS_V1 表示模拟回放通过，无法证明实物已亮屏。

如果另行准备了本项目 Kokoro 合成测试模型，可加 --wake，经离线关键词模型触发。若要同时复查 v8 至 v15 的旧手机中转兼容性，再准备历史手环包和手机开发工具，加上 --prior。所有合成音频都在内存中处理，不实际播放。

使用 --wake 时，连续通话用例先运行三次加速的 30 分钟待机轮换。每次用静音帧、返回码 6 和模拟已过时间触发轮换。检查旧输入关闭、通话页面从未拿到授权、绑定复核和待机试次失效，再用独立的三次合成触发测试正常结束与恢复。IDLE_ROTATIONS 给出三次复核耗时，RETURN_MS 给出从释放到重新待机的耗时。两者都不代表实物性能。通话正常归还或空闲轮换合计最多沿用页面七次，第八次重新装载。若设置变化、时间异常、出现别的音频会话或无法确认身份，程序会放弃沿用页面。

另可执行 `python -B -m OrbitDesk.qa.timed_idle --half-hour`。该测试需要事先执行上面的 qa/build.ps1，使用独立的本地静音 WebView2、真实 30 分钟时钟和静默待机逻辑。通过模拟音频计量与一次本地托盘触发验证轮换和再次待机。脚本不使用账号、硬件或真实按键，测试期间不要重新编译相同的测试宿主。

### 挂断后重新唤醒与掉线恢复

在上面的隔离 WebView2 环境中准备好同一份离线 Kokoro 模型、NumPy、SciPy 和 sherpa-onnx 后，可运行 `python -B -m OrbitDesk.qa.timed_wake --smoke`。程序用通用演示词和内存中的合成声音数据测试三次唤醒、第二次前的单独挂断词、待机轮换、权限归还和表情变化。没有账号、硬件或真实媒体。使用 `--wall` 替代 `--smoke` 可按实际时钟运行，第一段挂断后等待 19 分 10 秒再给第二次口令，下一段挂断后等待 30 分钟换一次模拟输入流，再给第三次口令。三次都收到独立触发且结束后再次就绪才算通过。加上 `--linger` 可模拟每 250 毫秒上报一组数据的情形。收音结束后先保留一次播放峰值，再提供连续为零的结果。检查条件包括同一页面的两次入口核验、至少 780 毫秒连续为零、撤销媒体许可、复查音频空闲、重新就绪，以及三次各自独立的触发。时延仅用于回归比较。

在 Windows 上运行 `python -B -m OrbitDesk.qa.timed_reconnect --all` 可顺序检查七种掉线场景。也可单独指定 `normal`、`disabled`、`partial`、`foreign`、`locked`、`switched` 或 `cold`。每轮通常约 41 至 88 秒。使用真实计时和临时状态目录，模拟收放音端口、等待程序与身份复核。回连入口只计数，调用真实收音、拨号、按键或外部进程会导致测试失败。测试输入组合了不同的时间间隔，不应作为某次真实中断的录制文件使用。

### 本地唤醒的对照试说

安装上文的可选离线合成模型和 SciPy 后，运行 `python -B -m OrbitDesk.qa.pair_compare`。脚本按每块 100 毫秒模拟单次试说，在相同合成输入上比较两种独立识别结果和界面实际使用的双模式测试。只把当前模式命中前或满 10 秒前的结果计入对照。用临时目录替换状态输出，封闭真实设备、拨号和页面入口。输出四种组合的次数，没有音频或设备信息。该检查不评估真实房间中的唤醒率。

## 唤醒词字表

发行包内已提供预生成字表和 pypinyin 许可，无需用户安装 Python。重新生成时运行以下命令，核对输出的字表哈希和已固定的版本。

~~~powershell
python -B -m pip install --require-hashes --no-deps --target OrbitDesk/.build/phrase-tools -r OrbitDesk/phrases.lock
python -B OrbitDesk/build_words.py
powershell.exe -NoProfile -File OrbitDesk/test_vault.ps1
~~~

### 通话表情的时序

用 `python -B -m unittest OrbitDesk.test_face_window -q` 检查新鲜通话状态、跨秒读写、延迟队列、预览、工作事件和过期信号。用 `python -B -m OrbitDesk.qa.face_timing direct` 或 `python -B -m OrbitDesk.qa.face_timing phone` 运行桌面直连或手机中转的模拟计时。加 `--quick` 只测前两个场景。请在新进程内使用测试环境，保持断言开启。输入取自合成时间表，临时目录中没有登录资料。两个测试使用内存设备和模拟回执，不访问蓝牙、账号、网页或音频。

每组 20 轮按键和语音交替。每轮触发后约 828 毫秒提供通话界面就绪信号，此前已提供模拟双向音频。随后隔 78 毫秒至 2 秒提供回复信号。rows 每行依次为触发到就绪、就绪到回复信号、触发到发出等待、就绪到电脑选中思考、就绪到发出思考、回复信号到发出工作、回复信号到模拟回执的毫秒数。缺项用 null 表示。按实际调度测量，输出时刻无法表示手环已经绘制。短暂的思考可能跳过。思考发出用时达到或超过该轮就绪到回复的间隔时，单独记为晚到。

直连读取与手机中转接收仅在通话刚进入等待、思考时缩短至约 28 毫秒，各持续最多 1.8 秒。回复时最多 360 毫秒。连续相同状态不会续期。直连发出等待前核对最新通话状态。直连 250 毫秒、手机中转 320 毫秒的最短发送间隔保留。设备恢复和图片同步的时序另行控制。界面中的手动预览与工作信号不会单独触发加速。

### 媒体键挂断后的待机

先按上文构建本地静音测试页。在独立测试目录里使用下面的命令。测试期间不要重新生成测试页。五条命令分别验证按键挂断、音频重新被占用、停止信号与按键同时出现、播放器取回控制后释放、正常结束。每组都要重新收到一次输入才可发起第二通。测试页有独立浏览器进程，按键和音频使用模拟数据。不会发起真实通话。

~~~powershell
python -B -m OrbitDesk.qa.button_cycle toggle
python -B -m OrbitDesk.qa.button_cycle busy
python -B -m OrbitDesk.qa.button_cycle competing
python -B -m OrbitDesk.qa.button_cycle yield
python -B -m OrbitDesk.qa.button_cycle normal
~~~

KEY_REARM 是控制器的内部返回值，不能由本机状态文件设置。只有按键发起、待机不开麦、同一轮从已就绪的挂断监听收到按键、通话界面及输出信号完整、按键进程和旧窗口正常退出时，才额外复查。确认本机选择、绑定和配置没有改变，两次由已选设备的音频计量程序验证空闲，间隔至少 200 毫秒，再按缩短后的等待时间准备新窗口。不沿用旧窗口、按键和收音许可。计量失败、主动停用、页面结束异常或其他触发来源均保留原有保护。状态仍为 STOPPED，按键来源单独记录在 attempt.end_source。语音路径和自动回连开关不变。

只读验收两次正常结束可用 `python -B -m OrbitDesk.qa.call_pair --observe --seconds 240`。默认观察语音唤醒，指定 `--trigger KEY` 改为按键发起。看到 READY 和 AGAIN 再分别触发。观察只计入两次 ENDED，第二次恢复后还要等至少 10 秒的有效心跳。STOPPED 即使知道是按键挂断，也不算正常语音结束。

## 通话设备选择

使用 Windows DeviceInformation 枚举已配对的经典蓝牙音箱，检查用户所选的设备后缀和设备容器的一致性。每次真正启用监听或更换设备时重新核对，音频表和唤醒进程也会检查活动设备。仅预检或读取硬件时不要启动语音。旧版原生客户端使用的 DotCallAudio 不会打入安装包。webdot/build.ps1 构建独立登录和通话窗口，所有打包的音频进程通过 DockTarget.cs 统一选择设备。Windows 声音端点重建时需复核控制台报告。选定设备的信息不应出现在源码或分发包中。

## 离线误唤醒对照

可选开发检查使用与 qa/session.py 相同的本地 Kokoro 测试模型和 SciPy。长时间待机的复现命令如下。

~~~powershell
python -B -m OrbitDesk.qa.wake_idle --quick
python -B -m OrbitDesk.qa.wake_idle --full
~~~

快速检查只测两条清晰样本。完整检查用「你好，星眸」和「你好，星星」分别在普通和严格模式下运行，先接入约 2 秒的背景，再把同一段测试信号放到 29 分 54.1 秒处。背景分为静音、低电平噪声叠加 100 和 510 赫兹的定频信号、起伏噪声与短脉冲。程序按 100 毫秒一块加速处理。输出的 false 是唤醒词出现之前检测到的次数，marks 是从合成片段起点至命中的毫秒数。此项不运行通话宿主和音频设备，也不涵盖真实蓝牙连接、待机重开过程或接通延时。

运行 python -B -m OrbitDesk.qa.wake_compare --quick 使用 3 个合成音色，不带参数则使用 24 个。程序只生成测试信号，不读取个人设置，不访问麦克风，不拨号，不写录音。每种短语各跑干净和模拟窄频两种条件，比较默认识别与加入易混短语后同一段音频的命中次数。唤醒词与连续提问希望高命中，近音、缺字、无关句希望低命中。合成数据不能预测实际房间中的误拨率。

追加 `--strict` 改用另外 24 个合成声线，在同一批声音上比较常规和严格选项。严格模式将 sherpa-onnx 的 keywords_score 从 1.6 降为 0.8。如果最后两个字相同，常规模式会同时检查末字的峰值和平均能量。严格模式检查平均能量。音频分别为直接合成和 300 至 3400 Hz 带通、回声加模拟噪声。测试以 20 毫秒分块输入，汇总完整短句、紧接提问、缺末字、两个近似短句和无关句的命中、丢失及新增。每次使用独立流，结果不代表真实环境的使用表现。

另行运行 `python -B -m OrbitDesk.qa.tail_compare --quick` 验证叠字末尾。去掉 --quick 可检查 64 个合成声线的 1248 条测试，追加 --hold 会在每段测试前加 4.8 秒静音。结果依次给出样本数、未复核的常规模式、复核后的常规模式、仅降低偏好的严格模式、复核后的严格模式。第三组使用新的声线、语句变体和信噪比。使用内存中的声音，不访问麦克风、音箱、账号、手环或待机进程。

叠字判定仅保留最近 140 组连续的 10 毫秒能量和，不保留原始录音。将最后一个预测音节前 60 毫秒至后 20 毫秒的能量与前 320 至前 100 毫秒作比较。常规模式会排除峰值和平均能量都至少下降 16 dB 的候选，无法可靠定位时保留模型判断。严格模式沿用 12 dB 平均能量门槛，无法定位时放弃本次候选。两个模式都只在当前模型命中后检查，沿用这次送入模型的数据，无需额外等待。

普通和严格模式还会复核稳定底噪。先对最多 140 个能量值排序，取从零开始下标为样本数除以十向下取整的值作为背景估计。若末字窗口前至少有 6 组能量大于背景的 4 倍，窗口内峰值不高于背景的 1.6 倍，平均值不高于背景的 1.35 倍，则放弃这次叠字命中。比较的是功率。该逻辑只对已定位的叠字词生效，不延后判定或增加缓存长度。门槛来自合成语音对照，桌搭的降噪和房间混响可能改变结果。

本机单次开麦测试可接收 ENDING 和 SIMILAR 两种固定提示。仅在就绪至超时期间接收，超时未命中时才显示。前者表示末字复核未通过，后者表示额外设置的易混短语参与拦截。提示不含模型文本、音量或时间，不写入待机状态。没有候选或没有提示时保留原来的未命中说明。

使用 `python -B -m OrbitDesk.qa.noise_compare --full` 可以复核这项改动，快速测试改用 `--quick`。需备好本地 Kokoro 测试模型和 SciPy。完整测试用四个词、40 个合成音色，分别处理完整词、连续提问、两种缺末字的读法。干净、带通回声叠加白噪声、带通回声叠加低频起伏噪声共 480 条。对同一输入按 100 毫秒分块，分别比较普通和严格模式在开关底噪复核时的首次命中。新增或推迟命中会中止测试。结果仅输出计数，不会播放或保存音频。

此处的时钟换算针对固定的 sherpa-onnx 2.0.3、模型校验值、decode_chunk_len=32 和单次尾部空白参数。原生 [识别器](https://github.com/k2-fsa/sherpa-onnx/blob/master/sherpa-onnx/csrc/keyword-spotter-transducer-impl.h) 可在一段静音后重置，Python 返回的 [分段时间戳](https://github.com/k2-fsa/sherpa-onnx/blob/master/sherpa-onnx/python/csrc/keyword-spotter.cc) 缺少段的起始时间。因此按解码块进度及 [末字触发条件](https://github.com/k2-fsa/sherpa-onnx/blob/master/sherpa-onnx/csrc/transducer-keyword-decoder.cc) 对齐近期能量。更换模型或运行库时须重新检查静音、分块和半句话。

### 跨唤醒词复测

`python -B -m OrbitDesk.qa.repeat_compare --quick --strict` 使用可选的 Kokoro 多语言模型、SciPy 和固定的八组叠字词。完整测试去掉 `--quick`，会依次合成 26 个声线的完整唤醒词、紧接问题、缺末字、缺末字后接「你好」、缺末字后接「呢」。每个短句各测原声与窄带回声加模拟噪声两种版本，共 2,080 段。按 32 至 100 毫秒的分块送入，不访问实际麦克风或播放设备。

每行按样本数、关闭末字检查的常规模型、当前常规模式、可选的严格模式汇总命中数。若末字检查使常规模式新增或推迟触发，测试会失败。严格模式使用不同的模型偏好，单独统计。前两种短句希望命中，后三种希望拒绝。不要合并成单个准确率，同一套合成声线的结果不能代表房间中的误唤醒频率。

### 易混短语复核

已另行准备默认合成测试所需的 Kokoro、SciPy 和 Python 依赖时，可运行下面的短测试。离线模型检查不读取用户的唤醒词或麦克风，也不拨号。省略 --quick 可对比三个分组的全部合成样本。

~~~powershell
python -B -m unittest OrbitDesk.voice.test_veto OrbitDesk.voice.test_kws OrbitDesk.qa.test_wake_compare
python -B -m OrbitDesk.qa.tail_compare --guard --quick
~~~

--guard 同时为两组保留相同的易混短语，按 100 毫秒送入相同输入。输出每种短语的样本总数、常规判定、常规加复核、严格判定和严格加复核的命中数。复核侧与原判定共用一个本地模型，每个识别实例用第二条解码流提高指定易混读音的比重。若当前或上一个解码步明确判为易混短语，就阻止这次触发。复核流的结果不会主动触发通话。每次重新开始会丢弃两条流的历史。未选择额外易混读音时只建一条流。已内置的旧版易混读音不会被重复添加。

复核会占用额外计算资源。两组都应检查正确唤醒、说到一半、同音、近音、静音和连续提问。合成输入不能代替在实际桌搭上通过「开麦测试」比对。测试中应沿用原有输入输出设备，不需要登录 Dot。

## 独立进程检查

从项目根目录运行下列检查。MCP 检查使用隔离的临时主目录，只枚举工具与 hooks，不创建对话、发送消息或信任事件。可选的 --codex 参数接受本机 Codex CLI 可执行文件路径。渲染检查只测试当前项目的页面、向导与展开状态，不访问登录窗口。

~~~powershell
python -B -m OrbitDesk.check_events
python -B -m unittest OrbitDesk.test_localplugin OrbitDesk.test_events OrbitDesk.test_wordcheck OrbitDesk.test_live -q
python -B -m OrbitDesk.check_localplugin --package
$env:ORBIT_TEST_PAGES='1'
$env:ORBIT_TEST_DIR=(Resolve-Path .\OrbitDesk\.build).Path
$result=Start-Process -FilePath (Resolve-Path .\outputs\OrbitDesk-1.0.2-win64\OrbitDesk.exe).Path -ArgumentList '--render-test' -WindowStyle Hidden -PassThru -Wait
$result.ExitCode
~~~

渲染测试在独立窗口中运行，不会因主窗口已打开而跳过。渲染结果为 0 且设置了有效的 ORBIT_TEST_DIR 和 ORBIT_TEST_PAGES 后，应核对生成的页面截图和进程返回值。另加 ORBIT_TEST_DETAILS=1 会拍摄滚动区和二级弹窗。使用 ORBIT_TEST_EXPRESSIONS=1 并设 ORBIT_TEST_SCENE=live、speaking 或 legacy，可在隔离的示例数据下检查联动、通话和旧版手环。10 至 22 按顺序对应首页、设备、模拟安装进度、通话、按键、表情、创作提示、诊断、音箱、首次配对、手机、设置引导及插件说明的布局异常。30 表示创作提示没有包含测试主题。安装进度仅修改本地测试窗口中的显示，未下发安装命令。渲染测试会在系统临时目录建立独立的用户配置和 WebView2 缓存，不使用日常绑定和唤醒词。临时目录或用户目录不可用时可能返回 17。截图仍可能反映蓝牙设备是否已连接，请核对后再分享。开发用 verify_words.py 另需本机实验语音合成模型，发行安装包不依赖它。

### 本机 Codex 插件的验证

check_localplugin 使用临时目录隔离 Codex 主目录、用户配置和星眸设置。它会在该目录生成目录清单、插件声明、MCP 配置及事件四个 JSON 文件，重复执行安装和移除，经本机 CLI 的 app-server 读取工具与事件。它不运行用户任务或信任任一事件。自动安装仅支持 localplugin.py 固定的 npm 版 x64 Codex CLI 0.159.2。其他安装位置或版本可使用手动配置。

更新该范围前需要复查 CLI 的官方来源、数字签名、摘要与参数兼容性，再在隔离环境复验。仅看到插件列表中的「已安装」不足以判断功能可用。核对 3 项工具、6 类未信任的工作事件及移除后的空列表。当前兼容格式为 .codex-plugin/plugin.json 和 .mcp.json。生成的本机目录含绝对路径，不能收入发行包。

## 手环端

先在 watch 目录执行 npm ci。回项目根目录运行 `python -B OrbitDesk/watchNext/build.py`，检验 V1 的源码及编译包。加 `--archive` 可单独复核 v13 和 v15，详见 [手环构建说明](watchNext/README.md)。用 `powershell.exe -NoProfile -File .\OrbitDesk\test_upload.ps1` 检查安装进度消息边界，运行 `python -B -m unittest OrbitDesk.band.test_install` 检查安装超时与版本复核。

可选的历史 v10 实验包从同一套 v9 源码生成。先在 watch 目录安装锁定的依赖，再回到项目根目录运行 python -B OrbitDesk/watch10/build.py。脚本独立编译到 .build 下的新目录，检查原始页面和从 RPK 读出的脚本。不会改变 v9、固定包或任何已连接设备。细节见 [v10 开发说明](watch10/README.md)。

OrbitDesk/watch/src 是 v9 的独立源码。用 npm ci 安装 watch 目录的锁定依赖，再在该目录运行 npm test 和 npm run build。开发机生成固定版本的 make_watch.py 脚本还支持从 work/vela-diag 基线和三个内置包生成手环代码，它在 work/vela/node_modules 查找 aiot-toolkit 2.0.5 和 pngjs 7。脚本不会触碰设备。重新打包的制品可能会因时间戳和 SDK 配置具有不同哈希。

增加套装时，用 faces/facepacks.py 验证并导入。构建时可以给 make_watch.render 的 choices 参数传三个已校验的 ID，在独立暂存目录生成新资源。修改版本号，检查手环的内存、包体和渲染效果，再使用自己的发行签名。禁止将不受信任的代码混入手环包。重建后必须显式复核版本、签名、文件哈希和传输测试，再维护 band/__init__.py 中的信任信息。不在源码包中附带私钥、登录配置或设备认证信息。

## 诊断回放

用测试数据或经本人同意记录的脱敏回执，离线复查当前版本的连续动画时长。此检查从标准输入接收 UTF-8 JSONL，不连接设备，不读用户配置，不向标准输出复述日志。普通联动只保存摘要，不能用诊断摘要代替原始测试回执。

~~~powershell
python -B -m unittest OrbitDesk.qa.test_replay OrbitDesk.band.test_health OrbitDesk.band.test_recovery -q
$OutputEncoding=[Text.UTF8Encoding]::new($false)
Get-Content -Encoding UTF8 .\回执样本.jsonl | python -B -m OrbitDesk.qa.replay
~~~

每行最多 4096 字节，总量最多十万行。每行使用同版 v8 至 v16 的桌宠回执对象，另附电脑单调时钟整数毫秒 monotonic_ms。若跨电脑重启或更换桌宠版本，请分文件检查。v11 和 v13 按协议 9 上传 build 字段，v12、v14、v15 和 v16 按协议 10 上传 build 字段。混用同协议的不同构建会被拒绝。level_receipts 只统计携带有效亮度字段的回执，同一次读取可能出现在多条回执中。时长来自同一阶段连续保亮且动画增长的回执，不包含隐藏间隔，不能证明屏幕光学状态。

## 原创表情和安装模拟

在项目根目录，用已安装 Pillow 的 Python 3.12 运行以下命令。先按上文安装直连组件依赖，确保 Node.js 在 PATH 中。不要使用正在联动的手环作为测试对象。

```powershell
$env:PYTHONPATH=(Resolve-Path .\OrbitDesk\band\.deps).Path
python -B -m unittest OrbitDesk.creator.test_kit OrbitDesk.creator.test_compiled -q
```

第一组重新绘制「桃心脉冲」，检查 48 张 PNG、动画时长、导入和创作包。第二组以模拟设备、串口和时钟执行 V1 新装及旧版到 V1 更新，载入固定摘要的手环页面构建产物，检查图片传输、六种状态、退出及供电查询时序。只执行本项目固定校验的构建产物，禁止将外部 RPK 直接交给测试程序。

模拟通过说明本项目的收发实现相互兼容。真实手环仍需核对固件、安装授权、文件存储、图像解码和目视结果。图片传输和切换确认期间暂停电量查询。

## 六种表情与前台保亮

~~~powershell
python -B -m unittest OrbitDesk.test_checkfaces OrbitDesk.qa.test_sweep OrbitDesk.qa.test_soak -v
python -B -m OrbitDesk.qa.soak --include-v8
python -B -m OrbitDesk.qa.bandlab
powershell.exe -NoProfile -File OrbitDesk/test_phone_kit.ps1
~~~

`test_sweep` 使用桌面实际的命令、回执解析、直连或手机中转流程。测试通过内存通道驱动固定摘要的 历史版本及 V1 编译页面，模拟蓝牙、手机、Vela 和时间。两条路径均验证六次回报、有新帧、退出回收，另测模拟来电令轮测在第 2 个状态停下。Java 端的检查另见手机互联说明。保亮测试的覆盖范围见 [SOAK.md](qa/SOAK.md)。`python -B -m OrbitDesk.qa.bandlab` 从白名单源码和固定开发包生成 `outputs/OrbitDesk-BandLab-1.9.zip`，把示例回执、预期结果、文件校验表一并放入。若目录中已有内容不同的同名包，新文件会用自身 SHA-256 的前 12 位作后缀，保留旧版复核所需的原包。写入前在隔离目录运行离线检查并复核模拟结果，不读取真实设备记录。另用 `python -B -m unittest OrbitDesk.test_pace -q` 核对同一序列合并前后的计数、单次工具动作、长任务、时钟变化、用户输入、手动预览和通话优先级。

`test_phone_kit.ps1` 使用独立临时目录测试 APK 和 V1 RPK 的原生导出。正式程序只从本机包中读取指定的常规版快应用，检查长度及 SHA-256，以新建文件方式导出并从原文件句柄复核。该过程不接触设备。

## 绑定检查与中断回放

~~~powershell
powershell.exe -NoProfile -File work/ptt/webdot/build.ps1 -Target Setup
powershell.exe -NoProfile -File OrbitDesk/qa/test_binding_flow.ps1
python -B -m unittest OrbitDesk.test_inspect OrbitDesk.band.test_incidents OrbitDesk.band.test_pending OrbitDesk.qa.test_replay -q
Get-Content -LiteralPath .\receipts.jsonl -Encoding UTF8 | python -B -m OrbitDesk.qa.replay --history
~~~

最后一条可选，需要本人的测试回执。默认回放只给汇总。加 `--history` 时只返回最近六条中断、相对时间及可选数字错误码。手机中转目前不转发保亮错误码。回放不会触发蓝牙命令。保亮超时回归测试还会在真实编译的页面中模拟一次丢失的回调，并确认历史累计值不再阻止后续验证。

自检窗口在 `DotSetup.exe --check-binding` 内独立运行，前端不能传入昵称、网址或脚本。只接受固定退出码。页面载入前通过 [WebView2 配置接口](https://learn.microsoft.com/en-us/microsoft-edge/webview2/reference/win32/icorewebview2profile4) 检查是否残留输入授权，整个检查期间拒绝新增权限。测试使用 .invalid 内存页面，不访问真实账号。在测试页面中验证正确匹配、临时匹配、昵称错误、入口缺失或重复、未能确定、要求登录和地址变化。

## 真机验收

1. 准备本人的 9 NFC 授权和一台没有其他管理程序占用该手环的 Windows 电脑。在设备页发现并验证手环。若没有设备授权，停在验证前。切勿把密码或设备授权信息粘贴入对话。
2. 首次安装或以相同签名从已知低版本升至 V1。确认机主授权、应用标识、版本与手环回执，手环停在应用列表时手动打开。切勿因未收到运行回执反复安装。
3. 逐项选择三个套装，每次点「轮测六种表情」并确认 6 / 6。分别核对手环回报的套装与帧数、实际画面方向、动画、长按退出及系统返回。再次启动后，静置至少 20 分钟。模拟结果和保亮请求的返回码不能替代目视观察。
4. 在设备页查找已配对的桌搭，核对蓝牙尾号和音频设备。确认选择后，在本人独立登录窗口确认 Dot，勾选麦克风使用授权。唤醒后核对后台命中、拨号、双向音频、语音信号及手环回执。播放独立媒体，确认显示器没有串音。退出语音后检查麦克风是否返回本地待机。
5. 关闭唤醒、结束直连，检查重启行为和设备释放。安装更新前先关闭旧进程。保存脱敏报告及软件、手环、固件版本。
