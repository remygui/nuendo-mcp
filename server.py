"""Nuendo Unified MCP — one MCP entry routing to two Nuendo backends.

Backend A (neocp): imported IN-PROCESS from the installed neocp 1.3.4 package, so the
    single-process CoreMIDI port invariant holds. Official MIDI Remote API v1: stable writes.
Backend B (reader): our Nuendo MCP Reader VST3 plugin over streamable HTTP on 127.0.0.1:7728.
    Direct ABI access: deep reads, plugin catalogue, audio analysis and delivery tools.

Access gate: NUENDO_UNIFIED_ACCESS=observe (default) blocks every tool not marked read_only
in routes.json on both backends. No bypass. See routes.json for the capability matrix.
"""
from __future__ import annotations

import inspect
import json
import keyword
import logging
import os
import sys
import time
import threading
from reader_client import ReaderClient, local_key
import session_audio
import blackhole_monitor
from pathlib import Path
from batch_timing import Timings
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parent
import neocp.server as NEOCP  # noqa: E402  (single in-process bridge)
from mcp.server.mcpserver import MCPServer  # noqa: E402

ROUTES = json.loads((HERE / "routes.json").read_text())
READER_META = json.loads((HERE / "reader_tools.json").read_text())
ACCESS = os.environ.get("NUENDO_UNIFIED_ACCESS", "observe").lower()
READER_URL = os.environ.get("NUENDO_UNIFIED_READER_URL", ROUTES["reader_url"])
LOG_PATH = Path(os.environ.get("NUENDO_UNIFIED_LOG", os.path.expanduser("~/Library/Logs/NuendoUnifiedMCP.log")))

LOG_PATH.parent.mkdir(parents=True,exist_ok=True)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                    handlers=[logging.FileHandler(LOG_PATH), logging.StreamHandler(sys.stderr)])
log = logging.getLogger("nuendo-unified")

mcp = MCPServer("Nuendo Unified MCP", instructions=(
    "Unified control surface for Nuendo 13. Two backends are routed automatically by capability:\n"
    "* NeoCP (official MIDI Remote API, in-process): stable writes — mixer faders, pan, mute/solo, "
    "sends, EQ, strip modules, plug-in parameters, transport, tempo, commands, automation writes.\n"
    "* Nuendo MCP Reader (VST3 ABI, HTTP 7728): deep reads and analysis — project overview, notes, "
    "markers, chords, automation reads, 995-effect plug-in catalogue, channel strip, audio analysis.\n"
    "Four colliding names default to NeoCP; explicit aliases nc_<name> and abi_<name> select a backend.\n"
    "Call unified_status first. Use audition_section with the returned project ID for verified BlackHole playback."
))

# --------------------------------------------------------------------------- Reader HTTP client

READER = ReaderClient(READER_URL)


def _block_move_bank(self, pages):
    # Also catches ensure_track_in_bank() from numeric indexes and bulk tools.
    raise PermissionError("N13 bank navigation quarantined after host crash; use Reader get_mixer")


# Process-local only. No changes to the installed NeoCP package.
NEOCP.CubaseBridge.move_bank = _block_move_bank


# Single writer across the complete write/readback cycle. Never queue stale edits.
_WRITE_LOCK = threading.Lock()


def _exclusive_write(operation):
    if not _WRITE_LOCK.acquire(blocking=False):
        return json.dumps({"error": "write busy; read current state before resubmitting",
                           "submitted": False, "verified": False})
    try:
        return operation()
    finally:
        _WRITE_LOCK.release()


