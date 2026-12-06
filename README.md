# 罪城同声 · ViceSub

ViceSub 是 GTA VI 的离线字幕工具。macOS 版支持电台、播客、歌曲、街头对白和警频，并可将字幕和曲名显示到局域网网页。Windows 支持电台与播客，Android 支持电台与播客、歌曲与歌词、路人对白。支持简中界面、English 界面和三种字幕显示模式。

## macOS

1. 打开 ViceSub，直接从「更多操作 → 试播示例」体验。支持 macOS 13 及以上的 Intel 和 Apple 芯片 Mac。安装包自带对应的 Python 3.12 和识别依赖，用户无需安装 Python、Homebrew 或 Xcode，也无需执行安装脚本。
2. 在「资源管理」按需下载并启用识别库。安装后可以离线使用。已有旁听版本的资源和偏好可继续使用。
3. 让电视外放游戏声音，再点「开始监听」。也可以用「回放录音」打开本地文件。
4. 把 Mac 放在电视旁时，可开全屏，再在「阅读设置 → 字号」选择「远看加大」。界面语言和字幕语言可以独立切换。

## Windows 和 Android

- **Windows x64** 解压整个压缩包再打开 `ViceSub.exe`。在 App 内下载电台库后，可用麦克风或 WASAPI 扬声器回环收音，也可回放 PCM WAV。
- **Android** 安装 APK 后，在「资源管理」按需下载，可同时启用多项资源。允许麦克风权限即可监听。支持 64 位 ARM 和 x86，离开前台时停止收音。
- 两个平台都在设备上运行识别，内置 Python，识别资源另行下载。已提供[构建、签名与测试说明](docs/platforms.md)。

## iPad 和手机副屏

1. 让设备和 Mac 连到同一局域网。
2. 在 Mac App 点「网页副屏 → 开启网页副屏」，用设备扫描二维码或打开复制的链接。默认端口是 8732。有多个网络接口时，选手机或平板所在的 Wi-Fi 或以太网地址。
3. 在 Mac 点「开始监听」，也可以在网页点「开始 Mac 收音」。首次使用时在 Mac 上允许麦克风权限。
4. 网页实时显示字幕、电台状态和歌曲信息。点「横屏全屏」可放大字幕，浏览器支持方向锁定时会自动切换到横屏。看到提示时，手动横过设备即可。副屏的字幕语言可以单独选。收音和识别都由 Mac 完成，网页通过局域网接收显示数据。

配对链接每次启动网页副屏都会更新。它允许查看字幕和控制 Mac 收音。请在可信局域网使用，并把链接留给自己的设备。

## 项目目录

| 路径 | 内容 |
| --- | --- |
| `apps/macos/` | SwiftUI/AppKit 界面、AVFoundation 收音、打包脚本 |
| `apps/windows/` | Windows x64 UI、麦克风与 WASAPI 回环、独立运行时打包 |
| `apps/android/` | Android 原生 UI、AudioRecord 和内置识别运行时 |
| `apps/web/` | 手机、iPad 和桌面浏览器共用的副屏 |
| `core/recognition/` | 本地识别进程和资源安装逻辑 |
| `core/server/` | 局域网服务，按宿主协议读取字幕与状态 |
| `docs/` | 宿主协议和平台接入说明 |

macOS 识别进程读取分帧的单声道 Float32 PCM 并返回逐行 JSON。Windows 和 Android 复用同一识别核心，在本机进程内运行识别。[协议说明](docs/web-protocol.md)

## 构建与验证

macOS 构建需要 Apple Command Line Tools。

```sh
bash apps/macos/Scripts/fetch.sh .build/downloads
bash apps/macos/Scripts/build.sh .build/downloads
ditto -c -k --sequesterRsrc --keepParent dist/ViceSub.app dist/ViceSub-macOS.zip
```

以下命令验证安装包中的识别进程和网页服务。

```sh
APP="$PWD/dist/ViceSub.app"
RUNTIME="$APP/Contents/Resources/Runtime/$(uname -m)/bin/python3.12"
env PATH=/var/empty "$RUNTIME" -E -B -s apps/macos/Scripts/verify.py "$APP"
env PATH=/var/empty "$RUNTIME" -E -B -s -m unittest discover -s core/server -p 'test_*.py'
```

开发构建使用 ad hoc 签名。面向公众分发前需要 Developer ID 签名和 Apple 公证。

## 数据与上游

- 电台与播客直接来自 [GTAVI-Radio-ZH 2026-12-03-r3](https://github.com/liusihang/GTAVI-Radio-ZH/releases/tag/2026-12-03-r3)。
- 歌曲与歌词、NPC、警频来自 [LocalizationPlus 2026.12.06](https://github.com/liusihang/Veyra-LocalizationPlus/releases/tag/localizationplus-db-2026.12.06)。警频首次安装建议预留约 12 GiB。
- 识别器基于 GameSub。上游源码版本固定在 [下载脚本](apps/macos/Scripts/fetch.sh)，构建时随识别器保留上游 GPL-3.0 许可。
- 仓库只包含应用源码和资源清单。字幕库、识别索引、录音和安装包分别下载或本地生成。[下载来源与备份说明](docs/resource-backups.md)

## 许可证与作者

ViceSub 的项目源码采用 [GPL-3.0-only](LICENSE)。GameSub 保留上游许可和声明。游戏内容、商标和第三方资源归各权利人所有，ViceSub 是非官方工具。

作者 Gao Liang · [个人主页](https://gaoliang.me) · [个人 GitHub](https://github.com/gaoliang)

## English quick start

ViceSub bundles its runtime on macOS, Windows x64, and 64-bit Android. Windows recognizes radio and podcasts. Android also offers music lyrics and street dialogue resources. On macOS 13 or later, all recognition libraries and the LAN web viewer are available. Open ViceSub, install the recognition resources you want, and start listening to game audio from your TV. Start **Web viewer**, then scan its QR code on a phone or iPad on the same network. Select **Captions** to choose Chinese, bilingual or English, or use **Landscape full screen** for larger captions.
