# nuendo-mcp

[English](README.md) · **简体中文**

**让 AI 助手看见并操作你正开着的 Nuendo 工程。**

## 宣传片

<a href="videos/Nuendo-MCP-Launch-zh-CN.mp4"><img src="videos/poster-zh-CN.jpg" width="480" alt="宣传片 — 简体中文"></a>
<a href="videos/Nuendo-MCP-Launch-en.mp4"><img src="videos/poster-en.jpg" width="480" alt="Launch film — English"></a>

- [简体中文 — 84 秒，1080p](videos/Nuendo-MCP-Launch-zh-CN.mp4) · [English — 84 s, 1080p](videos/Nuendo-MCP-Launch-en.mp4)

你继续在 Nuendo 里干活，助手去问 Nuendo 现在到底是什么状态——有哪些轨道、鼓组总线上挂了什么、推子在什么位置、哪几个插件被旁通了——在你允许的前提下，它还能直接改这些值，你当场听效果。不靠截屏识别，也不用手动导出：一条本地 MCP 连接同时带着"MIDI Remote 控制"和"VST3 深度读取"两条通道。

```text
"主唱轨上哪些插件被旁通了？"        → 读出真实的插入链
"把鼓组总线拉低 1.5 dB。"          → 移动推子，再读回确认
"Stereo Out 上有什么插件，参数多少？" → 列出插件链和参数值
```