def _gate(name: str, route: dict, backend: Optional[str] = None, args: Optional[dict] = None) -> None:
    eff_backend = backend or route.get("backend")
    if eff_backend == "neocp" and (name == "bank" or
            (name == "list_tracks" and (args or {}).get("page",0) != 0)):
        raise PermissionError("N13 bank navigation quarantined; use Reader get_mixer")
    unavail_aliases = route.get("unavailable_aliases") or {}
    if name in unavail_aliases:
        raise PermissionError(f"'{name}' is unavailable on Nuendo MCP Reader: {unavail_aliases[name]}")
    if route.get("reader_available") is False and eff_backend == "reader":
        reason = route.get("unavailable_reason", "unsupported in this Nuendo 13 build")
        raise PermissionError(f"'{name}' is unavailable on Nuendo MCP Reader: {reason}")
    if name == "save_project" and (args or {}).get("copy") is not True:
        raise PermissionError(
            "save_project 原位保存（copy 非 true）已在 Nuendo 13 统一层拦截：Reader 实测不会覆盖目标 .npr，"
            "而是另存 '-02' 新版本并切换当前工程文档路径，随后误报失败且错误地声称工程保持原状。"
            "请在 Nuendo 界面手动 ⌘S 保存；若需 MCP 另存副本，请用 save_project(copy=True, path='工程同目录的新文件名')（已实测可用）。"
        )
    if name == "create_track" and eff_backend == "neocp":
        raise PermissionError(
            "NeoCP create_track 在 Nuendo 13 的菜单命令 NRPN 通道实测为假阳性（返回 created，但工程轨道数不变）。"
            "已在统一层拦截以免误信；请在 Nuendo 界面手动添加轨道（Reader add_track 因宿主指纹域缺失在 N13 亦不可用）。"
        )
    if ACCESS not in ("assist", "full") and not route["read_only"]:
        raise PermissionError(
            f"'{name}' is a write/control tool and access is '{ACCESS}'. "
            "Start the unified server with NUENDO_UNIFIED_ACCESS=assist or full to enable writes."
        )


# Guard before dispatch: NeoCP may change on/pre_fader before setting a level.
WRITE_GUARDS = {
    "set_send": ("level_db", "normalized", "请传 normalized (0..1)，用 get_sends 回读。"),
    "set_plugin_parameter": ("display", "value", "请传完整唯一的 track、plugin、parameter 名称与 value (0..1)，检查 plugin_readback。"),
    "set_eq_band": ("gain_db", None, "请在 Nuendo 手动调增益，其他字段可单独提交。"),
}


def _check_write(tool, args):
    if tool not in WRITE_GUARDS:
        return
    risky, unit, hint = WRITE_GUARDS[tool]
    if risky in args:
        raise PermissionError(f"NeoCP {tool}.{risky} 在 N13 实测不可靠，整次请求未发送。{hint}")
    if unit and unit in args:
        value = args[unit]
        if type(value) not in (float, int) or not 0 <= value <= 1:
            raise PermissionError(f"{unit} 必须是 0 到 1 的数值。")
    elif tool == "set_plugin_parameter":
        raise PermissionError(hint)


