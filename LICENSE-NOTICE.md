# 许可与署名

本目录是一个衍生作品，许可与署名要求已经落实：

- **Apache License 2.0 全文**：[`LICENSE`](LICENSE)（与上游 cubase-mcp 1.0.2 逐字节一致）。
- **上游署名与商标声明**：[`NOTICE`](NOTICE)（保留上游原文，并追加本仓库的衍生说明）。
- **修改清单**：[`UPSTREAM.md`](UPSTREAM.md)，含 53 个被修改文件及其用途。
- **完整补丁**：[`patches/nuendo13-reader.patch`](patches/nuendo13-reader.patch)。

Reader 插件的源代码来自 Apache-2.0 的 cubase-mcp，允许再分发修改版本，前提是随附 `LICENSE`、
保留 `NOTICE`、并标注修改。以上三项均已满足。本仓库不附带任何第三方 VST3 二进制，使用前需按
`README.md` 自行构建。

NeoCP 以 MIT 许可作为未修改的运行时依赖使用，其版权声明写在 `NOTICE` 中。

BlackHole（虚拟声卡）由用户单独安装，本仓库不分发其二进制。其源码为 GNU GPL v3.0；官方编译版与安装包
版权归 Existential Audio Inc. 所有，名称与标识为其商标。完整声明见 `NOTICE`。
