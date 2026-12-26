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
[`patches/nuendo13-reader16.patch`](patches/nuendo13-reader16.patch). Apply it inside an unpacked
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
| `tests/abi_test.cpp` | Test updated for the Nuendo 13 slot layout |

The plug-in binary is **not** distributed in this repository. Build it from upstream 1.0.2 plus the
patch above.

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