def _dispatch(backend: str, name: str, args: dict) -> str:
    t0 = time.time()
    try:
        if backend == "neocp" and name in ("set_track_pan", "set_track_volume", "set_send", "set_plugin_parameter"):
            from mixer_guard import exact_track, valid_args, stable_bank, send_pair, verify_send
            if name in ("set_track_pan","set_track_volume") and not valid_args(name, args):
                raise ValueError("invalid pan/volume; use a single numeric target")
            exact_track(args.get("track"), json.loads(READER.call("get_mixer", {}))["channels"],
                        stable_bank(lambda: json.loads(_dispatch("neocp", "mixer_overview", {}))["tracks"]))
            if name == "set_plugin_parameter":
                import plugin_guard
                def read_plugin(method, params):
                    return json.loads(READER.call(method,params))
                identity, initial = plugin_guard.target(args,read_plugin)
            if name == "set_send":
                if not any(k in args for k in ("normalized","on","pre_fader")) or any(
                        k in args and type(args[k]) is not bool for k in ("on","pre_fader")):
                    raise ValueError("send needs normalized or boolean switches")
                def read_sends(t):
                    return json.loads(READER.call("get_sends", {"track": t}))
                def read_info(t):
                    return json.loads(_dispatch("neocp", "get_track_info", {"track": t}))
                track = args["track"]
                before, _ = send_pair(track,args["send_slot"],read_sends(track),read_info(track))
        if backend == "neocp":
            tool = NEOCP.mcp._tool_manager._tools[name]
            kwargs = {k: v for k, v in args.items() if v is not None}
            if name in ("listen", "listen_to_cubase") and not kwargs.get("device"):
                from neocp.capture import list_input_devices
                configured = os.environ.get("NEOCP_LISTEN_DEVICE") or session_audio.DEVICE
                inputs = [d for d in list_input_devices() if d["name"] == configured
                          and d["looks_like_loopback"]]
                if len(inputs) != 1:
                    raise ValueError("Specify an exact loopback device. No default microphone fallback.")
                kwargs["device"] = str(inputs[0]["id"])
            result = tool.fn(**kwargs)
            if name in ("transport", "set_position"):
                initial = json.loads(result) if isinstance(result, str) else result
                result = session_audio.transport_echo(
                    name, kwargs, initial, lambda: json.loads(_dispatch("neocp", "get_transport_state", {})))
            # NeoCP's @tool wrapper serializes dictionaries, including errors.
            if name in ("set_send", "set_plugin_parameter") and isinstance(result, str):
                try:
                    result = json.loads(result)
                except ValueError:
                    return json.dumps({"error": "unparsed write response; inspect before retry",
                                       "response": result}, ensure_ascii=False)
            if name == "set_plugin_parameter" and isinstance(result,dict) and "error" not in result:
                check = plugin_guard.verify(args,identity,result,read_plugin)
                check["previous_normalized"] = initial
                result["plugin_readback"] = check
            text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str)
        else:
            text = READER.call(name, args)
        if backend == "neocp" and name == "set_send" and isinstance(result,dict) and "error" not in result:
            result["send_readback"] = verify_send(args,before["destination"],read_sends,read_info)
            text = json.dumps(result, ensure_ascii=False)
        if name == "set_track_volume":
            from mixer_guard import verify_volume
            payload = json.loads(text)
            if isinstance(payload, dict) and "error" not in payload:
                payload["volume_readback"] = verify_volume(
                    args["track"], args,
                    lambda t: json.loads(READER.call("get_mixer", {"track": t})),
                    lambda t: json.loads(_dispatch("neocp", "get_track_info", {"track": t})))
                text = json.dumps(payload, ensure_ascii=False)
        if name in ("set_track_pan", "set_mixer") and "pan" in args:
            # Preserve the original response. Read only; never retry a write.
            try:
                from pan_check import verify_pan
                payload = json.loads(text)
                track = args.get("track")
                if isinstance(payload, dict) and "error" not in payload:
                    if isinstance(track, str) and track and not track.startswith("trk_"):
                        check = verify_pan(
                            track, float(args["pan"]) * (100 if backend == "neocp" else 1),
                            lambda t: json.loads(READER.call("get_mixer", {"track": t})),
                            lambda t: json.loads(_dispatch("neocp", "get_track_info", {"track": t})))
                    else:
                        check = {"verified": False, "error": "need exact track name"}
                    payload["pan_readback"] = check
                    text = json.dumps(payload, ensure_ascii=False)
            except Exception as exc:
                text = json.dumps({"response": text, "pan_readback": {"verified": False, "error": str(exc)}})
        log.info("ok   %-8s %-28s %.3fs", backend, name, time.time() - t0)
        return text
    except Exception as e:
        log.warning("fail %-8s %-28s %.3fs %s", backend, name, time.time() - t0, e)
        return json.dumps({"error": f"{type(e).__name__}: {e}", "backend": backend, "tool": name}, ensure_ascii=False)


def _safe_param(name: str) -> str:
    return name + "_" if keyword.iskeyword(name) else name


def _register(name: str, backend: str, route: dict, doc: str, params: List[str],
              target_name: Optional[str] = None) -> None:
    """Register a dynamically-signed tool so MCP clients get a real parameter schema.

    Public name may be an alias; backend dispatch always uses target_name (canonical key).
    """
    dispatch_name = target_name or name
    safe = [_safe_param(p) for p in params]
    remap = dict(zip(safe, params))
    unavail_aliases = route.get("unavailable_aliases") or {}
    if name in unavail_aliases:
        doc = f"[Nuendo 13 不可用] {unavail_aliases[name]}\n\n{doc}"
    elif backend == "reader" and route.get("reader_available") is False:
        reason = route.get("unavailable_reason", "unsupported on Nuendo 13")
        doc = f"[Nuendo 13 不可用] {reason}\n\n{doc}"
    elif route.get("partial_note") and backend == route["backend"]:
        doc = f"{doc}\n\n[Nuendo 13 使用边界] {route['partial_note']}"

    if backend == "neocp" and dispatch_name in ("set_track_pan","set_track_volume"):
        doc = "Use exact unique nonnumeric track name in current bank. Check pan_readback or volume_readback. Never retry a write on mismatch.\n" + doc
    if backend == "neocp" and dispatch_name in WRITE_GUARDS:
        risky, _, hint = WRITE_GUARDS[dispatch_name]
        doc = f"[N13 禁用 {risky}] {hint}\n{doc}"

    def handler(**kw: Any) -> str:
        args = {remap.get(k, k): v for k, v in kw.items() if v is not None}
        try:
            _gate(name, route, backend, args)
            if backend == "neocp":
                _check_write(dispatch_name, args)
        except PermissionError as e:
            return json.dumps({"error": str(e), "access": ACCESS, "tool": name}, ensure_ascii=False)
        stopping = (backend == "neocp" and (dispatch_name == "stop_notes" or
                    (dispatch_name == "transport" and args.get("action") in ("stop","record_stop"))))
        if route["read_only"] or stopping:
            return _dispatch(backend, dispatch_name, args)
        return _exclusive_write(lambda: _dispatch(backend, dispatch_name, args))

    handler.__name__ = name
    handler.__doc__ = doc
    handler.__signature__ = inspect.Signature(
        [inspect.Parameter(p, inspect.Parameter.KEYWORD_ONLY, default=None, annotation=Any) for p in safe]
    )
    mcp._tool_manager.add_tool(handler, name=name, description=doc[:900])


