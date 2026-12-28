# Getting started: from nothing to a working connection

**English** · [简体中文](上手教程.md) · [README](README.md) · [Client setup](Agent接入.md) · [Upstream and modifications](UPSTREAM.md)

This guide assumes a Mac with Nuendo 13 installed and nothing else prepared. The goal is a state where an
assistant can read the project you have open. Expect 20–40 minutes, most of it spent building.

---

## 0. What an agent can and cannot do for you

| Step | Can an AI agent do it |
|---|---|
| Fetch source, initialise submodules, apply the patch | Yes |
| CMake build, packaging, ad-hoc signing, install the bundle | Yes |
| Run the unit tests | Yes |
| Write the MCP client config, create the permission file | Yes |
| Install and license Nuendo 13 | **No** — commercial software, human required |
| Import and enable NeoCP in the MIDI Remote Manager | **No** — GUI operation |
| Install the per-user login item (`reader-login.command install`) | **Yes** from a local shell; afterwards Dock launches need no command |
| Place the first Reader instance on Stereo Out | **No** — see below |

The last one cannot be avoided. Every Reader tool is provided by the plug-in itself, so before the plug-in
is loaded there is no tool that could load it. The first insert is manual.

---

## 1. Check the prerequisites

Missing any one of these will stop you later:

```bash
sw_vers -productVersion                 # macOS version
uname -m                               # expect arm64
xcode-select -p                        # expect /Library/Developer/CommandLineTools
cmake --version                        # expect 3.x or newer
ls -d "/Applications/Nuendo 13.app"    # the host must already be installed
```

- **Host**: Nuendo 13 on macOS, Apple silicon. The ABI offsets in this project were resolved against the
  Nuendo 13 binary layout, so a host point release can still break reads.
- **Client**: the MCP client must be able to start a local `stdio` subprocess on this Mac. A cloud-only or
  HTTP-only client has no direct path.
- **Work on a copy**: use a duplicate project for the first run.

---

## 2. Fetch the source and initialise submodules

**This is the step most often missed, and skipping it guarantees a build failure.**

Upstream declares the VST3 SDK as a git submodule, and GitHub source tarballs do not contain submodule
contents. `CMakeLists.txt` calls `add_subdirectory(third_party/vst3sdk)`, so an empty directory fails at
the configure stage.

```bash
git clone https://github.com/johannhartmann/cubase-mcp.git
cd cubase-mcp
git checkout v1.0.2
git submodule update --init --recursive
```

If you only have the tarball, turn the unpacked directory into a repository first:

```bash
cd cubase-mcp-1.0.2
git init
git remote add origin https://github.com/johannhartmann/cubase-mcp.git
git fetch --depth 1 origin v1.0.2
git read-tree FETCH_HEAD
git submodule update --init --recursive
```

Confirm the submodule is really there:

```bash
find third_party/vst3sdk -type f | wc -l    # expect five digits, not 0
```

> The `.agents/skills/**` files in the patch are an ordinary upstream directory shipped inside the
> tarball. They are unaffected by the submodule, and all 53 files in the patch apply normally.

---

## 3. Apply the patch

```bash
patch -p1 < /path/to/nuendo13-reader.patch
```

Expected: all 53 files apply, with no `FAILED` and no `Reversed`.

- `Reversed (or previously applied) patch detected` — already applied, or the base is not 1.0.2.
- `can't find file to patch` — incomplete tree or wrong version; return to step 2.

---

## 4. Build

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j"$(sysctl -n hw.ncpu)"
```

The reference build used the Unix Makefiles generator, `Release`, a 15.0 deployment target and universal
binaries. Products:

| Path | Contents |
|---|---|
| `build/VST3/Release/CubaseMCP.vst3` | Plug-in bundle, still carrying the upstream name |
| `build/bin/Release/moduleinfotool` | Module inspection tool, used for verification |
| `build/bin/Release/cubase-mcp-stdio` | Upstream stdio component, unused by this project |

---

## 5. Package and sign

The CMake target name is still upstream's `CubaseMCP`, so the output bundle must be renamed to the
canonical identity. **Order matters:**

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

Removing `_CodeSignature` is mandatory. A freshly built executable placed inside a bundle that still
carries the upstream signature is rejected by the loader, which shows up as "installed but not recognised".

Ad-hoc signing (`--sign -`) is enough for local use. It is not notarised and is not a basis for
distributing a binary.

---

## 6. Install and verify

```bash
# Remove an existing bundle first, or cp -R nests it into VST3/NuendoMCPReader.vst3/NuendoMCPReader.vst3
rm -rf ~/Library/Audio/Plug-Ins/VST3/NuendoMCPReader.vst3
cp -R NuendoMCPReader.vst3 ~/Library/Audio/Plug-Ins/VST3/
```

Start Nuendo and let it rescan plug-ins, or rescan manually in the plug-in manager.

**Verify against the loader, not with string searches.** Run this from the source root:

```bash
cd ../../..          # from build/VST3/Release back to the source root
build/bin/Release/moduleinfotool -create -version 1.0.2 \
  -path ~/Library/Audio/Plug-Ins/VST3/NuendoMCPReader.vst3 -output /tmp/reader.json
