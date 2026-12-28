"""Local preflight. Does not import NeoCP, start MIDI, play or record."""
import fcntl
import blackhole_monitor
import json
import os
from pathlib import Path
import sys
from importlib.metadata import version

from reader_client import ReaderClient, local_key
from session_audio import loopback


def inspect(expected=None):
    base = Path.home() / "Library/Application Support"
    routes = json.loads(Path(__file__).with_name("routes.json").read_text())
    url = os.environ.get("NUENDO_UNIFIED_READER_URL", routes["reader_url"])
    mode = os.environ.get("NUENDO_UNIFIED_ACCESS", "observe").lower()
    out = dict(version=routes["version"], access=mode, audio_verified=False,
               midi_verified=False, issues=[])
    out["monitor"] = blackhole_monitor.snapshot()
    for dep in ("neocp", "mcp"):
        try:
            out[dep] = version(dep)
        except ImportError:
            out["issues"].append("Missing " + dep)
    if out.get("mcp") != "2.3.0" or out.get("neocp") != "1.3.4":
        out["issues"].append("Check runtime against pyproject.toml")
    try:
        with (base / "NuendoUnifiedMCP/owner.lock").open("rb") as owner:
            fcntl.flock(owner, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        out["owner_running"] = True
    except FileNotFoundError:
        out["owner_running"] = False
    else:
        out["owner_running"] = False
    if not out["owner_running"]:
        out["issues"].append("Connect run.command in your MCP client")
    try:
        out["input"] = loopback()
    except Exception as exc:
        out["issues"].append(str(exc))
    client = ReaderClient(url)
    client.local_key = local_key(base / "Nuendo MCP Reader/access.json", mode, url,
                                 base / "cubase-mcp/access.json")
    try:
        status = json.loads(client.call("cubase_status", {}))
        out["reader_access"] = status.get("access", {}).get("mode")
        project = status.get("project") or {}
        out["project"] = project.get("name")
        if not status.get("connected") or not status.get("main_thread", {}).get("responding"):
            out["issues"].append("Reader or Nuendo main thread unavailable")
        elif not project.get("open") or not project.get("id"):
            out["issues"].append("No active project")
        elif expected and out["project"] != expected:
            out["issues"].append("Wrong project")
        else:
            inserts = json.loads(client.call("get_inserts", {"track":"Stereo Out"}))
            out["reader_slots"] = [i["slot"] for i in inserts.get("inserts", [])
                                   if i.get("plugin") == "Nuendo MCP Reader" and not i.get("bypass")]
            if not out["reader_slots"]:
                out["issues"].append("No enabled Reader on Stereo Out. Check its location.")
        if mode in ("assist", "full") and out["reader_access"] not in ("assist", "full"):
            out["issues"].append("Reader is read-only. Check existing local authorization.")
    except (OSError, ValueError, AttributeError) as exc:
        cause = getattr(exc, "reason", exc)
        if isinstance(cause, PermissionError):
            out["issues"].append("Local connection denied. Run doctor in the host terminal before changing Nuendo or Reader.")
        else:
            out["issues"].append(f"Reader unavailable ({type(cause).__name__}). Check the insert and launch script.")
    out["next"] = "Use unified_status in the existing client. If absent, reload its tool list."
    return out


if __name__ == "__main__":
    result = inspect(sys.argv[1] if len(sys.argv) > 1 else None)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    sys.exit(bool(result["issues"]))
