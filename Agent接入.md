# Nuendo_MCP 接入

Nuendo_MCP 把两条 Nuendo 通路接到一个本地 MCP `stdio` 服务：NeoCP 通过 MIDI Remote/CoreMIDI 处理 MIDI Remote API 能力；Nuendo 内的 Reader VST3 提供工程读取和 Reader 后端操作。客户端连接 `run.command`，统一层按 `routes.json` 把调用交给对应后端。当前路由版本是 1.6.5。

Nuendo 插件列表搜索 **`Nuendo MCP Reader`**。Nuendo 插件显示名和 Reader 探针识别名统一使用这个名称。目标环境是本机 macOS、Nuendo 13、NeoCP 1.3.4 与现有 MCP Python SDK。Agent 须能在这台 Mac 上启动本地 stdio 子进程；纯云端或只支持 HTTP 的客户端没有直接通道。不要把 Reader 的 7728 当统一服务地址。

## 交给另一位 Agent

先断开当前客户端的 neocp 服务，退出任何旧版独立 NeoCP。只让一个客户端启动 run.command。当前版本的进程锁只能排除同用户下遵守同一锁的统一服务。旧版本和独立 NeoCP 无此保护。不要并行启动两个客户端。切换后检查 unified_status 双端、版本、权限和工程身份。

客户端若支持 mcpServers JSON，可用以下只读起步配置。路径改为实际位置。其他格式使用同一可执行文件和环境变量。

```json
{
  "mcpServers": {
    "nuendo": {
      "command": "/path/to/Nuendo_MCP/run.command",
      "args": [],
      "env": {"NUENDO_UNIFIED_ACCESS": "observe"}
    }
  }
}
```

默认解释器位于用户主目录下 `.local/share/uv/tools/neocp/bin/python`，可通过 NUENDO_UNIFIED_PYTHON 指定装有 neocp 和 mcp 的解释器。run.command 未指定权限时沿用 assist。

### 新工程与日常启动顺序

1. 先退出 Nuendo（如有未保存内容先保存），运行同目录的 `启动Nuendo-Reader.command`。它会带上 Reader 初始化需要的环境变量并启动 Nuendo；Nuendo 已运行时脚本会拒绝启动第二个实例。打开已有工程时，可把工程的绝对 `.npr` 路径作为唯一参数传入。新工程则启动后在 Nuendo 里新建。
2. 确认工程的 Stereo Out 上有且只有一个启用的 **Nuendo MCP Reader**。已有就保留，不要重复插入；没有再插入一个。
3. 启动 MCP 客户端的 `run.command`（stdio 服务）。不要把 Reader 的 7728 端口填到客户端配置里，客户端连接的是 `run.command`。
4. 先调用 `unified_status`，确认 NeoCP 与 Reader 都已连接；再用 `project_summary` 确认工程身份，用 `get_inserts` 检查 Stereo Out 插槽。

以后每次开新工程都按以上顺序检查。Reader 显示断开时，先核对 Nuendo 是否由启动脚本启动、Stereo Out 是否有单个启用的 Reader；不要在 Nuendo 已打开时重复运行启动脚本。

只读分页用 `reader_mixer_page`，后续请求传入首页 layout 作为 expected_layout。不要使用 bank。

## 跨页修改

reader_mix_batch 要求统一层和 Reader 均有 assist 或 full 权限。Reader 默认 observe，未授权时拒绝写入。仅使用本机授权配置，密钥不得放入共享配置。传入 cubase_status 的 project.id 和 1 至 8 条 changes。每条从同一次工程读取取得 id、track、field、expected、value。field 仅支持 pan 或 volume_db。排除自动化已开轨道。先检查全部目标，再逐条写入和回读。出现错误会停止，已执行的更改不会自动回滚，应检查 results 和 skipped，不要直接重发整批。

## 验收边界

通用 SDK 的 stdio 验收使用模拟后端，测试命令为解释器加 -B -m unittest test_portable。Reader 真机记录只覆盖已注明的测试范围，不代表其他 Agent 的宿主集成或并发已验证。服务重载后以 `unified_status.routes_version` 对照 `routes.json`。若客户端限制工具数量，确认能列出实际需要的工具。

## 1.6.2 本机常驻授权

本机 Reader 读取 ~/Library/Application Support/Nuendo MCP Reader/access.json。旧文件可用 `python3 migrate_access_config.py` 复制到新位置；旧文件会保留。统一层优先读取新路径，并临时兼容旧路径。默认 observe，nuendo-unified 的 assist 需要密钥。统一层只在启动时、ACCESS 为 assist 或 full、URL 为 http://127.0.0.1:7728/mcp 时自动读取与本机 Reader 一致的密钥。文件须为当前用户所有、非符号链接且组和其他用户无权限。不要把密钥复制到项目、聊天或 Agent 配置。新变量名为 NUENDO_MCP_KEY，CUBASE_MCP_KEY 仍作为迁移期别名。其他同用户进程若能读取文件，也能取到密钥，此方案无法隔离同一 macOS 账户内的应用。

换客户端前先释放唯一实例。授权随使用该配置的统一服务生效，并不限定于某个工程。若需要只读，显式设 NUENDO_UNIFIED_ACCESS=observe 并清除 NUENDO_MCP_KEY 与旧别名 CUBASE_MCP_KEY。撤销 Reader 授权时从本机策略中移除对应客户端和密钥并重新核对 cubase_status。不要再用旧版 bench_reader_02.py 创建临时授权文件，常驻策略文件已存在。

## 1.6.4 同轨批量插件调节

重载并确认 unified_status.routes_version 后使用。plugin_parameter_batch 接受 1 至 8 项顺序调节，1.6.3 的上限仍为 4。先核对项目 ID、当前 MIDI 页的唯一轨名、自动化写入状态和 Reader 的实时参数值。每项都要给出完整插件名、唯一参数名、归一化 expected 和归一化 value。不要把插件显示的 dB 数直接传入。连续修改同一个参数时，后一步 expected 需要与上一步实际回读值一致。离散参数可能取整，先小批量试验。

NeoCP 仍负责插件写入，Reader 仍负责参数校验。批量插件不跨 MIDI 页，不发送物理翻页命令。每次调用先检查 project_id 和宿主响应，再核对两次当前页，写前逐项复核。若任一项失败，前面已成功的操作会保留。检查 results 的 submitted、verified、previous、normalized 和 skipped。网络异常或出现 submitted=true 且 verified=false 时，请先重新读取实际值，勿自动重发。请勿在同一工程上并行发起写入测试。

插件和混音器批量回执中，server_ms 是统一服务内部耗时。timing 记录各后端方法的累计次数 count 与耗时 ms。other_ms 包含本地检查、稳定等待和回读重试间隔。客户端观测的总耗时减去 server_ms 是服务外差额，其中包括调度、排队与传输。以上均不能用于判断声卡监听延迟。

建议先从已实测的 3 至 4 项一批开始。5 至 8 项需要新版实机验证。长批次内保持串行，紧急需要立刻停止播放时可用 Nuendo 本机停止键。
