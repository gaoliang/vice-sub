# 罪城同声 · ViceSub

ViceSub 在旁路 Mac 上识别 GTA VI 的电台、播客、歌曲、街头对白和警频，在 Mac 或局域网网页上显示字幕和曲名。支持简中界面、English 界面和三种字幕显示模式。

## macOS

1. 打开 ViceSub，直接从「更多操作 → 试播示例」体验。支持 macOS 13 及以上的 Intel 和 Apple 芯片 Mac。安装包自带对应的 Python 3.12 和识别依赖，用户无需安装 Python、Homebrew 或 Xcode，也无需执行安装脚本。
2. 在「资源管理」按需下载并启用识别库。安装后可以离线使用。已有旁听版本的资源和偏好可继续使用。
3. 让电视外放游戏声音，再点「开始监听」。也可以用「回放录音」打开本地文件。
4. 把 Mac 放在电视旁时，可开全屏，再在「阅读设置 → 字号」选择「远看加大」。界面语言和字幕语言可以独立切换。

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
| `apps/web/` | 手机、iPad 和桌面浏览器共用的副屏 |
| `core/recognition/` | 本地识别进程和资源安装逻辑 |
| `core/server/` | 局域网服务，按宿主协议读取字幕与状态 |
| `docs/` | 宿主协议和平台接入说明 |

Windows 或原生移动端可在 `apps/` 下新增宿主，复用识别和网页协议。宿主负责音频输入、资源目录以及启动和停止。识别进程读取分帧的单声道 Float32 PCM，并返回逐行 JSON。[协议说明](docs/web-protocol.md)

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
- 仓库只包含应用源码。字幕库、识别索引、录音和安装包分别下载或本地生成。

## English quick start

ViceSub runs on macOS 13 or later on Intel and Apple silicon Macs. Python and the recognition dependencies are bundled. Open ViceSub, install the recognition resources you want, and start listening to game audio from your TV. Start **Web viewer**, then scan its QR code on a phone or iPad on the same network. Select **Captions** to choose Chinese, bilingual or English, or use **Landscape full screen** for larger captions.