# --------------------------------------------------------------------------- register union
for name, route in sorted(ROUTES["routes"].items()):
    if route["backend"] == "neocp":
        tool = NEOCP.mcp._tool_manager._tools[name]
        params = list(inspect.signature(tool.fn).parameters.keys())
        doc = tool.description or name
    else:
        meta = READER_META.get(name, {})
        params = list(meta.get("params", {}).keys())
        doc = meta.get("description", name)
    _register(name, route["backend"], route, doc, params)

    # explicit backend aliases for the 4 colliding names
    for alias, backend in route.get("aliases", {}).items():
        if backend == "neocp":
            tool = NEOCP.mcp._tool_manager._tools[name]
            ap = list(inspect.signature(tool.fn).parameters.keys())
            adoc = f"[NeoCP] {tool.description or name}"
        else:
            meta = READER_META.get(name, {})
            ap = list(meta.get("params", {}).keys())
            adoc = f"[Reader] {meta.get('description', name)}"
        _register(alias, backend, route, adoc, ap, target_name=name)


def _neocp_status_with_warmup(retries: int = 2) -> Dict[str, Any]:
    """NeoCP opens CoreMIDI virtual ports lazily; Nuendo needs ~4s to bind on first call."""
    last: Dict[str, Any] = {}
    for i in range(retries):
        try:
            raw = NEOCP.mcp._tool_manager._tools["connection_status"].fn()
            d = json.loads(raw) if isinstance(raw, str) else dict(raw)
        except Exception as exc:
            d = {"error": str(exc)[:300]}
        if d.get("connected") and d.get("controls"):
            try:
                bridge = NEOCP.bridge()
                with bridge.op_lock:
                    if not bridge.request("ping", timeout=1.2).get("pong"):
                        raise RuntimeError("MIDI bridge did not return pong")
                return d
            except Exception as exc:
                d = {"connected": False, "error": str(exc)}
                if i + 1 < retries:
                    # Ensure reconnects the same bridge on the next status call.
                    bridge = getattr(NEOCP, "_bridge", None)
                    if bridge is not None:
                        bridge.connected = False
        last = d
        if i + 1 < retries:
            time.sleep(2)
    return last


@mcp.tool(name="plugin_parameter_batch", description=(
    "Set 1..8 parameters serially on one exact track in the current MIDI bank. Use project_id from cubase_status. "
    "Each change needs full plugin, parameter, expected and value (normalized). "
    "No automation write. Stops on mismatch; earlier edits remain. Inspect results before retry."))
