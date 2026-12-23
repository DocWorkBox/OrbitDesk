# 为什么已有设备能直接连接

星眸桌搭的目标是让每位使用者在自己的 Windows 电脑上建立连接。发布包不应携带作者的账户会话、蓝牙地址、设备授权、私钥、录音或 Dot 绑定。以下按 2026 年 12 月 21 日的公开资料和本地测试记录整理。

## 用户要完成哪一种操作

| 情况 | 电脑需要做什么 | 目前的证据 |
| --- | --- | --- |
| 已经在小米运动健康绑定，第一次在这台电脑使用 | 本人登录并授权，选好型号和尾号，按需保存。默认验证后打开已安装的桌宠，等待应用回执 | 星眸 1.0.1 支持核对与导入。0.25.4 和 0.26.0 已在同一台零售手环上分阶段验证账号导入、独立直连和桌宠联动。首次导入后自动联动已通过界面和模拟测试，其他机主的首次使用仍待独立验收 |
| 这台电脑已保存星眸的设备授权 | 核对设备后，选「连接并联动」。如只要查看安装状态，关闭「验证后启动已有桌宠」 | 实测上一版在原管理器退出后独立联动超过一小时，确认六种表情回执。回执不能证明屏幕物理亮度 |
| 出厂后从未绑定 | 先判断手环要求的验证方式。仅对真实支持本地绑定的机型开放本地确认。要求服务器验证时按账户流程处理 | 本地确认已过模拟测试，尚未证明零售手环 9 NFC 支持。不要拿在用的手环测试 |
| Windows 只显示已配对或已连接 | 让用户确认是否另有管理程序占用。系统记录没有证明星眸已取得设备授权 | 现场同一时刻出现「系统已连接」和星眸直连关闭 |
| 换电脑或 Windows 账户 | 重新由机主在新电脑授权。可以移植源码和表情包 | 不复制旧电脑的加密文件、浏览器配置或登录历史 |

## 可复用的部分

[AstroBox 连接说明](https://github.com/lladlam/AstroBoxDocs/blob/main/docs/astrobox/connect.md)描述了登录后自动同步设备授权的流程。[设备管理文档](https://github.com/AstralSightStudios/AstroBox-NG-Plugin-Docs-Content/blob/main/content/docs/usage/cli-and-skills/device.mdx)把首次连接与选择已保存设备分开。这正是同一台电脑第二次连接更简单的原因。

[公开账号源码](https://github.com/AstralSightStudios/AstroBox-NG-Module-Account/blob/main/src/xiaomi.rs)能查到账号登录、二次验证和设备数据类型。[组件依赖](https://github.com/AstralSightStudios/AstroBox-NG-Module-Account/blob/main/Cargo.toml)要求同级目录中的 hostio，而[多仓库清单](https://github.com/AstralSightStudios/AstroBox-NG/blob/main/repos.xml)将 hostio、privaccount 和 privprovider 标记为私有。仅下载账号模块无法满足它声明的全部依赖。该清单没有证明某个特定操作只能用私有代码完成。

[OronBox 账号服务](https://github.com/OronCanopy/OronBox/blob/ca4b604c8a7b211dc53c821e541fb77c550d6842/lib/src/features/accounts/services/mi_account_service.dart)和[设备绑定流程](https://github.com/OronCanopy/OronBox/blob/ca4b604c8a7b211dc53c821e541fb77c550d6842/lib/src/features/devices/services/xiaomi_device_binding.dart)把查询已绑定设备、本地按键确认、向服务器申请新绑定分开。[上游来源说明](https://github.com/OronCanopy/OronBox/blob/ca4b604c8a7b211dc53c821e541fb77c550d6842/THIRD-PARTY-NOTICES.md)列出了 AstroBox 的影响。引用其实现前须逐项检查许可证、附加署名与修改说明。

[小米运动健康云服务第 6.1 节](https://dev.mi.com/xiaomihyperos/documentation/detail?pId=2328)列出了查询绑定设备的能力。公开响应示例没列出用于电脑管理手环的授权字段。不能把登录、读取设备名称或读取电量显示为已完成管理认证。

## 星眸的接入范围

中国大陆区使用 [mifit 0.4.1](https://pypi.org/project/mifit/0.4.1/) 的社区登录组件，优先在独立窗口直接展示小米返回的本轮二维码，另有电脑网页登录入口。扫码时不必加载网页，用户自行在小米端确认。网页首屏加载后遇到无法确认的跳转时，只取消这次导航，后台继续等小米的独立确认。机主勾选同意后才发起请求，系统可能要求额外确认。可主动选「只核对」，此时不连接手环。导入时只处理选中的设备，已有管理器占用时只等待正常释放，超时取消。验证成功后按机主选择加密保存。默认打开已安装的桌宠，关闭该选项可只验证。首次安装和升级另行确认。查询成功、蓝牙验证成功、桌宠联动成功是三个结果。这个流程不负责为新出厂手环签发授权。项目不读取任何原管理器配置，普通用户不需要作者的账号。

## 社区版的验收要求

1. 在无管理器、无历史设备记录的环境安装，初始不绑定 Dot，不选择音箱，不自动开麦。
2. 从用户主动发起的本次登录获取设备候选，仅允许本人选择目标。密码、验证码和账户会话不交给桌宠、网页脚本、日志或项目维护者。
3. 仅在目标唯一、型号匹配、用户确认并通过设备验证后，才可按用户选择保存到当前 Windows 用户。取消、超时、重名、授权失效或其他管理端正在使用时，不写入授权。
4. 开始独立连接，读取电量与应用列表。由用户确认安装或升级桌宠，接收设备回执。核对保亮、切换表情、恢复、退出和再次连接。
5. 更换另一位机主及全新配置重复验证。把真实设备的结果、模拟测试和安装包一致性分别记录。
6. 在用的手环遇到「下载 App 绑定手环」时优先恢复原有连接，避免解绑、恢复出厂或无故进入「连接新手机」。
