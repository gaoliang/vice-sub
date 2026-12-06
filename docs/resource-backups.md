# 资源下载与备份

macOS、Windows 和 Android 共用 [资源发布清单](../core/recognition/resources-release.json)。清单记录上游地址、文件名、准确字节数和 SHA-256。平台按自身的识别能力提供选项。

| 资源 | 上游发行 | ZIP 体积 |
| --- | --- | --- |
| 电台与播客 | [GTAVI-Radio-ZH 2026-12-03-r3](https://github.com/liusihang/GTAVI-Radio-ZH/releases/tag/2026-12-03-r3) | 约 122 MB |
| 歌曲与歌词 | [LocalizationPlus 2026.12.06](https://github.com/liusihang/Veyra-LocalizationPlus/releases/tag/localizationplus-db-2026.12.06) | 约 62 MB |
| 路人对白 | [LocalizationPlus 2026.12.06](https://github.com/liusihang/Veyra-LocalizationPlus/releases/tag/localizationplus-db-2026.12.06) | 约 97 MB |
| 警用电台 | [LocalizationPlus 2026.12.06](https://github.com/liusihang/Veyra-LocalizationPlus/releases/tag/localizationplus-db-2026.12.06) | 约 2.11 GB |

开发机的 `dist/ResourceBackups/2026.12.06/` 保存了四个原版 ZIP 和 `SHA256SUMS`。可以在备份目录执行 `LC_ALL=C shasum -a 256 -c SHA256SUMS` 核对。该目录在 Git 忽略范围内。

## GitHub 备用下载

App 优先访问对应的上游 GitHub Release。下载失败、文件大小异常或 SHA-256 不匹配时，会尝试 [ViceSub 备用 Release](https://github.com/gaoliang/vice-sub/releases/tag/resource-backup-2026.12.06) 中对应的 ZIP。两处使用同一文件名、字节数和 SHA-256。备用 Release 随仓库权限管理，仓库公开后可供 App 匿名下载。

更新资源版本时，先上传原版 ZIP 和 `SHA256SUMS`，核对 Release 显示的 SHA-256，再更新清单中的上游和备用地址。GitHub Release 单附件需小于 2 GiB。[Release 限制](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases)

ViceSub 的许可证适用于项目源码。当前上游发行页未列出数据包的再分发条款，公开镜像前应确认资源发布方的分发条件。
