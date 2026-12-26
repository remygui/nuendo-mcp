# nuendo-mcp

一个 MCP stdio 服务，统一 NeoCP 的 MIDI Remote 控制与 Reader 16 的 Nuendo 工程读取。当前适配 Nuendo 13，代码版本由 `routes.json` 的 `version` 指定。

> **Derivative work.** 本项目基于两个上游开源项目改造：
>
> - [cubase-mcp](https://github.com/johannhartmann/cubase-mcp) by
>   [@johannhartmann](https://github.com/johannhartmann) — **Apache License 2.0**。
>   这里的 Reader 插件是它 VST3 扩展的修改版，已适配 Nuendo 13。修改清单见
>   [UPSTREAM.md](UPSTREAM.md)，完整补丁见
>   [patches/nuendo13-reader16.patch](patches/nuendo13-reader16.patch)。
> - [NeoCP](https://github.com/neox69/NeoCP) by [@neox69](https://github.com/neox69) —
>   **MIT License**，作为未修改的运行时依赖使用。
>
> 与 Steinberg、Yamaha 及上述作者无隶属、背书或支持关系。Cubase、Nuendo、VST 是 Steinberg
> Media Technologies GmbH 的商标。

**English:** `nuendo-mcp` is a unified MCP (stdio) server that bridges NeoCP's MIDI Remote control and a
Nuendo 13 build of the [cubase-mcp](https://github.com/johannhartmann/cubase-mcp) Reader plug-in. It needs
Nuendo 13 on macOS (Apple silicon), NeoCP 1.3.4, and a Reader plug-in built from the bundled patch.
See [Agent接入.md](Agent接入.md) for the client configuration.

## 使用

- 在 Nuendo 中安装并启用已适配的 Reader 16 VST3。工程内显示名称可能仍为 Nuendo MCP Reader 9。启动 Nuendo 时设置 `CUBASE_MCP_ACCESS=observe` 与 `CUBASE_MCP_INSERT=1`。本机可用 `启动Nuendo-Reader.command`。
- 安装 NeoCP 1.3.4 与 Python MCP 依赖。`run.command` 默认使用 `~/.local/share/uv/tools/neocp/bin/python`，也可设置 `NUENDO_UNIFIED_PYTHON`。
- 把 `run.command` 配置为 Agent 的本地 stdio MCP 命令。多个 Agent 应轮流连接，保持单一 NeoCP 端口实例。先调用 `unified_status`。
- 写入权限由 `NUENDO_UNIFIED_ACCESS` 与本机 Reader 授权共同控制。不要提交密钥。详见 [Agent 接入](Agent接入.md)。

## 可靠性边界

物理 MIDI bank 翻页已禁用。全工程读取用 `reader_mixer_page`，跨页音量与声像写入用 `reader_mix_batch`。写前确认工程与对象，写后检查逐项回读。第三方插件的同轨批量写入使用 `plugin_parameter_batch`。失败批次可能已有部分操作成功，请检查 `results` 后再处理。

## 开发

运行 `python -B -m unittest discover -s . -p 'test_*.py'`。现有测试包含模拟宿主与本机实测样本。测试数据和历史构建保留在工作区原来的 `Nuendo-MCP-Probe`，不属于发布源码。

仓库不含 Reader 16 VST3 二进制。Reader 由上游 [cubase-mcp](https://github.com/johannhartmann/cubase-mcp) 1.0.2 加本仓库的
[补丁](patches/nuendo13-reader16.patch) 构建：解压上游源码后在根目录执行 `patch -p1 < patches/nuendo13-reader16.patch`，
再按上游文档编译打包。修改清单见 [UPSTREAM.md](UPSTREAM.md)。运行时还需要本机 Nuendo、NeoCP MIDI Remote 脚本和授权配置。第三方 NeoCP 与 Reader 的许可与署名见 `LICENSE` 与 `NOTICE`。
