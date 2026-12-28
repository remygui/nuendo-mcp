"""Short Nuendo playback checks. Never open the system default input."""
import io
import math
import re
import time
import wave
import sys
import select
import subprocess
from pathlib import Path

DEVICE = "BlackHole 2ch"


def loopback():
    import sounddevice as sd
    matches = [(i, d) for i, d in enumerate(sd.query_devices())
               if d["name"] == DEVICE and d["max_input_channels"] >= 2]
    if len(matches) != 1:
        raise RuntimeError("Expected one BlackHole 2ch stereo input. No microphone fallback.")
    index, device = matches[0]
    rate = device["default_samplerate"]
    if sys.platform == "darwin":
        from blackhole_monitor import CoreAudio
        rate = CoreAudio().input_rate()
    if not rate or rate <= 0:
        raise RuntimeError("BlackHole rate unavailable")
    return dict(device=DEVICE, index=index, rate=int(rate))


def inspect_session(neo, reader, state, device, access, expected_name=None):
    issues = []
    project = reader.get("project") or {}
    if not neo.get("connected") or not neo.get("controls"):
        issues.append("MIDI_OFFLINE")
    if not reader.get("connected"):
        issues.append("READER_OFFLINE")
    elif not (reader.get("main_thread") or {}).get("responding"):
        issues.append("HOST_BUSY")
    if not project.get("open") or not project.get("id") or not project.get("name"):
        issues.append("NO_ACTIVE_PROJECT")
    elif expected_name is not None and project["name"] != expected_name:
        issues.append("PROJECT_MISMATCH")
    for key in ("playing", "recording", "cycle"):
        if state.get(key) is not False:
            issues.append(key.upper() if state.get(key) else "UNKNOWN_" + key.upper())
    if not state.get("cursor"):
        issues.append("NO_CURSOR")
    elif not re.fullmatch(r'\d+:[0-5]\d:[0-5]\d\.\d{3}',state["cursor"]):
        issues.append("SECONDS_DISPLAY_REQUIRED")
    if device.get("device") != DEVICE:
        issues.append("NO_STEREO_LOOPBACK")
    can_control = access in ("assist", "full")
    if not can_control:
        issues.append("CONTROL_DISABLED")
    return dict(project=project, issues=issues, transport=state, loopback=device,
                midi_controls=neo.get("controls", 0), access=access,
                reader_access=(reader.get("access") or {}).get("mode"),
                ready_to_audition=not issues and can_control and device.get("device")==DEVICE,
                audio_verified=False)


def summarize(samples, rate, seconds):
    import numpy as np
    if samples.ndim != 2 or samples.shape[1] != 2 or len(samples) < rate * seconds * .95:
        raise ValueError("Incomplete stereo capture")
    if not np.isfinite(samples).all():
        raise ValueError("Non-finite samples")
    peak = np.max(np.abs(samples), axis=0)
    rms = np.sqrt(np.mean(samples.astype(float)**2, axis=0))
    def db(values):
        return [round(20 * math.log10(max(float(v), 1e-8)), 2) for v in values]
    reason = None
    if max(peak) < .0001:
        reason = "SILENCE"
    elif min(peak) < .0001:
        reason = "ONE_CHANNEL_SILENT"
    elif max(peak) >= 1:
        reason = "FULL_SCALE"
    return dict(sample_rate=rate, channels=2, duration_s=round(len(samples)/rate, 3),
                peak_dbfs=db(peak), rms_dbfs=db(rms), audio_verified=reason is None,
                signal_issue=reason)


def wav_bytes(samples, rate):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setparams((2, 2, rate, 0, "NONE", ""))
        out.writeframes((samples.clip(-1, 1)*32767).round().astype("<i2").tobytes())
    return buffer.getvalue()


class Capture:
    def __init__(self):
        self.chunks = []
        self.frames = 0
        self.fault = None

    def callback(self, data, frames, timing, status):
        if status:
            self.fault = str(status)
        if self.frames >= self.rate * 20:
            self.fault = "Capture timeout"
            return
        self.frames += frames
        self.chunks.append(data.copy())

    def reset(self):
        self.chunks.clear()
        self.frames = 0

    def __enter__(self):
        import sounddevice as sd
        dev = loopback()
        self.rate = dev["rate"]
        self.stream = sd.InputStream(device=dev["index"], samplerate=self.rate,
            channels=2, dtype="float32", callback=self.callback,
            latency=.005 if self.rate == 48000 else .010,
            extra_settings=sd.CoreAudioSettings(change_device_parameters=False))
        try:
            self.stream.start()
            deadline = time.monotonic() + 1.5
            while not self.frames and time.monotonic() < deadline:
                time.sleep(.01)
            if not self.frames or self.fault:
                raise RuntimeError(self.fault or "No input callback. Playback cancelled.")
        except BaseException:
            self.stream.close()
            raise
        return self

    def __exit__(self, *args):
        self.stream.close()

    def result(self, seconds):
        import numpy as np
        if self.fault or not self.chunks:
            raise RuntimeError(self.fault or "No frames. Check Core Audio input permission.")
        data = np.concatenate(self.chunks)
        return data[:round(seconds*self.rate)], self.rate