> **这是衍生作品。** 本项目的 Reader 插件是
> [cubase-mcp](https://github.com/johannhartmann/cubase-mcp)（作者
> [@johannhartmann](https://github.com/johannhartmann)，**Apache License 2.0**）的 Nuendo 13 适配版；
> MIDI Remote 通道使用 [NeoCP](https://github.com/neox69/NeoCP)（作者
> [@neox69](https://github.com/neox69)，**MIT License**）作为未修改的依赖。
> 修改清单见 [UPSTREAM.md](UPSTREAM.md)，完整补丁见 [patches/](patches)。
> 与 Steinberg、Yamaha 及上述作者无隶属、背书或支持关系。Cubase、Nuendo、VST 是 Steinberg Media
> Technologies GmbH 的商标。完整致谢在[文末](#致谢)。

## 这是什么

一个运行在本机的 [MCP](https://modelcontextprotocol.io/)（Model Context Protocol）服务，适配 **Nuendo 13**。
它把两种和宿主通信的方式收在同一个 `stdio` 接口后面：

1. **NeoCP / MIDI Remote 通道** —— 走 Nuendo 官方支持的 MIDI Remote API，负责走带、混音器、发送、EQ、
   通道条、插件参数和菜单命令。
2. **Nuendo MCP Reader VST3 通道** —— 从宿主内部读取工程数据：轨道与插入、混音器数值、自动化、插件目录
   与音频分析，走 ABI 桥接。

助手和 Nuendo 必须在同一台 Mac 上，因为助手需要在本机启动一个 `stdio` 进程。纯云端、只能走 HTTP 的助手
无法直接访问本机宿主，除非另外配置桥接。

> **统一名称：** `Nuendo MCP Reader`。插件的显示名、在 Nuendo 里的搜索名、以及 Reader 的身份标识都用这个名字。

## 你能做什么

具体可用性按命令而异，`routes.json` 是权威清单。下表是两条通道在 Nuendo 13 上实际覆盖的范围。

| 读取 | 写入 |
|---|---|
| 工程概况与轨道列表（`project_summary`） | 推子电平（`set_track_volume`） |
| 推子、声像、发送电平（`get_mixer`、`get_sends`） | 声像（`set_track_pan`） |
| 插入插件链与旁通状态（`get_inserts`） | 静音与独奏（`set_track_state`） |
| 插件参数与名称（`get_plugin_params`、`list_plugins`） | 插入插件旁通（`set_insert_state`） |
| EQ 各段与通道条（`get_channel_strip`） | 插件参数，可用归一化值或显示值（`set_plugin_parameter`） |
| 自动化数值（`get_automation`） | 发送电平与 EQ 增益（`set_send`、`set_eq_band`） |
| 走带、光标与速度（`get_transport_state`、`get_session_info`） | 走带、光标、速度（`transport`、`set_position`、`set_tempo`） |
| 全工程分页读取混音器，不移动 MIDI bank（`reader_mixer_page`） | 跨页混音写入（`reader_mix_batch`）、同轨批量插件调节（`plugin_parameter_batch`） |

有四个工具名在两条通道上同时存在，默认走 NeoCP。需要指定后端时加前缀：`nc_<名称>` 走 NeoCP，
`abi_<名称>` 走 Reader。

另有四个工具由统一层自己提供、不属于任何后端：`unified_status`、`reader_mixer_page`、`reader_mix_batch`、
`plugin_parameter_batch`。它们不计入下面提到的 187 条路由。

## Nuendo 13 上用不了的部分

187 条路由中有 36 条标记为不可用，原因分三类：

1. **缺少 project-plugin 宿主架构。** Nuendo 13 没有 Cubase 16 的 `IProjectPluginHost` 架构，因此导出与
   渲染链路（`export_mix`、`export_delivery`、`render_contexts`）和若干分析工具无法运行。
2. **ABI 指纹缺失。** 轨道命令（9 个）、MediaBay 预设（11 个）、编排操作（21 个）、表情映射与发音（25 个）
   在当前宿主版本上无法解析。
3. **为安全起见主动隔离。** 物理 MIDI bank 翻页在测试中导致宿主崩溃，已禁用；全工程读取改用 Reader
   的分页工具。

每一个不可用工具都会返回具体原因，而不是静默失败。详见[安全与已知限制](#安全与已知限制)。

## 工作原理

```text
本机 MCP 助手（Agent）
          │ MCP stdio
          ▼
     nuendo-mcp 服务
       ┌──┴───────────┐
       │              │
 NeoCP / MIDI     Reader VST3
 Remote API       在 Nuendo 内
       │              │
       └────── Nuendo 13 ──────┘
```

**NeoCP 通道。** 通过 Nuendo 的 MIDI Remote 集成和 CoreMIDI 连接。统一服务在进程内启动并持有 NeoCP 实例；
请保持只有一个服务实例，这样 Nuendo 和客户端用的是同一对虚拟 MIDI 端口。

**Reader 通道。** 启动脚本为 Nuendo 设置 Reader 的启动环境。当前工程加载 Reader 插件后，统一服务通过
`127.0.0.1:7728` 读取工程数据。插件通常放在 Stereo Out。MCP 客户端通过 `run.command` 接入统一服务。

部分操作需要"先由 NeoCP 写入，再由 Reader 读回验证"，统一服务负责编排这两步并套用访问策略。

## 当前目标与状态

- 宿主：macOS（Apple silicon）上的 Nuendo 13。
- NeoCP 运行时：1.3.4。
- 路由配置：版本 **1.6.5**（`routes.json`，187 条路由）。
- Reader 身份：插件显示名 **Nuendo MCP Reader**，厂家（Vendor）**KY audio**。
- 仓库不包含 VST3 二进制。构建方法与修改记录见 [UPSTREAM.md](UPSTREAM.md)。

补丁与路由元数据已统一使用新名称。已经装在 Mac 上的插件会保留旧名，直到按
[UPSTREAM.md](UPSTREAM.md) 重新构建、打包、安装并由 Nuendo 重新扫描。

## 快速开始

从零开始装机、工具链、子模块、打包、首次插入与故障排查的完整步骤，见 [上手教程](上手教程.md)。

1. 安装并启用 NeoCP 的 MIDI Remote 集成：先装 NeoCP 运行时，再到 Nuendo 的 **MIDI Remote Manager** 导入并启用它对应的控制器脚本。这一步没做完时，NeoCP 通路的工具会全部失败，而 Reader 仍然正常应答，现象看起来像“部分可用”。
2. 按 [UPSTREAM.md](UPSTREAM.md) 构建并安装一次 Reader VST3。**先拉上游子模块 `third_party/vst3sdk`**，否则 CMake 无法 configure。完成后 Nuendo 插件列表中应显示为厂家 **KY audio** 下的 **`Nuendo MCP Reader`**。
3. Nuendo 已退出时，双击 `启动Nuendo-Reader.command`，然后在 Nuendo 里新建或打开工程。启动脚本也接受已有工程的绝对 `.npr` 路径作为唯一参数。
4. 在当前工程的 Stereo Out 找一个空插槽，搜索 **Nuendo MCP Reader** 并启用。工程或模板已带 Reader 时，沿用现有实例。保存工程后，下次打开会恢复该插槽。
5. 由本地 MCP 客户端通过 `run.command` 启动统一服务。客户端已经连接时，沿用当前连接。配置示例见 [Agent 接入说明](Agent接入.md)。
6. 请助手调用 `unified_status`，确认两个后端均为 `connected: true`，并核对 Reader 返回的工程名。再用 `get_inserts(track="Stereo Out")` 读回插件名称与槽位。

第 3、4 步无法交给 AI Agent：启动脚本在 Nuendo 运行时拒绝执行，而首个 Reader 实例必须手工插入——Reader 的全部工具都由插件自身提供，插件没进工程之前没有可用工具。

**同一次会话里换工程**时，直接在 Nuendo 里新建或打开目标工程，检查该工程的 Reader 插槽，再请助手核对工程名。启动脚本每次启动 Nuendo 只运行一次。

如果 NeoCP 已连接而 Reader 报 `Connection refused`，先检查当前工程的 Reader 插槽。如果本次是从 Dock 或 Finder 普通启动的，请保存工程、退出 Nuendo，再从第 3 步启动。

## 安全与已知限制

- **同时只运行一个统一服务实例。** 多个 NeoCP 进程会各自创建一对虚拟 MIDI 端口，导致收发错位。
- **从 observe（只读）开始。** 写入权限由 `NUENDO_UNIFIED_ACCESS` 和 Reader 的本机授权策略共同决定。
  两道闸相互独立、档位可能不同，各自的默认值见 [上手教程](上手教程.md) 第 12 节。
  不要把密钥放进仓库或共享的助手配置里。
- **写前确认对象，写后读回。** 失败批次可能已经应用了前面的若干项，重试前先看逐项结果。
- **物理 bank 翻页已禁用。** 全工程读取用 `reader_mixer_page`，跨页写入在获得授权后用 `reader_mix_batch`。
- **原位保存被路由层拦截。** Nuendo 13 下 Reader 不会覆盖目标文件，而是静默另存为 `-02` 新版本并把打开的
  工程切过去。需要另存副本时用 `copy: true` 加工程目录下的新文件名，否则在 Nuendo 里按 ⌘S 手动保存。
- **Reader 依赖未公开的宿主接口。** 宿主更新可能随时改变这些接口。`routes.json` 标注了不可用与部分支持的
  操作；这不代表上游全部工具都能在 Nuendo 13 上工作。

客户端配置、授权方式和逐项操作细节见 [Agent接入.md](Agent接入.md)。

## 开发

统一服务是 Python 写的。路由表与后端选择在 `routes.json` 里，`run.command` 是本地 MCP `stdio` 入口。
Reader 的源码改动以补丁形式提供（针对文档中注明的上游源码），编译产物与本地凭据有意不放进仓库。

```bash
# 测试依赖 mcp SDK，需用装了它的解释器。NeoCP 的 tool 虚拟环境即可：
~/.local/share/uv/tools/neocp/bin/python -B -m unittest discover -s . -p 'test_*.py'   # 36 项测试
```

测试使用模拟后端加本机录制的样本，不需要 Nuendo 宿主。用未装 `mcp` 包的 `python3` 跑会在 import
阶段报错，容易被误判为代码缺陷。测试数据与历史构建保留在仓库之外。

## 致谢

没有这两个开源项目，本项目不存在，功劳首先属于它们：

- **[cubase-mcp](https://github.com/johannhartmann/cubase-mcp)**，作者
  [@johannhartmann](https://github.com/johannhartmann) —— Apache License 2.0。Reader 插件是他的 VST3 扩展的
  修改版；53 个被修改的文件及其用途列在 [UPSTREAM.md](UPSTREAM.md)，完整差异见
  [patches/nuendo13-reader.patch](patches)。
- **[NeoCP](https://github.com/neox69/NeoCP)**，作者 [@neox69](https://github.com/neox69) —— MIT License。
  作为未修改的运行时依赖使用，它提供的 MIDI Remote 通道让稳定的宿主写入成为可能。

也感谢 Steinberg 提供的 MIDI Remote API，让其中"官方支持的那一半"得以实现。

## 许可证

Apache License 2.0 —— 见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。第三方署名与商标声明记录在这两个文件
以及 [UPSTREAM.md](UPSTREAM.md) 中。
