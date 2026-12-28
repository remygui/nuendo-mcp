"""Manage the optional per-user monitor only. No MIDI or Nuendo operations."""
import json
import os
import plistlib
import subprocess
import sys
import time
from pathlib import Path
from blackhole_monitor import HOME, VERSION, snapshot

LABEL = "com.mixformgod.blackhole-monitor"
DOMAIN = f"gui/{os.getuid()}"
JOB = DOMAIN + "/" + LABEL
PLIST = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
SCRIPT = HOME / "blackhole_monitor.py"


def ctl(*args, check=True):
    # launchd may acknowledge bootout before releasing the previous label.
    for attempt in range(30):
        result = subprocess.run(["/bin/launchctl", *args], check=False,
                                capture_output=True, text=True, timeout=15)
        if args[0] != "bootstrap" or result.returncode != 5:
            break
        time.sleep(.25)
    if check and result.returncode:
        raise RuntimeError(f"launchctl {args[0]}: {result.stderr.strip()}")
    return result


def replace(path, data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    tmp = path.with_suffix(".installing")
    tmp.write_bytes(data)
    tmp.replace(path)


def install():
    os.umask(0o077)
    HOME.mkdir(parents=True, exist_ok=True)
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    old = {p: p.read_bytes() if p.exists() else None for p in (SCRIPT, PLIST)}
    if old[PLIST]:
        job = plistlib.loads(old[PLIST])
        if job.get("Label") != LABEL or job["ProgramArguments"][-1] != str(SCRIPT):
            raise RuntimeError("Unexpected existing login item")
    elif old[SCRIPT]:
        raise RuntimeError("Unmanaged monitor script found")
    source = Path(__file__).with_name(SCRIPT.name).read_bytes()
    config = plistlib.dumps(dict(Label=LABEL, ProgramArguments=[sys.executable, "-B", str(SCRIPT)],
                                 RunAtLoad=True, KeepAlive=True, ThrottleInterval=5))
    running = ctl("print", JOB, check=False).returncode == 0
    if running and not old[PLIST]:
        raise RuntimeError("Unmanaged service with the same label")
    if running and old[SCRIPT] == source and old[PLIST] == config and snapshot()["state"] == "running":
        return
    if running:
        ctl("bootout", JOB)
    try:
        replace(SCRIPT, source)
        replace(PLIST, config)
        started = time.time()
        ctl("bootstrap", DOMAIN, str(PLIST))
        for _ in range(40):
            time.sleep(.25)
            s = snapshot()
            if (s.get("timestamp", 0) >= started and s.get("version") == VERSION
                    and s.get("frames", 0) and s["state"] == "running"):
                return
        raise RuntimeError(f"Monitor did not start: {s}")
    except BaseException:
        ctl("bootout", JOB, check=False)
        for path, data in old.items():
            replace(path, data)
        if running:
            ctl("bootstrap", DOMAIN, str(PLIST))
        raise


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "install":
        install()
    elif cmd == "stop":
        ctl("bootout", JOB)
    elif cmd == "start":
        ctl("bootstrap", DOMAIN, str(PLIST))
    elif cmd != "status":
        sys.exit("Use install, status, stop or start")
    print(json.dumps(snapshot(), ensure_ascii=False, indent=2))
