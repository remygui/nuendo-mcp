# nuendo-mcp

**English** · [简体中文](README.zh-CN.md)

**Let an AI assistant see and operate the Nuendo project you have open.**

You keep working in Nuendo. Your assistant asks Nuendo what is actually there — which tracks exist, what is
on the drum bus, where the fader sits, which inserts are bypassed — and, if you allow it, changes those
values while you listen. No screen scraping and no manual export: one local MCP connection carries both a
MIDI Remote route for host control and a VST3 route for deep project access.

```text
"Which inserts are bypassed on the lead vocal?"      → reads the real insert chain
"Pull the drum bus down 1.5 dB."                     → moves the fader, reads it back
"What plug-ins are on Stereo Out, and at what values?" → lists the chain and parameters
```

> **Derivative work.** The Reader plug-in here is a Nuendo 13 adaptation of
> [cubase-mcp](https://github.com/johannhartmann/cubase-mcp) by
> [@johannhartmann](https://github.com/johannhartmann) (**Apache License 2.0**), and the MIDI Remote
> route uses [NeoCP](https://github.com/neox69/NeoCP) by [@neox69](https://github.com/neox69)
> (**MIT License**) as an unmodified dependency. The list of modified files and the full source patch are in
> [UPSTREAM.md](UPSTREAM.md) and [patches/](patches). Not affiliated with, endorsed by or supported by
> Steinberg, Yamaha or the upstream authors. Cubase, Nuendo and VST are trademarks of Steinberg Media
> Technologies GmbH. Full acknowledgements are at the [end of this page](#acknowledgements).

## What this is

A local [Model Context Protocol (MCP)](https://modelcontextprotocol.io/) server for Nuendo 13. It combines two
ways of talking to the host behind a single `stdio` interface:

1. **NeoCP over MIDI Remote** — transport, mixer, sends, EQ, channel strip, plug-in parameters and menu
   commands, through the MIDI Remote API that Nuendo supports officially.
2. **Nuendo MCP Reader VST3** — project inspection from inside the host: track and insert data, mixer values,
   automation, plug-in catalogues and audio analysis, through an ABI bridge.

The agent and Nuendo must run on the same Mac, because the agent has to launch a local `stdio` process. A
remote-only agent cannot reach the host without a separately configured bridge.

> **Canonical name:** `Nuendo MCP Reader`. The plug-in display name, the search name in Nuendo and the Reader
> probe identity all use it.

## What you can do

Availability varies by command. `routes.json` is the authoritative table; the columns below show what the two
routes cover in practice on Nuendo 13.

| Read | Write |
|---|---|
| Project overview and track list (`project_summary`) | Fader level (`set_track_volume`) |
| Fader, pan and send values (`get_mixer`, `get_sends`) | Pan (`set_track_pan`) |
| Insert chains and bypass state (`get_inserts`) | Mute and solo (`set_track_state`) |
| Plug-in parameters and names (`get_plugin_params`, `list_plugins`) | Insert bypass (`set_insert_state`) |
| EQ bands and channel strip (`get_channel_strip`) | Plug-in parameters, normalised or displayed (`set_plugin_parameter`) |
| Automation values (`get_automation`) | Send level and EQ gain (`set_send`, `set_eq_band`) |
| Transport, playhead and tempo (`get_transport_state`, `get_session_info`) | Transport, playhead, tempo (`transport`, `set_position`, `set_tempo`) |
| Project-wide mixer pages without moving the MIDI bank (`reader_mixer_page`) | Cross-page mixer writes (`reader_mix_batch`), batched plug-in edits (`plugin_parameter_batch`) |

Four tool names exist on both routes and default to NeoCP. Prefix them to choose a backend explicitly:
`nc_<name>` for NeoCP, `abi_<name>` for the Reader.

Four further tools are provided by the unified layer itself rather than by a backend: `unified_status`,
`reader_mixer_page`, `reader_mix_batch` and `plugin_parameter_batch`. They are not counted among the 187 routes.

## Not available on Nuendo 13

36 of the 187 routes are marked unavailable, for three reasons:

1. **No project-plugin host.** Nuendo 13 lacks the `IProjectPluginHost` architecture that Cubase 16 has, so
   export and render paths (`export_mix`, `export_delivery`, `render_contexts`) and several analysis tools
   cannot run.
2. **Missing ABI fingerprints.** Track commands (9), MediaBay presets (11), arrangement operations (21) and
   articulation/expression maps (25) are not resolved on this host build.
3. **Quarantined for safety.** Physical MIDI bank paging is disabled because it crashed the host during
   testing; use the Reader-backed page tools instead.

Each unavailable tool returns a specific reason instead of failing silently. See
[Safety and known limits](#safety-and-known-limits).

## How it works

```text
MCP-compatible local agent
          │ MCP stdio
          ▼
     nuendo-mcp server
       ┌──┴───────────┐
       │              │
 NeoCP / MIDI     Reader VST3
 Remote API       in Nuendo
       │              │
       └────── Nuendo 13 ──────┘
```

**NeoCP route.** Connects through Nuendo's MIDI Remote integration and CoreMIDI. The unified server starts and
owns the NeoCP instance in-process; keep one service instance so Nuendo and the client share the same virtual
MIDI ports.

**Reader route.** Inserted in the open project and reached over streamable HTTP on `127.0.0.1:7728`. It exposes
host-context project data and the operations that need in-host access. It is commonly placed on Stereo Out,
but the only requirement is that the plug-in is loaded in the open project. Port `7728` is an internal backend
connection: MCP clients connect to `run.command`, not to that port.

Some operations need a NeoCP write followed by a Reader read-back; the server coordinates the two steps and
applies the access policy.

## Current target and status

- Host: Nuendo 13 on macOS (Apple silicon).
- NeoCP runtime: 1.3.4.
- Route configuration: version **1.6.5** (`routes.json`, 187 routes).
- Reader identity: plug-in display name **Nuendo MCP Reader**, factory vendor **KY audio**.
- The VST3 binary is not included. Build instructions and the modification record are in
  [UPSTREAM.md](UPSTREAM.md).

The patch and route metadata use the canonical name now. A plug-in already installed on a Mac keeps its
existing name until the VST3 is rebuilt, packaged with the identity described in [UPSTREAM.md](UPSTREAM.md),
installed and rescanned by Nuendo.

## Quick start

1. Install and enable the NeoCP MIDI Remote integration. Build and install the Reader VST3 once, as described
   in [UPSTREAM.md](UPSTREAM.md); Nuendo must list it as **`Nuendo MCP Reader`** under vendor **KY audio**.
2. Launch Nuendo with the Reader startup environment by running `启动Nuendo-Reader.command`. Nuendo must be
   closed first: the command refuses to start a second instance. To open an existing project, pass its absolute
   `.npr` path as the command's only argument. For a new project, launch Nuendo first, then create the project
   from Nuendo's menu.
3. In the project, make sure **one enabled `Nuendo MCP Reader` instance** is loaded. Stereo Out is the usual
   location. If the project already contains it, keep that instance; otherwise insert it there. Do not add a
   second Reader instance.
4. Start the local MCP client with `run.command` as its `stdio` server. Configure its interpreter and access
   mode as described in [Agent接入.md](Agent接入.md). This is a separate command from the Nuendo launcher.
5. Call `unified_status`. Confirm both NeoCP and Reader report connected, then call `project_summary` and
   `get_inserts` for `Stereo Out` before making changes.

For each new project, repeat steps 2–5. If Reader is disconnected, first confirm Nuendo was launched with the
Reader command and the project has one enabled Reader insert on Stereo Out. Do not launch the command while
Nuendo is already open.

## Safety and known limits

- Use one unified service instance at a time. Separate NeoCP processes create separate virtual MIDI port pairs.
- Start with observe/read-only access. Writes are governed by `NUENDO_UNIFIED_ACCESS` and the Reader's local
  authorization policy. Never put credentials in this repository or a shared agent configuration.
- Confirm the active project and target objects before writing, then read the changed values back. A failed
  batch can leave earlier items applied; inspect its per-item results before retrying.
- Physical MIDI bank paging is disabled. Use `reader_mixer_page` for project-wide reads and `reader_mix_batch`
  for cross-page writes where authorised.
- In-place `save_project` is blocked at the routing layer: on Nuendo 13 the Reader does not overwrite the target
  file but silently saves a new version (`-02`) and switches the open project to it. Use `copy: true` with a new
  file name in the project folder, or save with ⌘S in Nuendo.
- Reader support depends on undocumented host interfaces and can change with any Nuendo update. `routes.json`
  marks unavailable and partially supported operations; this is not a claim that every upstream tool works.

See [Agent接入.md](Agent接入.md) for client setup, authorization and per-operation details.

## Development

The unified server is Python. The route table and backend selection live in `routes.json`; `run.command` is the
local MCP `stdio` entry point. Reader source changes are supplied as a patch against the documented upstream
source — the compiled VST3 and local credentials are intentionally not part of this repository.

```bash
python -B -m unittest discover -s . -p 'test_*.py'   # 36 tests, no host required
```

Tests use mocked backends plus recorded local samples. Test data and historical builds stay outside this
repository.

## Acknowledgements

This project would not exist without two open-source projects, both of which deserve the credit:

- **[cubase-mcp](https://github.com/johannhartmann/cubase-mcp)** by
  [@johannhartmann](https://github.com/johannhartmann) — Apache License 2.0. The Reader plug-in is a modified
  build of his VST3 extension; the 53 modified files and their purpose are listed in
  [UPSTREAM.md](UPSTREAM.md), and the complete diff is in
  [patches/nuendo13-reader.patch](patches).
- **[NeoCP](https://github.com/neox69/NeoCP)** by [@neox69](https://github.com/neox69) — MIT License. Used as an
  unmodified runtime dependency; it provides the MIDI Remote route that makes stable host writes possible.

Thanks also to Steinberg for the MIDI Remote API that makes the supported half of this possible.

## License

Apache License 2.0 — see [LICENSE](LICENSE) and [NOTICE](NOTICE). Third-party attribution and trademark
statements are recorded there and in [UPSTREAM.md](UPSTREAM.md).
