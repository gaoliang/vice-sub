<div align="center">
  <img src="assets/ViceSub.png" width="112" alt="ViceSub 声波图标">
  <h1>罪城同声 · ViceSub</h1>
  <p><strong>电视旁，多一块字幕屏。</strong></p>
  <p>面向 GTA VI 的本地音频识别与双语字幕副屏</p>
  <p><a href="https://github.com/gaoliang/vice-sub/releases">下载安装包</a> · <a href="#macos-从源码构建">macOS 自编译</a> · <a href="#english">English</a></p>
</div>

ViceSub 用电脑或手机的麦克风听电视外放，匹配本地资源库，显示电台、对白和歌曲信息。只需要把设备放到电视旁。字幕支持中文、英文和双语，桌面端还能让同一局域网里的设备显示横屏大字。

## 下载

| 平台 | 使用方式 |
| --- | --- |
| **macOS 13+** · Apple 芯片及 Intel | 从源码构建并在本机打开 `ViceSub.app`。GitHub 草稿中的 Mac 包用于开发测试。 |
| **Windows 10/11** · x64 | 从 Releases 取 ZIP，完整解压，打开 `ViceSub.exe`。支持麦克风和 WASAPI 扬声器回环。 |
| **Android 7+** · arm64-v8a / x86_64 | 从 Releases 取 APK，安装后允许麦克风访问。当前测试运行时面向 4 KiB 内存页设备。 |

[GitHub Releases](https://github.com/gaoliang/vice-sub/releases) 提供三平台构建、版本说明和 SHA-256 校验值。当前 0.5.0 为发布草稿。识别资源在 App 中按需下载。

## 开始使用

1. 打开「资源管理」，下载并启用所需资源。macOS 和 Windows 也可以先播放内置的双语示例。
2. 让电视外放，再点「开始监听」。桌面端也可以回放本地 PCM WAV。
3. 在桌面端开启「网页副屏」，用同一局域网里的 iPad 或手机扫描二维码。可以独立切换字幕语言，也可以开启横屏全屏。

| 功能 | macOS | Windows | Android |
| --- | :---: | :---: | :---: |
| 电台、播客、歌曲与歌词、路人对白 | ✓ | ✓ | ✓ |
| 警用电台 | ✓ | ✓ | |
| 中文、英文及双语字幕 | ✓ | ✓ | ✓ |
| 多库并行、GitHub 自动换源 | ✓ | ✓ | ✓ |
| 局域网网页副屏、WAV 回放 | ✓ | ✓ | |
| WASAPI 扬声器回环 | | ✓ | |

## 界面预览

<p align="center">
  <img src="docs/screenshots/web-companion.png" width="620" alt="ViceSub 网页副屏显示歌曲与双语字幕">
  <img src="docs/screenshots/android-captions.png" width="164" alt="安卓版现场识别播客时显示双语字幕">
</p>

左侧是载入了演示内容的网页副屏，右侧是 Android 实机收音时的双语字幕。

<a id="macos-从源码构建"></a>
## macOS 从源码构建

在自己的 Mac 上构建和运行，无需购买 Apple Developer Program 会员。准备 Apple 命令行开发工具和 eSpeak NG。若已使用 Homebrew，可运行以下命令安装这两个构建依赖。

```sh
xcode-select --install
brew install espeak-ng
```

获取源码并构建 Universal App。

```sh
git clone https://github.com/gaoliang/vice-sub.git
cd vice-sub
bash apps/macos/Scripts/fetch.sh .build/downloads
bash apps/macos/Scripts/build.sh .build/downloads
codesign --verify --strict dist/ViceSub.app
open dist/ViceSub.app
```

构建会把匹配架构的 Python 和识别依赖打进 App，完成后可从 Finder 打开 `dist/ViceSub.app`。若 eSpeak NG 装在非标准位置，构建时设置 `VICESUB_ESPEAK` 为其可执行文件路径。首次启用麦克风时，macOS 会请求授权。公开分发使用 Developer ID 签名和 Apple 公证。[Apple 公证文档](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)

## 资源、许可证与上游

- 电台与播客来自 [GTAVI-Radio-ZH](https://github.com/liusihang/GTAVI-Radio-ZH/releases/tag/2026-12-03-r3)。音乐、路人对白和警频来自 [LocalizationPlus](https://github.com/liusihang/Veyra-LocalizationPlus/releases/tag/localizationplus-db-2026.12.06)。
- App 优先从上游下载。传输或校验失败后会换到 ViceSub 的 GitHub Release，仓库公开后备用链接可匿名使用。[资源与校验说明](docs/resource-backups.md)
- ViceSub 源码采用 [GPL-3.0-only](LICENSE)，识别器基于 GameSub。演示文稿是原创文字，示例音频由 eSpeak NG 合成。游戏、商标和第三方数据归各自权利人。ViceSub 是非官方工具。
- [Windows 和 Android 构建](docs/platforms.md) · [发布与验收](docs/releasing.md) · [网页协议](docs/web-protocol.md)

作者 [Gao Liang](https://gaoliang.me) · [GitHub](https://github.com/gaoliang)

## English

ViceSub is an unofficial GTA VI audio companion. It listens to TV audio with a microphone, matches locally downloaded fingerprints and displays captions or the current song. Choose Chinese, English or bilingual captions. Start the LAN web viewer from macOS or Windows to use a phone or tablet as a second screen.

[Release downloads](https://github.com/gaoliang/vice-sub/releases) · [Build macOS from source](#macos-从源码构建) · [Windows and Android builds](docs/platforms.md)
