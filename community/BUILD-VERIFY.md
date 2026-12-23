# 从源码构建星眸桌搭 1.0.2

始终从仓库根目录运行命令。Windows 构建会携带仓库内校验过的桌宠 RPK。要单独复核手环源码，请看[星眸桌宠构建](../OrbitDesk/watchNext/README.md)。重建桌面程序无需取得维护者的签名私钥。

## 准备环境

在 Windows x64 安装 CPython 3.12 x64、Windows SDK 10.0.26100.0、.NET Framework 4.8、WebView2 运行时和 .NET SDK 8.0.420 x64。使用短路径，避开目录联接、逗号和等号。在项目根目录用 PowerShell 执行以下命令。首次准备会访问 PyPI、NuGet 和小米字体下载站，构建本身使用校验后的本地缓存。

```powershell
python -I -B -X utf8 OrbitDesk/rebuild.py --prepare
python -I -B -X utf8 OrbitDesk/rebuild.py --reproducible
```

程序会在 `outputs/rebuild-随机标识` 生成安装器、便携 ZIP 和 SHA256SUMS.txt。构建包括离线载荷检查和隔离安装、升级及回退测试，不会安装到当前用户账户。开发模式可以省略 `--reproducible`，此时不承诺哈希一致。

下表对应 1.0.2 本地构建，在同一台 Windows 电脑上使用两个独立路径重建。CPython 3.12.10，系统提供的 .NET Framework 引用，Roslyn 来自指定 SDK。编译工具、操作系统补丁或压缩库版本不同可能影响结果。本表仅适用于此构建方式，原开发版安装包仍按各自的哈希核验。

| 产物 | 两次均得到的 SHA-256 |
| --- | --- |
| 安装程序 | `5c9f647819a96f795d9ca300c7b527743f53cfe5cbd6ceb9af4877d44f3677fd` |
| 便携包 | `961f3b435f9d2eafe6fb03d9048192b2de1e6b8b28029ddf2fc9f327e925d27a` |
| 包内 OrbitDesk.package | `2f70bf5c2a9c76a471d983767d01c88b3fd63937d83a06a15aa219b1ca6f8e99` |

验证脚本默认核对表中的清单摘要，下例也指定了同一个值。请先核对发布来源与校验表，再将对应的便携包解压到空目录，例如项目根目录下的 portable。运行下面的命令，验证两个独立的应用数据目录。测试使用模拟配置，读取 Windows 设备枚举状态，不发起连接、通话或录音。运行结束后只保留小型测试目录和合成设置供审阅。

```powershell
python -I -B -S -X utf8 community/verify_profiles.py .\portable --manifest-sha256 2f70bf5c2a9c76a471d983767d01c88b3fd63937d83a06a15aa219b1ca6f8e99
python -B -X utf8 -m unittest OrbitDesk.test_repro
```

### 复核手环应用从 V1.0.1 到 V1.0.2 的切换

确认保留了上面的 portable 文件夹。按[构建说明](../OrbitDesk/BUILD.md)准备 tests312 环境和 Node 后，执行以下本地检查。程序在空白目录用模拟手环确认旧版联动已按目标暂停、传输回读完成、新桌宠只打开一次，并核对 384 张内置图片和 48 个表情状态。这项检查不会访问设备凭据或拨号，也不证明实体屏幕亮度。

~~~powershell
& '.\OrbitDesk\.build\tests312\Scripts\python.exe' -I -B -X utf8 .\community\test-live-upgrade-v1.py .\portable
~~~

请从独立可信渠道核对软件来源和哈希。哈希一致不等同于发行者签名。此版本没有 Windows 发行者签名。

## 源码清单与二次开发

根目录的 `SHA256SUMS.txt` 覆盖 `OrbitDesk/source_archive.py` 中列出的构建输入。发布附件里的同名文件核对安装器、免安装包、更新签名清单、手环应用和社区源码包。修改源码后请在独立开发目录工作，保留原始清单用于比对。`python -B -m OrbitDesk.source_archive` 会在 `outputs` 中生成包含更新清单的构建输入快照。将该快照解压到空目录再重新构建。此快照只用于本地构建，不含仓库外层的许可和发布文档。

## 运行离线回归

参考[测试环境](../OrbitDesk/BUILD.md)准备 Python 测试依赖和 Node.js 22。以下命令用 PowerShell 7 执行，覆盖 Python 用例、前端、模型加载与通话页脚本。部分回环接口测试需要允许本机进程通过临时端口访问 127.0.0.1。

~~~powershell
$py = '.\OrbitDesk\.build\tests312\Scripts\python.exe'
$tests = Get-ChildItem -Path OrbitDesk -Filter 'test*.py' -Recurse -File |
  Where-Object { $_.FullName -notmatch '[\\/](\.[^\\/]+|node_modules)[\\/]' } |
  ForEach-Object { ([IO.Path]::GetRelativePath($PWD.Path, $_.FullName) -replace '\.py$','') -replace '\\','.' }
& $py -B -X utf8 -m unittest -q @tests
node --test OrbitDesk/ui/test_ui.cjs OrbitDesk/ui/test_model.cjs OrbitDesk/faces/test_motion.cjs work/ptt/webdot/test_session.cjs work/ptt/webdot/test_dock.cjs
python -B -S -X utf8 -m OrbitDesk.qa.bandlab
~~~

最后一条命令生成手环独立回放包，并在临时目录重新验收。详见[保亮与退出回归](../OrbitDesk/qa/SOAK.md)和[版本验证记录](../docs/VALIDATION.md)。