def plugin_parameter_batch(project_id: str, track: str, changes: List[Dict[str, Any]]) -> str:
    from plugin_batch import apply_plugins
    def execute():
        clock = Timings()
        def decode(raw):
            data=json.loads(raw) if isinstance(raw,str) else raw
            if not isinstance(data,dict) or 'error' in data:
                raise ValueError(str(data))
            return data
        reuse_enabled = True
        def neo(name,args):
            nonlocal reuse_enabled
            if name == 'bank_names':
                # Same mirrored channel list as mixer_overview, without a meters RPC.
                b = NEOCP.bridge()
                with b.op_lock:
                    return {'tracks': b.bank_channels()}
            if name=='set_plugin_parameter':
                from selection_guard import selected_for_write
                item=args.pop('_batch_item')
                reuse=args.pop('_reuse')
                _check_write(name,args)
                b=NEOCP.bridge()
                with b.op_lock:
                    item['selection_reused'] = False
                    if reuse and reuse_enabled:
                        start = time.monotonic()
                        confirmed = selected_for_write(b, args['track'])
                        elapsed = (time.monotonic()-start)*1000
                        item['selection_check_ms'] = round(elapsed, 1)
                        # Never keep paying more than the original 100 ms settle time.
                        reuse_enabled = confirmed and elapsed < 100
                        if reuse_enabled:
                            args.pop('track')
                            item['selection_reused'] = True
                    item['submitted']=True
                    return decode(NEOCP.mcp._tool_manager._tools[name].fn(**args))
            return decode(NEOCP.mcp._tool_manager._tools[name].fn(**args))
        try:
            _gate('set_plugin_parameter',ROUTES['routes']['set_plugin_parameter'],'neocp')
            result=apply_plugins(project_id,track,changes,
                clock.wrap("reader",lambda name,args:decode(READER.call(name,args))),
                clock.wrap("neo",neo))
        except Exception as exc:
            result=dict(error=str(exc),verified=False)
        return json.dumps(clock.finish(result),ensure_ascii=False)
    return _exclusive_write(execute)


@mcp.tool(name="reader_mix_batch", description=(
    "Reader-only cross-page pan (-100..100) and volume_db writes. Requires Reader assist. "
    "Use cubase_status project.id and reader_mixer_page rows. Supply 1..8 changes, each with "
    "id, track (name), field, expected (old value), value. Rejects automation. "
    "Stops on first error; preceding writes remain. Inspect results before retrying."))
def reader_mix_batch(project_id: str, changes: List[Dict[str, Any]]) -> str:
    from reader_edit import apply_mix
    if ACCESS not in ("assist","full"):
        return json.dumps({"error":"unified access blocks writes"})
    def read(method, args):
        data=json.loads(READER.call(method,args))
        if not isinstance(data,dict) or "error" in data:
            raise ValueError(str(data))
        return data
    try:
        def execute():
            clock = Timings()
            result=apply_mix(clock.wrap("reader",read),project_id,changes)
            return json.dumps(clock.finish(result),ensure_ascii=False)
        return _exclusive_write(execute)
    except Exception as exc:
        result={"error":str(exc),"verified":False}
    return json.dumps(result,ensure_ascii=False)


@mcp.tool(name="reader_mixer_page", description=(
    "Read a zero-based page of Reader mixer channels without moving the MIDI bank. "
    "Pass layout from the first result as expected_layout on later calls. "
    "Reader order is independent of MIDI indices. Use channel IDs for Reader reads only."))
def reader_mixer_page(page: int = 0, size: int = 32, expected_layout: Optional[str] = None) -> str:
    from reader_page import mixer_page
    try:
        data = json.loads(READER.call("get_mixer", {}))
        if "error" in data:
            return json.dumps(data, ensure_ascii=False)
        return json.dumps(mixer_page(data,page,size,expected_layout), ensure_ascii=False)
    except Exception as exc:
        return json.dumps({"error":str(exc)}, ensure_ascii=False)


