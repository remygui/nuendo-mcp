# Upstream projects and modifications

This repository is a derivative work. It combines two upstream open-source projects and adapts them
to Steinberg Nuendo 13.

## 1. cubase-mcp — Apache License 2.0

- Upstream: https://github.com/johannhartmann/cubase-mcp
- Version used: **1.0.2**
- Copyright 2026 Johann-Peter Hartmann
- License text: [`LICENSE`](LICENSE) · Attribution: [`NOTICE`](NOTICE)

The VST3 plug-in ("Reader") that provides project access is a modified build of this project. The
complete diff against upstream 1.0.2 is
[`patches/nuendo13-reader.patch`](patches/nuendo13-reader.patch). Apply it inside an unpacked
upstream 1.0.2 source tree with `patch -p1`.

### Modified files

Every file below was changed for this derivative work. Modified files carry a change notice in their
header or at the changed site.

| File | Purpose of the change |
|---|---|
| `source/abi_fingerprints.inc` | Reference slots and row offsets for the Nuendo 13 build |
| `source/cubase_abi.h` | ABI slot numbers for the Nuendo 13 binary layout |
| `source/abi_resolver.cpp` | Interface resolution against the Nuendo 13 binary |
| `source/abi_resolver.h` | Declarations for the resolver changes |
| `source/compat.cpp` | Host compatibility layer for Nuendo 13 |
| `source/compat.h` | Declarations for the compatibility layer |
| `source/introspect.cpp` | Object introspection adjustments |
| `source/mcp_server.cpp` | Local MCP server behaviour |
| `source/plugin.cpp` | Plug-in entry points and build identity |
| `source/project_api.cpp` | Project and mixer access on Nuendo 13 |
| `source/project_api.h` | Declarations for project access |
| `source/save_plan.h` | Save-plan rules |
| `source/tools.cpp` | Tool implementations and access checks |
| `source/version.h` | Factory vendor and product strings |
| `source/host_bridge.cpp` | Host bridge text |
| `source/introspect.h` | Declarations for the introspection changes |
| `source/mix_setup.h` | Mix-setup text |
| `source/revert_plan.h` | Revert-plan text |
| `source/stdio_bridge.cpp` | stdio transport text |
| `source/tools.h` | Tool declarations and text |
| `source/verified_builds.h` | Verified-build text |
| `source/watch.cpp` | Watch text |
| `source/windows_stdio.cpp` | Windows stdio text |
| `.agents/skills/**` (28 files) | Embedded agent-skill text |
| `tests/abi_test.cpp` | Test updated for the Nuendo 13 slot layout |

The plug-in binary is **not** distributed in this repository. Build it from upstream 1.0.2 plus the
patch above.

### Canonical Reader identity

Use the same product name in the VST3 factory display string and the Reader status `probe` value:
**`Nuendo MCP Reader`**. For generated bundle metadata, use `NuendoMCPReader.vst3` as the bundle
directory, `NuendoMCPReader` as the executable and `local.mixformgod.NuendoMCPReader` as the bundle
identifier. Keep the VST3 class ID stable so existing Nuendo projects can continue to identify the
plug-in class. This repository does not contain a compiled VST3 bundle, so the installed plug-in
does not change until it is rebuilt, packaged with these identifiers and installed in Nuendo.

The factory vendor string is **`KY Audio`** and the factory URL points at this repository
(`https://github.com/remygui/nuendo-mcp`), so the plug-in no longer presents itself under the upstream
vendor name in the host's plug-in list. The class ID is unchanged by this, which is why an existing
project still resolves the plug-in after the rename.

### Deliberately unchanged identifiers

Renaming these would break a running installation, so they still carry the upstream name even though
the product is called Nuendo MCP Reader everywhere the user or the assistant can see it:

| Identifier | Why it stays |
|---|---|
| `~/Library/Application Support/cubase-mcp/` | Holds `access.json`, the access mode and the local key. The plug-in and the unified layer both read this path; a rename needs a coordinated migration or the access mode silently drops to `observe`. |
| `~/Library/Caches/cubase-mcp/` and `/tmp/cubase-mcp-*` | Working files, renders and temporary decode files. |
| `cubase-mcp/mix-setup` | Resource format identifier exchanged with clients. |
| `x-cubase-mcp-key` | HTTP header that carries the client key. |
| `{"name": "cubase-mcp"}` in `serverInfo` | Protocol-level server identity. |
| `CUBASE_MCP_*` environment variables | Read by the plug-in; the launcher and this documentation use the same names. |
| `cubase-mcp-stdio` | Name of the separate stdio helper program. |

## 2. NeoCP — MIT License

- Upstream: https://github.com/neox69/NeoCP
- Version used: **1.3.4** (installed as a runtime dependency, not modified)
- Copyright (c) 2026 neox69
- License: MIT

NeoCP provides MIDI Remote control of the host. This repository imports it as a Python package and
adds a unified MCP layer on top; no NeoCP source files are modified or vendored here.

## Trademarks and affiliation

Cubase, Nuendo and VST are trademarks of Steinberg Media Technologies GmbH. This project is not
affiliated with, endorsed by or supported by Steinberg, Yamaha, Johann-Peter Hartmann or neox69. It
relies on undocumented internal interfaces identified by reverse engineering for interoperability;
those interfaces may change with any host update.