class IsolatedCapture:
    """A short-lived Core Audio input owner, independent of MIDI and playback."""
    def __enter__(self):
        self.proc = subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()), "--capture"],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE)
        try:
            self.rate = int(self.reply(5))
        except BaseException:
            self.cancel()
            raise
        return self

    def reply(self, timeout):
        if not select.select([self.proc.stdout], [], [], timeout)[0]:
            raise RuntimeError("BlackHole capture did not acknowledge in time")
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("BlackHole input unavailable. Check the device and input access.")
        return line.strip()

    def reset(self):
        self.proc.stdin.write(b"start\n")
        self.proc.stdin.flush()
        if self.reply(1) != b"ready":
            raise RuntimeError("BlackHole capture not armed")

    def cancel(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.communicate()

    def __exit__(self, kind, *_):
        if kind:
            self.cancel()
            return
        try:
            self.raw, err = self.proc.communicate(b"finish\n", timeout=3)
        except BaseException:
            self.cancel()
            raise
        if self.proc.returncode:
            raise RuntimeError("BlackHole capture failed: " + err.decode(errors="replace")[-200:])

    def result(self, seconds):
        import numpy as np
        data = np.frombuffer(self.raw, dtype="float32").reshape(-1, 2)
        return data[:round(seconds*self.rate)], self.rate


def capture_worker():
    with Capture() as rec:
        print(rec.rate, flush=True)
        if sys.stdin.readline() != "start\n":
            return
        rec.reset()
        print("ready", flush=True)
        if sys.stdin.readline() != "finish\n":
            return
    if loopback()["rate"] != rec.rate:
        raise RuntimeError("Sample rate changed during capture")
    samples, _ = rec.result(20)
    sys.stdout.buffer.write(samples.tobytes())


def audition(project_id, position, seconds, status, call, capture=IsolatedCapture, sleep=time.sleep):
    """Use only a primary seconds display. Never retry any transport command."""
    if not project_id or not re.fullmatch(r'\d+:[0-5]\d:[0-5]\d\.\d{3}', position):
        raise ValueError("Supply the active project_id and H:MM:SS.mmm")
    if not 1 <= seconds <= 15:
        raise ValueError("Use 1 to 15 seconds")
    def check_project():
        s = status()
        if not s.get("connected") or not s.get("main_thread", {}).get("responding") or (
                s.get("project") or {}).get("id") != project_id:
            raise RuntimeError("Reader unavailable or project changed")
    def state():
        return call("get_transport_state", {})
    def idle(t):
        if any(t.get(k) is not False for k in ("playing","recording","cycle")):
            raise RuntimeError("Transport is busy, cycling or unknown")
    def locate(target):
        call("set_position", {"position":target})
        for _ in range(5):
            sleep(.12)
            t = state()
            idle(t)
            if t["cursor"] == target:
                return
        raise RuntimeError("Cursor readback mismatch")
    check_project()
    start = state()
    idle(start)
    origin = start.get("cursor") or ""
    if not re.fullmatch(r'\d+:[0-5]\d:[0-5]\d\.\d{3}',origin):
        raise ValueError("Set Nuendo's primary time display to seconds")
    if any(c.get("automation_write",True) for c in status_mixer(call)):
        raise RuntimeError("Disarm automation Write before playback")
    moved = started = False
    try:
        check_project()
        idle(state())
        moved = True
        locate(position)
        with capture() as rec:
            check_project()
            t = state()
            idle(t)
            if t["cursor"] != position:
                raise RuntimeError("Cursor changed")
            rec.reset()
            started = True
            begin = time.monotonic()
            call("transport", {"action":"play"})
            sleep(.25)
            t = state()
            if t.get("playing") is not True or t.get("recording") is not False:
                raise RuntimeError("Playback not confirmed")
            sleep(max(0, seconds + .1 - (time.monotonic()-begin)))
            t = state()
            if not t.get("playing") or t.get("cursor") in (None, position):
                raise RuntimeError("Playback interrupted or cursor stalled")
    finally:
        if started:
            try:
                check_project()
                t = state()
            except Exception as exc:
                raise RuntimeError("Cannot verify active project or transport. Check playback manually.") from exc
            if t.get("recording") is not False:
                raise RuntimeError("Recording state unsafe. Check transport manually.")
            if t.get("playing"):
                call("transport", {"action":"stop"})
                sleep(.4)
        if moved:
            check_project()
            idle(state())
            locate(origin)
    data, rate = rec.result(seconds)
    result = summarize(data, rate, seconds)
    result.update(project_id=project_id, position=position, restored_cursor=origin, device=DEVICE)
    return result, data


def status_mixer(call):
    rows = call("get_mixer", {})["channels"]
    if not rows:
        raise RuntimeError("No mixer snapshot")
    return rows


def transport_echo(name, args, initial, read, sleep=time.sleep):
    """Merge only delayed transport state. Never resubmit a command."""
    if "error" in initial:
        return initial
    if name == "set_position":
        key = {"cursor":"cursor","left":"left_locator","right":"right_locator"}.get(
            args.get("locator","cursor"))
        expected = initial.get("set")
    else:
        key, expected = {"play":("playing",True), "stop":("playing",False),
                         "record_stop":("recording",False), "record":("recording",True)
                         }.get(str(args.get("action","")).lower(), (None,None))
    if key is None or expected is None:
        return initial
    for delay in (.12, .18, .3, .4):
        sleep(delay)
        sample = read()
        if "error" in sample:
            return dict(initial, verified=False, readback_error=sample["error"])
        initial.update(sample)
        if sample.get(key) == expected:
            initial["verified"] = True
            return initial
    return dict(initial, verified=False, readback_error="Inspect transport; do not replay blindly")


def compare_monitor(before, after):
    result = dict(after, advanced=False)
    if (after.get("state") in ("running", "degraded") and before.get("pid") == after.get("pid")
            and after.get("frames", 0) > before.get("frames", 0)):
        result["advanced"] = True
        result["rerouted"] = before.get("stream_opens") != after.get("stream_opens")
        result["new_buffer_errors"] = after["buffer_errors"] - before["buffer_errors"]
        result["recent_input_and_submission"] = all(
            stamp > before["timestamp"] for stamp in after.get("last_signal_at", [0, 0]))
    return result


if __name__ == "__main__" and sys.argv[1:] == ["--capture"]:
    capture_worker()