@mcp.tool(name="unified_status", description=(
    "Call first. Pass expected_name for exact project check. See session for transport, access and loopback readiness."
))
def unified_status(expected_name: Optional[str] = None) -> str:
    out: Dict[str, Any] = {
        "access": ACCESS,
        "reader_url": READER_URL,
        "routed_tools": len(ROUTES["routes"]),
        "conflicts_default_to": "neocp",
        "conflicts": ROUTES["conflicts"],
        "routes_version": ROUTES.get("version"),
        "reader_unavailable_tools": sorted(
            [k for k, v in ROUTES["routes"].items() if v.get("reader_available") is False]
            + [a for v in ROUTES["routes"].values() for a in (v.get("unavailable_aliases") or {})]
        ),
        "reader_partial_notes": {
            k: v["partial_note"] for k, v in ROUTES["routes"].items()
            if v.get("partial_note") and v.get("backend") == "reader"
        },
        "route_partial_notes": {
            k: v["partial_note"] for k, v in ROUTES["routes"].items() if v.get("partial_note")
        },
        "backends": {},
    }
    try:
        out["backends"]["neocp"] = _neocp_status_with_warmup()
    except Exception as e:
        out["backends"]["neocp"] = {"error": f"{type(e).__name__}: {e}"}
    try:
        out["backends"]["reader"] = json.loads(READER.call("cubase_status", {}))
    except Exception as e:
        out["backends"]["reader"] = {"error": f"{type(e).__name__}: {e}"}
    neo = out["backends"]["neocp"]
    reader = out["backends"]["reader"]
    if not isinstance(reader, dict):
        reader = {"error": "Invalid status response"}
        out["backends"]["reader"] = reader
    try:
        device = session_audio.loopback()
    except Exception as exc:
        device = {"error": str(exc)}
    state = {}
    if neo.get("connected") and neo.get("controls"):
        try:
            state = _session_call("get_transport_state", {})
        except Exception as exc:
            state = {"error": str(exc)}
    out["session"] = session_audio.inspect_session(
        neo, reader, state, device, ACCESS, expected_name)
    out["session"]["server_dir"] = HERE.name
    out["session"]["monitor"] = blackhole_monitor.snapshot()
    session = out["session"]
    if session["issues"] and any(i in session["issues"] for i in
                                 ("HOST_BUSY","NO_ACTIVE_PROJECT","READER_OFFLINE","PROJECT_MISMATCH")):
        session["next"] = "Check the active project, Reader insert and startup script. Do not start another server."
    elif "MIDI_OFFLINE" in session["issues"]:
        session["next"] = "Check MIDI Remote Bridge ports. Use the existing owner."
    elif not session["ready_to_audition"]:
        session["next"] = "Check transport, access and BlackHole input."
    else:
        session["next"] = "Use audition_section on a non-silent passage before judging audio."
    return json.dumps(out, ensure_ascii=False, default=str)


def _session_call(name, args):
    route = ROUTES["routes"][name]
    _gate(name, route, route["backend"], args)
    result = json.loads(_dispatch(route["backend"], name, args))
    if not isinstance(result, dict) or "error" in result:
        raise RuntimeError(str(result)[:300])
    return result


@mcp.tool(name="monitor_status", description="Read the optional stereo monitor heartbeat, levels, routing, buffer errors and reported latency. Does not start playback or prove speaker audibility.")
def monitor_status() -> str:
    return json.dumps(blackhole_monitor.snapshot(), ensure_ascii=False)


@mcp.tool(name="audition_section", description=(
    "Play 1–15 s from H:MM:SS.mmm in a stopped project. Exact project_id from unified_status. "
    "BlackHole 2ch only. Returns verified signal levels and optional inline stereo WAV; "
    "never records a microphone. Check audio_verified and restored_cursor."))
def audition_section(project_id: str, position: str, seconds: float = 5.0, include_audio: bool = False):
    from mcp.server.mcpserver.utilities.types import Audio
    if ACCESS not in ("assist", "full"):
        return json.dumps({"error": "observe mode blocks playback", "audio_verified": False})
    def play():
        try:
            health = _neocp_status_with_warmup()
            if not (health.get("connected") and health.get("controls")):
                raise RuntimeError("MIDI bridge not responding")
            def status():
                return _session_call("cubase_status", {})
            before = blackhole_monitor.snapshot()
            report, samples = session_audio.audition(
                project_id, position, seconds, status, _session_call)
            report["monitor"] = session_audio.compare_monitor(before, blackhole_monitor.snapshot())
            if report.get("signal_issue"):
                report["hint"] = "Check Stereo Out routing to BlackHole 2ch and choose a non-silent passage."
            text = json.dumps(report, ensure_ascii=False)
            if include_audio and report["audio_verified"]:
                return [text, Audio(data=session_audio.wav_bytes(samples, report["sample_rate"]), format="wav")]
            return text
        except Exception as exc:
            return json.dumps({"error": str(exc), "audio_verified": False,
                               "hint": "Check transport and cursor before retrying."})
    return _exclusive_write(play)


def main() -> None:
    import fcntl
    directory = Path.home() / "Library" / "Application Support" / "NuendoUnifiedMCP"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = (directory / "owner.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("Another unified MCP owns the MIDI bridge. Disconnect that client first.")
    app_support = Path.home() / "Library" / "Application Support"
    READER.local_key = local_key(
        app_support / "Nuendo MCP Reader" / "access.json", ACCESS, READER_URL,
        legacy_path=app_support / "cubase-mcp" / "access.json")
    log.info("starting Nuendo Unified MCP access=%s reader=%s", ACCESS, READER_URL)
    mcp.run()


if __name__ == "__main__":
    main()
