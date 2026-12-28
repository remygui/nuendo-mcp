# Nuendo MCP 1.7.0

[English](#upgrade-from-165) · [简体中文](#从-165-升级)

## Upgrade from 1.6.5

- Check the active project, permissions, transport, MIDI heartbeat and audio device with `unified_status`. A device listing alone does not confirm a signal.
- Use `audition_section` for a short stereo check. An isolated input process captures BlackHole and opens no MIDI ports. The default result contains levels. Request audio only with permission.
- Use `monitor_status` for the optional macOS monitor. Watch the heartbeat, levels, output, rate changes and recovery counters. Pause before changing sample rates.
- The Reader source patch removes a project-specific fallback. When the host cannot identify a project, the diagnostic leaves the name empty. Rebuild to apply this Reader change. No VST3 binary is bundled.

### Install

1. Merge the files at the repository root. Keep the existing `videos/` directory. Do not run both versions.
2. Use Python 3.12 or 3.13 with dependencies from [pyproject.toml](pyproject.toml). Reload the single MCP client and confirm `routes_version` is `1.7.0`.
3. On macOS, run `./reader-login.command install` once: normal Dock launches then need no startup command. Optionally run `./monitor.command install` to install or update the monitor. See [setup](GETTING-STARTED.md) for routing, privacy and removal.

### Verification scope

The offline SDK test calls 201 entries with simulated backends. The permission matrix checks 195 routed entries across three modes. Six helpers are tested separately. On Nuendo 13, 39 entries intentionally report restrictions. Real-host checks cover selected reads, reversible mixer edits and monitoring. Release checks do not certify every host operation, plug-in, hardware device or recording workflow.

## 从 1.6.5 升级

- `unified_status` 集中核对工程、授权、走带、MIDI 心跳和音频设备。设备可见时仍需检测实际信号。
- `audition_section` 用独立输入进程短时回录 BlackHole，不占用 MIDI 端口。默认返回电平，经授权后可请求音频。
- `monitor_status` 提供可选的 macOS 监听诊断，包括心跳、电平、输出、采样率和恢复计数。切换采样率前先停播。
- Reader 源码补丁移除了特定工程名的兜底判断。宿主无法提供名称时该诊断返回空名称。要让此改动在插件中生效，需重新构建。源码包不含 VST3 二进制。

### 安装

1. 将更新内容合并到现有仓库根目录，保留原有的 `videos/`。同一时间只运行一个版本。
2. 使用 Python 3.12 或 3.13，按 [pyproject.toml](pyproject.toml) 配置依赖。重新加载唯一的 MCP 客户端，确认 `routes_version` 为 `1.7.0`。
3. macOS 上执行一次 `./reader-login.command install`，之后从 Dock 正常打开 Nuendo 即可，无需启动命令。按需执行 `./monitor.command install` 安装或更新监听。接线、隐私和移除步骤见[上手教程](上手教程.md)。

### 验证范围

离线 SDK 测试通过模拟后端调用 201 个入口。权限矩阵检查 195 个路由入口在三种权限下的表现，另测 6 个辅助工具。Nuendo 13 上有 39 个入口按设计报告限制。真机抽测覆盖部分读取、可逆混音调整和监听，未逐项验证所有宿主操作、第三方插件、硬件和录音工作流。
