# ViceSub 发布与验收

应用包随附运行时和许可证。用户资源由 App 另行下载。审核用的草稿应把测试构建标为预览，公开下载使用相同版本的正式签名构建。

| 平台 | 拟公开发布的附件 | 发布前验证 |
| --- | --- | --- |
| macOS | 同时支持 arm64 和 x86_64 的签名 DMG 或 ZIP | 用 Developer ID Application 签名应用及内嵌代码，启用 Hardened Runtime，公证并附加票据。用 `codesign --verify --strict` 和 `spctl -a -vv -t exec` 在 Mac 上检查。 |
| Windows x64 | 完整的便携 ZIP，包含 `ViceSub.exe`、应用文件和运行时 | 对自有启动器使用受信任的代码签名和时间戳。在 Windows 10 和 11 上验证解压启动、麦克风、WASAPI、切换显示器和 100% 到 200% 缩放。 |
| Android | 使用项目长期 release key 签名的 APK | 核对 `apksigner verify --verbose --print-certs`，以及安装、覆盖升级和下载。发布通用包前还需通过 16 KiB 页面尺寸检查。 |

macOS 用户可选 [本机构建](../README.md#macos-从源码构建)。系统生成的临时签名可在构建机上验证，公开包以 Apple 公证结果为准。[Apple 公证流程](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)

Android 用固定的发布密钥对后续版本签名。密钥及口令保存在操作者的安全存储中。调试包采用不同签名，升级到正式签名需要按 Android 的签名规则处理。[Android 应用签名](https://developer.android.com/studio/publish/app-signing) · [16 KiB 兼容性](https://developer.android.com/guide/practices/page-sizes)

发布时固定版本和对应 Git 提交，附件使用版本与平台命名。用 `shasum -a 256` 生成随附的 `SHA256SUMS`，随后读取 GitHub Release 的附件摘要复核。保留测试记录和源码链接。
