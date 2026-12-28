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

### Build prerequisites

Upstream declares `third_party/vst3sdk` as a git submodule
(`https://github.com/steinbergmedia/vst3sdk.git`), and `CMakeLists.txt` calls
`add_subdirectory(third_party/vst3sdk)`. GitHub source tarballs do not carry submodule contents, so an
unfetched submodule leaves an empty directory and CMake stops at the configure stage.

Clone, pin the version, then fetch the submodule at that tag:

```bash
git clone https://github.com/johannhartmann/cubase-mcp.git
cd cubase-mcp
git checkout v1.0.2
git submodule update --init --recursive
```

If you started from a tarball, turn the unpacked tree into a repository and fetch the submodule:

```bash
cd cubase-mcp-1.0.2
git init
git remote add origin https://github.com/johannhartmann/cubase-mcp.git
git fetch --depth 1 origin v1.0.2
git read-tree FETCH_HEAD
git submodule update --init --recursive
```

Skipping this leaves `third_party/vst3sdk` empty and CMake fails at the configure stage. The patch itself
is unaffected: `.agents/skills/**` is an ordinary upstream directory and ships inside the tarball, so all
53 files in the patch apply normally.

Toolchain: macOS with Xcode command line tools and CMake. The reference build used the Unix Makefiles
generator, `CMAKE_BUILD_TYPE=Release`, a 15.0 deployment target and universal binaries.

Apply the patch and build:

```bash
patch -p1 < /path/to/nuendo13-reader.patch
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j"$(sysctl -n hw.ncpu)"
```

Products land in `build/VST3/Release/` and `build/bin/Release/`. `SMTG_ADD_VST3_UTILITIES` is on in the
reference build, which is what produces `build/bin/Release/moduleinfotool` used for verification below.

### Modified files

Every file below was changed for this derivative work. Modified files carry a change notice in their
header or at the changed site.

| File | Purpose of the change |
|---|---|
| `CMakeLists.txt` | VST3 bundle vendor and bundle identity |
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

### Packaging the bundle

The CMake target still emits the upstream bundle name, so the build output is
`build/VST3/Release/CubaseMCP.vst3` with `CFBundleExecutable = CubaseMCP`. Nuendo identifies the plug-in
by its class ID rather than by these strings, which is why the bundle has to be renamed to the canonical
identity before installation. Five steps, in this order:

```bash
cd build/VST3/Release
mv CubaseMCP.vst3 NuendoMCPReader.vst3
mv NuendoMCPReader.vst3/Contents/MacOS/CubaseMCP \
   NuendoMCPReader.vst3/Contents/MacOS/NuendoMCPReader
/usr/libexec/PlistBuddy -c "Set :CFBundleExecutable NuendoMCPReader" \
   NuendoMCPReader.vst3/Contents/Info.plist
rm -rf NuendoMCPReader.vst3/Contents/_CodeSignature
codesign --force --sign - NuendoMCPReader.vst3
codesign --verify --deep --strict NuendoMCPReader.vst3
```

Removing `_CodeSignature` is mandatory. A new executable placed inside a bundle that still carries the
upstream signature is rejected by the loader. Ad-hoc signing (`--sign -`) is sufficient for local use; it
is not notarised and is not a basis for redistributing a binary.

Install by copying the bundle to `~/Library/Audio/Plug-Ins/VST3/`, removing any previous bundle first so
`cp -R` does not nest the new one inside it, then let Nuendo rescan plug-ins. Verify against the loader
rather than with string searches, from the source root:

```bash
rm -rf ~/Library/Audio/Plug-Ins/VST3/NuendoMCPReader.vst3
cp -R NuendoMCPReader.vst3 ~/Library/Audio/Plug-Ins/VST3/
cd ../../..          # from build/VST3/Release back to the source root
build/bin/Release/moduleinfotool -create -version 1.0.2 \
  -path ~/Library/Audio/Plug-Ins/VST3/NuendoMCPReader.vst3 -output /tmp/reader.json
grep -E '"Vendor"|"CID"|"Name"' /tmp/reader.json
```

Expect `Vendor = KY audio`, `Name = Nuendo MCP Reader` and CID `48B8B8A07FBF43C3AD19792413ABC909`. The
tool writes trailing commas, so a strict JSON parser rejects its output; read it with `grep`.

### Canonical Reader identity

Use the same product name in the VST3 factory display string and the Reader status `probe` value:
**`Nuendo MCP Reader`**. For generated bundle metadata, use `NuendoMCPReader.vst3` as the bundle
directory, `NuendoMCPReader` as the executable and `local.mixformgod.NuendoMCPReader` as the bundle
identifier. Keep the VST3 class ID stable so existing Nuendo projects can continue to identify the
plug-in class. This repository does not contain a compiled VST3 bundle, so the installed plug-in
does not change until it is rebuilt, packaged with these identifiers and installed in Nuendo.

The factory vendor string is **`KY audio`** and the factory URL points at this repository
(`https://github.com/remygui/nuendo-mcp`), so the plug-in no longer presents itself under the upstream
vendor name in the host's plug-in list. The class ID is unchanged by this, which is why an existing
project still resolves the plug-in after the rename.

### Runtime identity migration

New builds use the Nuendo MCP Reader names for the factory, bundle, runtime configuration and protocol
identity. `migrate_access_config.py` copies the existing `access.json` from
`~/Library/Application Support/cubase-mcp/` to
`~/Library/Application Support/Nuendo MCP Reader/`; it keeps the original file and refuses to overwrite
an existing destination. The unified server checks the new path first and reads the legacy path as a
transition fallback.

New runtime variables use the `NUENDO_MCP_*` prefix, and the Reader uses `X-Nuendo-MCP-Key`. For the
transition to a rebuilt Reader, the launcher and unified server still provide the old `CUBASE_MCP_*`
variables and `X-Cubase-MCP-Key` aliases. The Reader accepts both headers and both variable prefixes.
New mix setups use `nuendo-mcp-reader/mix-setup`; existing `cubase-mcp/mix-setup` files remain readable. The MCP `serverInfo.name` is `nuendo-mcp-reader`. The former product identity is accepted only as a migration alias for environment variables and the authorization header; upstream project links and internal source symbols remain unchanged for attribution and compatibility.

The old `cubase_status` backend tool name remains an API compatibility name used by NeoCP and the
upstream Reader. It does not affect the factory vendor or the Nuendo plug-in search name.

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
