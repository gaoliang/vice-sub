# 资源下载与备份

macOS、Windows 和 Android 共用 [资源发布清单](../core/recognition/resources-release.json)。清单记录上游地址、文件名、准确字节数和 SHA-256。平台按自身的识别能力提供选项。

| 资源 | 上游发行 | ZIP 体积 |
| --- | --- | --- |
| 电台与播客 | [GTAVI-Radio-ZH 2026-12-03-r3](https://github.com/liusihang/GTAVI-Radio-ZH/releases/tag/2026-12-03-r3) | 约 122 MB |
| 歌曲与歌词 | [LocalizationPlus 2026.12.06](https://github.com/liusihang/Veyra-LocalizationPlus/releases/tag/localizationplus-db-2026.12.06) | 约 62 MB |
| 路人对白 | [LocalizationPlus 2026.12.06](https://github.com/liusihang/Veyra-LocalizationPlus/releases/tag/localizationplus-db-2026.12.06) | 约 97 MB |
| 警用电台 | [LocalizationPlus 2026.12.06](https://github.com/liusihang/Veyra-LocalizationPlus/releases/tag/localizationplus-db-2026.12.06) | 约 2.11 GB |

开发机的 `dist/ResourceBackups/2026.12.06/` 保存了四个原版 ZIP 和 `SHA256SUMS`。可以在备份目录执行 `LC_ALL=C shasum -a 256 -c SHA256SUMS` 核对。该目录在 Git 忽略范围内。

## 远端备份与镜像

GitHub 普通 Git 文件上限为 100 MiB。当前 ZIP 都低于 GitHub Release 单附件的 2 GiB 上限。团队可以把原版 ZIP 和 `SHA256SUMS` 附到 Release 草稿，也可以在私有网盘保留一份。Release 草稿需要仓库写权限。[Git 文件限制](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github) · [Release 附件限制](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases)

这两份上游发行页给出了数据下载和校验值，未列出数据包的镜像或再分发条款。ViceSub 的代码许可证只适用于相应源码。启用公开镜像前，应向资源发布方确认现有数据包的转发条件。镜像应保留原版 ZIP，经清单的 SHA-256 核对后再接入下载流程。