grep -E '"Vendor"|"CID"|"Name"' /tmp/reader.json
```

Expected:

```
"Vendor": "KY audio"
"Name": "Nuendo MCP Reader"
"CID": "48B8B8A07FBF43C3AD19792413ABC909"
```

The CID must match exactly. An unchanged CID is the only reason existing project instances keep resolving;
if you edited the factory definition yourself, confirm you did not change the CID along with it.

`Name` shows up twice in that output: the first `NuendoMCPReader` is the bundle name, the later
`Nuendo MCP Reader` is the class name. Both are correct.

`moduleinfotool` writes trailing commas, so `json.load` rejects its output. Read it with `grep`.

---

## 7. NeoCP runtime and the MIDI Remote integration

Of the two routes, NeoCP runs over MIDI Remote and the Reader runs over VST3. **They are independent.** With
only the Reader installed, Reader-route tools work and every NeoCP-route tool fails — a state easily
mistaken for a complete install.

1. Install the NeoCP runtime, version 1.3.4, following the [NeoCP](https://github.com/neox69/NeoCP) repo.
   Installed as a `uv tool`, the interpreter sits at `~/.local/share/uv/tools/neocp/bin/python`.
2. Confirm the runtime works:

   ```bash
   ~/.local/share/uv/tools/neocp/bin/python -c "import neocp, mcp.server.mcpserver; from importlib.metadata import version; print(version('mcp'))"
   ```

   If your path differs, point `NUENDO_UNIFIED_PYTHON` at an interpreter that has `neocp` and `mcp`.
3. In Nuendo's **MIDI Remote Manager**, import the controller script NeoCP provides and enable it.
4. Confirm the matching virtual MIDI port appears in Nuendo.

> Run one unified service instance at a time. Separate NeoCP processes each create their own virtual MIDI
> port pair, and messages end up crossed.

---

## 8. Launch Nuendo — no command needed

Run `./reader-login.command install` **once**. The login item sets `NUENDO_MCP_INSERT=1` and
`NUENDO_MCP_ACCESS=observe` for new GUI applications in your login session, so **opening Nuendo from the Dock
or Finder is all you need from then on** — no launch command per session. It starts neither Nuendo nor MCP and
preserves existing authorizations. Check with `./reader-login.command status` or remove with
`./reader-login.command uninstall`. Running applications retain their original environment, so quit and
reopen Nuendo after installing.

For stereo capture, select BlackHole 2ch in Nuendo and route Stereo Out to channels 1 and 2. Select physical
speakers or a USB interface as the macOS output. Simultaneous monitoring needs a separate monitor bridge or
multi-output setup. Save routing and the Reader insert in a project template for reuse.

**Fallback only — when the login item is not installed:** quit Nuendo first and run

```bash
./启动Nuendo-Reader.command
```

If Nuendo is running, the launcher only checks the current session. Otherwise it exports `NUENDO_MCP_ACCESS=observe`,
`NUENDO_MCP_INSERT=1` and `NUENDO_READER_PORT=7728`, then starts `/Applications/Nuendo 13.app` with those
variables. The log is at `~/Library/Logs/NuendoReaderLaunch.log`.

It also accepts a single absolute `.npr` path, to open that project directly. With the manual launcher, run
it once per Nuendo session; switching projects inside one session needs no rerun.

---

## 9. Insert the Reader

On **Stereo Out** of the current project, pick a free insert slot, search for `Nuendo MCP Reader`
(vendor `KY audio`) and enable it.

- If the project or template already contains the Reader, reuse that instance.
- Saving the project preserves the slot and restores it on the next open.
- This is the only manual step; everything afterwards is done by tools.

---

## 10. Connect an MCP client

Configure the client to launch `run.command` as its `stdio` server, with the working directory set to this
repository.

`run.command` defaults to `assist` access; override with `NUENDO_UNIFIED_ACCESS`, and select the interpreter
with `NUENDO_UNIFIED_PYTHON`.

Details on configuration, authorisation and per-operation behaviour are in [Agent接入.md](Agent接入.md). If
the client already runs a comparable service, disconnect it and let a single client launch `run.command`.

---

## 11. Verify

Ask the assistant to call, in order:

1. `unified_status` — both backends should report `connected: true`, together with the active access level
   and route version.
2. The project name — it must match the project open in Nuendo.
3. `get_inserts(track="Stereo Out")` — the Reader and its slot should be listed.

All three passing means the deployment is complete. Consider staying read-only for a while before enabling
writes.

---

## 12. Permissions and keys

There are **two independent gates**, and their levels can differ. This is the most common source of
confusion:

| Gate | Read from | Effective value |
|---|---|---|
| Unified layer | `NUENDO_UNIFIED_ACCESS` in `server.py` | `observe` when `server.py` runs directly; `assist` when launched through `run.command` |
| Reader side | the plug-in's `access.json` and `NUENDO_MCP_ACCESS` | `observe` as set by the login item (or manual launcher); `full` when both are absent |

The classic symptom: the unified layer allows a write tool, and the Reader side refuses it anyway, because
the two gates sit at different levels. Check both when diagnosing.

The permission file lives at:

```
~/Library/Application Support/Nuendo MCP Reader/access.json
```

**You write this file yourself. No tool generates it.** The upstream comment is explicit: "The user sets them
in …access.json; no tool writes that file." Do not wait for it to appear. Fields:

- `default` — level for clients without their own entry
- `clients` — level per client name
- `keys` — secret per client name, used to obtain a level **above** the default
- `paused` — stop all writes; `allow` — extra consent under `assist` for `run_command`, `record`, `discard`, `save`

Behaviour, verified against the source:

- With **no file**, the default level is `full`, which is upstream's default. The login item (or manual
  launcher) pins `NUENDO_MCP_ACCESS=observe` to hold the fallback at read-only, which is exactly why that
  line matters.
- If the file exists but is **malformed JSON**, the level drops to `observe` rather than opening up.
- A client naming itself can only **lower** its level. Raising it requires the key the file holds for that
  name — otherwise any client could call itself `claude-code` and inherit its rights.
- At `observe`, every non-read-only tool is refused.

**Treat that file as a local credential. Do not commit it, paste it into a conversation or share it.**

The old path `~/Library/Application Support/cubase-mcp/access.json` is read as a transition fallback when
the new path does not exist. `migrate_access_config.py` performs the migration: it keeps the original,
refuses to overwrite an existing destination, rolls back on failure and never prints the secret.

Key transmission: the unified server reads and sends the key only when access is `assist` or `full`
**and** the target is exactly `http://127.0.0.1:7728/mcp`. The Reader accepts both `X-Nuendo-MCP-Key` and
the legacy `X-Cubase-MCP-Key`.

