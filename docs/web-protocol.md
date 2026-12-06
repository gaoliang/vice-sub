# 局域网副屏协议

## 请求

服务器默认端口 8732。打开启动时生成的 `http://<host>:<port>/#key=<pairing-key>`。网页从片段读取配对密钥，通过请求头 `Authorization: Bearer <pairing-key>` 访问接口。配对密钥随服务进程重启更新。

| 方法和路径 | 作用 |
| --- | --- |
| `GET /` | 响应式网页 |
| `GET /api/state` | 最新识别状态、字幕及歌曲 |
| `POST /api/listen` | 让宿主开始 Mac 麦克风收音 |
| `POST /api/stop` | 让宿主停止麦克风收音 |

两个 POST 请求使用空请求体。控制请求受当前宿主状态约束。回放录音时，网页继续显示回放字幕。网页启动的收音使用 Mac 的系统麦克风授权。

## 宿主进程通讯

`core/server/companion.py` 服务可作为独立宿主子进程运行。参数 `--web-root` 指向网页资源目录。`--bind` 默认绑定回环地址，macOS 宿主会传入所选 Wi-Fi 或以太网接口的 IPv4 地址。端口可通过 `--port` 配置。stdin 和 stdout 均使用逐行 UTF-8 JSON。

- 服务启动通过 stdout 发出 `{"type":"ready","url":"…"}`。启动失败通过 `type: "error"` 发出详情。
- 宿主通过 stdin 发送 `{"type":"state","state":{…}}`。状态提供 `phase`、`source`、`canListen`，以及可选的 `captions`、`song`、`matched` 和 `radio`。
- 网页发起控制时服务通过 stdout 发出 `{"type":"control","request":"…","action":"start"}`，或 `action: "stop"`。宿主完成状态更新后，通过 stdin 发出 `{"type":"ack","request":"…"}`。
- `source` 表示 `none`、`mac`、`windows` 或 `recording`。网页可停止 Mac 或 Windows 的实时收音，回放由桌面端负责控制。
- 关闭 stdin 可结束服务。音频输入与字幕识别进程的生命周期由宿主管理。

字幕条目包含 `source_text` 和 `translated_text`，并可携带 `channel`、`source_kind`、`title`。歌曲包含 `title`、`artist`，以及短暂失锁时的 `reacquiring`。网页协议只传递显示所需信息。原始 PCM 留在宿主设备内。

## 在其他平台复用

新宿主负责捕获本地音频、加载所需的用户资源、更新网页状态和按需响应控制请求。PC 可以复用这套 Python 服务和静态网页。原生移动端可以从相同状态接口取字幕，也可以作为一套独立宿主实现本地音频路径。
