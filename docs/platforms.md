# Windows 与 Android 构建

两个版本共用已固定版本和校验值的 GameSub 源码及 GitHub 备用下载。Windows 可同时启用电台与播客、歌曲与歌词、路人对白和警频，支持麦克风、WASAPI 扬声器回环、16-bit PCM WAV 及局域网副屏。Android 可同时启用电台与播客、歌曲与歌词和路人对白。

## Windows x64

构建机安装 Python 3.12、Git、Go 1.19 或更新版本。从仓库根目录运行。

```sh
python3.12 apps/windows/build.py
```

在 Mac 上跨平台打包时，可在命令末尾加入 `--example dist/ViceSub.app/Contents/Resources/Example`，把本次 Mac 构建产生的双语演示一起打包。Windows 用户只需完整解压 ZIP 并打开 `ViceSub.exe`。在不同缩放比例的显示器之间移动窗口时，界面会按目标显示器的 DPI 调整尺寸。

脚本可以从 macOS、Linux 或 Windows 打包。在 Windows 上也可用 `py -3.12 apps/windows/build.py`。脚本下载校验过的 Windows Python，安装 Windows x64 wheels，生成带图标的启动程序。产物为 `dist/ViceSub-Windows-x64.zip`。测试时解压整个目录，打开 `ViceSub.exe`。成品自带 Python、Tcl/Tk 和音频驱动，不需要系统 Python。

在 Windows 真机上分别验证默认麦克风、明确选中的设备、WASAPI 回环和 WAV 回放。若主窗口未打开，可查看 `%LOCALAPPDATA%\ViceSub\startup-error.txt`。

## Android

构建机准备 JDK 17、Gradle 8.9、Android SDK Platform 35、Build Tools 35.0.0、Git 和 Python 3.10。Python 3.10 是本构建使用的 Android SciPy wheel 对应版本。可用环境变量 `VICESUB_BUILD_PYTHON` 指定该解释器的完整路径。

```sh
gradle -p apps/android :app:assembleDebug
```

APK 位于 `apps/android/app/build/outputs/apk/debug/app-debug.apk`。这是本地调试签名。正式分发时使用团队的 release 签名。包包含 Android 7.0 及以上使用的 `arm64-v8a` 和 `x86_64` 两个 ABI。请在真机上验证资源单独下载、旧资源升级后保留、多库同时识别、麦克风授权、转屏、返回前台和关于页的外部链接。

首次启用电台识别时，Android 会从本机数据库准备约 49 MB 的查询索引。后续会复用索引，空间不足时直接查询原数据库。

当前 NumPy 和 SciPy 的 Android wheels 含有 4 KiB 对齐的共享库，调试包优先在 4 KiB 页设备上测试。发布前需换用 16 KiB 对齐的构建，并在对应页大小的设备上验证。[Android 16 KiB 页面支持](https://developer.android.com/guide/practices/page-sizes)

## 电台切换回放

`scripts/replay_radio_switch.py` 接收一个本地单声道 16-bit PCM WAV、同一匹配库中两段参考音频的 ID 和时间区间，以及一段无匹配的干扰音频。测试按 A → B → A 切换，覆盖原始录音、模拟回声、叠加干扰、短交叉淡入淡出以及纯干扰。脚本输出每次切换到确认的耗时、非预期节目和每次匹配的耗时中位数。

```text
python scripts/replay_radio_switch.py <worker-directory> <radio.sqlite> <recording.wav> \
  --first <id-a> <start-s> <end-s> --second <id-b> <start-s> <end-s> \
  --interference <start-s> <end-s>
```

对旧版的 Worker 加 `--legacy` 即可建立对照。为比较匹配耗时，使用相同设备并避免同时执行其他计算密集型任务。

## 图标

`assets/ViceSub.png` 是三个版本共用的图标源图，`assets/ViceSub.ico` 是从同一源图导出的 Windows 多尺寸图标。源图用内置 ImageGen 生成，采用深梅色圆角底、暖白和薄荷绿的小写 `vice sub`，下方的五条圆角竖线组成声波，外缘为透明。