---

## 13. Two traps

**Slot numbering is not shared.** NeoCP's `set_insert_state` uses 0–15 zero-based, while the Reader's
`get_inserts` returns 1–16 one-based. Passing `slot=4` to NeoCP addresses the fifth slot. Mixing the two
easily bypasses the neighbouring empty slot — convert, then confirm the plug-in name that comes back.

**In-place save is blocked.** On Nuendo 13 the Reader does not overwrite the target file; it silently saves
a new `-02` version and switches the open project to it. Use `copy: true` with a new file name in the
project folder when you want a duplicate, or press ⌘S in Nuendo.

Also: physical MIDI bank paging is disabled. Use `reader_mixer_page` for project-wide reads and
`reader_mix_batch` for cross-page writes once authorised.

---

## 14. Troubleshooting

| Symptom | Cause | Action |
|---|---|---|
| CMake configure reports `third_party/vst3sdk` missing or empty | Submodule not fetched | `git submodule update --init --recursive` |
| `patch` reports `Reversed ... detected` | Already applied, or base is not 1.0.2 | Start from a clean upstream tree |
| Build succeeds but Nuendo does not list the plug-in | Not rescanned, not re-signed, or bundle not renamed | Redo step 5, then rescan |
| `codesign --verify` fails | New executable inside an old signature | Remove `_CodeSignature` and re-sign |
| Reader reports `Connection refused` | No Reader insert, or Nuendo was started before the login item | Check the slot; save, quit, reopen from the Dock with the login item active (or use the manual launcher) |
| NeoCP connects but every tool is refused | Access level is `observe` | Change the permission file or environment |
| Key is sent but the Reader still refuses | Access is not `assist`/`full`, or `clients.nuendo-unified` holds another level | Check all three values |
| Two clients connected, behaviour is scrambled | Two unified service instances | Keep one, disconnect the rest |
| Project name becomes `-02` after saving | Nuendo's version-save behaviour | Expected; see section 13 |

