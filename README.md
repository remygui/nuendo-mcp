# Nuendo_MCP

**Nuendo_MCP** is a local [Model Context Protocol (MCP)](https://modelcontextprotocol.io/) server for controlling and inspecting a Nuendo project from an AI agent.

It combines two ways of communicating with Nuendo:

1. **NeoCP over MIDI Remote** for transport and mixer operations exposed by Nuendo's MIDI Remote API.
2. **Nuendo MCP Reader VST3** for project inspection and Reader-backed operations that need access from inside the Nuendo host.

The MCP server presents both backends through one local `stdio` connection. An MCP-compatible agent can use it when the agent and Nuendo are running on the same Mac. A remote-only agent cannot reach the local Nuendo instance without a separately configured bridge.

> **Canonical Reader name:** `Nuendo MCP Reader`. The Nuendo plug-in display name and the Reader probe identity use this same name.

## How it works

```text
MCP-compatible local agent
          │ MCP stdio
          ▼
     Nuendo_MCP server
       ┌──┴───────────┐
       │              │
 NeoCP / MIDI     Reader VST3
 Remote API       in Nuendo
       │              │
       └────── Nuendo 13 ──────┘
```

### 1. MIDI Remote route: NeoCP

NeoCP connects to Nuendo through its MIDI Remote integration and CoreMIDI. It handles the host controls available through that route, including transport and mixer or plug-in parameter operations. The unified server starts and owns the NeoCP instance; keep one active service instance so Nuendo and the client use the same virtual MIDI ports.

### 2. VST3 route: Nuendo MCP Reader

The Reader is inserted in the Nuendo project and exposes host-context project data and Reader-backed operations to the local unified server. It is commonly placed on Stereo Out, though the key requirement is that the plug-in is loaded in the open Nuendo project. The Reader's local endpoint is an internal backend connection; MCP clients should connect to `run.command`, not directly to port `7728`.

The two routes have different capabilities. `routes.json` records which backend serves each command. Some operations require both a NeoCP write and a Reader read-back; the unified server coordinates those steps and applies the configured access policy.

Typical uses include checking the active project and mixer pages, inspecting track inserts and send states, controlling playback, adjusting track volume and pan, and reading or changing supported third-party plug-in parameters. Availability varies by command and Nuendo version; check `routes.json` before relying on a particular operation.

## Current target and status

- Host: Nuendo 13 on macOS.
- NeoCP runtime: 1.3.4.
- Unified route configuration: version **1.6.5** (`routes.json`).
- Reader identity and Nuendo plug-in display/search name: **Nuendo MCP Reader**.
- The VST3 binary is not included in this repository. Build instructions and upstream modifications are documented in [UPSTREAM.md](UPSTREAM.md).

The source patch and route metadata use the canonical name now. The plug-in currently installed on a Mac keeps its existing name until the VST3 is rebuilt, packaged with the identity in [UPSTREAM.md](UPSTREAM.md), installed, and rescanned by Nuendo.

This repository contains a Nuendo 13 adaptation of the Reader from [cubase-mcp](https://github.com/johannhartmann/cubase-mcp), plus the unified server and routing layer. NeoCP is used as an installed runtime dependency. See [NOTICE](NOTICE), [LICENSE](LICENSE), and [UPSTREAM.md](UPSTREAM.md) for attribution, license material, and the modification record. This project is independent and is not affiliated with Steinberg, Yamaha, or the upstream authors.

## Quick start

1. Install and enable the NeoCP MIDI Remote integration in Nuendo.
2. Install/build the Reader VST3 described in [UPSTREAM.md](UPSTREAM.md), then insert **`Nuendo MCP Reader`** in the open project.
3. Start Nuendo with the Reader environment settings described in [Agent接入.md](Agent接入.md), or use `启动Nuendo-Reader.command` on the configured development machine.
4. Configure your local MCP client to start `run.command` as a `stdio` server. Set the executable path and access mode for your machine; the example is in [Agent接入.md](Agent接入.md).
5. Call `unified_status` first. Confirm the project identity and both backend states before making changes.

## Safety and known limits

- Use one unified service instance at a time. Separate NeoCP processes can create separate virtual MIDI port pairs.
- Start with observe/read-only access. Writes are controlled by `NUENDO_UNIFIED_ACCESS` and the Reader's local authorization policy. Do not put credentials in this repository or a shared agent configuration.
- Confirm the active project and target objects before writes, then read the changed values back. A failed batch can leave earlier items applied; inspect its per-item results before retrying.
- Physical MIDI bank paging is disabled for project-wide navigation. Use Reader-backed page reads; cross-page mixer writes use `reader_mix_batch` where authorized.
- Reader support depends on Nuendo's internal interfaces and can change with host updates. `routes.json` marks unavailable or partially supported operations. This is not a claim that every upstream tool works in Nuendo 13.

See [Agent接入.md](Agent接入.md) for client setup, authorization, and operation-specific details.

## Development

The unified server is Python. Its route table and backend selection are in `routes.json`; `run.command` is the local MCP stdio entry point. Reader source changes are supplied as a patch against the documented upstream source. The compiled VST3 and local credentials are intentionally not part of this repository.

For build provenance and patch application, see [UPSTREAM.md](UPSTREAM.md). For agent setup, see [Agent接入.md](Agent接入.md).

---

## English summary

Nuendo_MCP is a local MCP stdio server that joins NeoCP's MIDI Remote route and a Nuendo-hosted Reader VST3 route behind one interface. **`Nuendo MCP Reader`** is the canonical name for both the plug-in display name and Reader probe identity. The project targets Nuendo 13 on macOS; the agent must be able to launch a local stdio process on the same Mac. See the Chinese sections and linked setup documents for current requirements and limitations.