The unit tests need no host and can isolate Python-side problems. They import the `mcp` package, so an
interpreter without it fails at import rather than reporting a real defect:

```bash
~/.local/share/uv/tools/neocp/bin/python -B -m unittest discover -s . -p 'test_*.py'
```

---

## 15. Upgrading and removing

**Upgrading the Reader**: repeat steps 2–6, overwriting
`~/Library/Audio/Plug-Ins/VST3/NuendoMCPReader.vst3`. Quit Nuendo before replacing the bundle — deleting a
loaded module risks a crash. Existing insert slots need no rebuild.

**Removing**:

```bash
rm -rf ~/Library/Audio/Plug-Ins/VST3/NuendoMCPReader.vst3
rm -rf ~/Library/Application\ Support/Nuendo\ MCP\ Reader
```

The second line deletes the permission file and its secret. Rescan plug-ins in Nuendo afterwards and the
entry disappears.

---

## Known limits

- The Reader relies on undocumented host interfaces, which any host update may change. `routes.json` marks
  unavailable and partially supported operations; this is not a claim that every upstream tool works.
- No VST3 binary and no third-party binaries are distributed in this repository.
- This project is not affiliated with, endorsed by or supported by Steinberg, Yamaha or the upstream
  authors.

## Monitor 1.7.0

1. Use the Python environment from step 7 with the dependencies in `pyproject.toml`, including NumPy and sounddevice. Set `NUENDO_UNIFIED_PYTHON` if needed. Install BlackHole 2ch and grant audio input access to the relevant host if prompted.
2. Stop playback and lower the listening volume. Select BlackHole 2ch in Nuendo and a physical stereo output in macOS. A default output containing BlackHole is rejected to prevent feedback. Keep other apps off BlackHole because the entire bus is forwarded.
3. Run `./monitor.command install`. It copies the standalone monitor into `~/Library/Application Support/MixFormGod` and registers `~/Library/LaunchAgents/com.mixformgod.blackhole-monitor.plist`. Re-run after updates. It uses no MIDI ports. To remove it, stop with `./monitor.command stop` and remove that plist and the specific monitor files (blackhole_monitor.py, monitor.json, monitor.lock) from the support directory.
4. Check `./monitor.command status` twice. Frames should increase. Reload the single MCP client after upgrading. Check `unified_status.session.monitor` or `monitor_status`. For authorized playback use `audition_section` and compare audio_verified, monitor.advanced, recent_input_and_submission and new_buffer_errors. The timestamps cover nearby half-second windows and do not identify the source. The monitor stores only the latest local telemetry, including output name, levels and timestamps, with no audio files.
5. A missing service reports not_detected. A heartbeat older than four seconds reports stale. Check login items and the output device. A callback gap over two seconds or four consecutive unhealthy polling windows triggers stream recovery with backoff. A failed active configuration falls back to larger buffers. Device and rate changes reopen the stream with a 20 ms fade-in. Check stream_latency_ms for the input and output estimates. If recovery persists, stop and start the monitor with playback stopped. Never start a second MCP server to repair monitoring.

### Sample rates and latency

Keep the project and BlackHole at the same rate. The monitor follows the physical output rate. A 96 kHz project can therefore use a 48 kHz speaker path while the agent captures the original 96 kHz bus. The monitor requests a 5 ms buffer for matching rates and 10 ms for conversion. These requests do not specify the actual round trip. Check `block_frames`, `stream_latency_ms` and changes in `buffer_errors` during steady playback. Stop before switching rates, wait for `input_hz` to match and confirm frames continue increasing before auditioning. Record error counts before and after the switch separately from playback.

`audition_section` opens a short-lived, input-only Core Audio process before starting transport. It uses BlackHole by name, sends stereo samples back through a private pipe and opens no MIDI ports. When the input is unavailable, playback is cancelled. A rate change during capture invalidates the result. No separate MCP server is required.
