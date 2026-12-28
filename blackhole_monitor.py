"""Monitor BlackHole through the current macOS default output."""

import ctypes as c
import signal
import os
import json
import fcntl
from pathlib import Path
import time
import threading



BLACKHOLE_NAME = "BlackHole 2ch"
SYSTEM_OBJECT = 1
CHECK_INTERVAL = 0.5


def fourcc(code):
    return int.from_bytes(code.encode("ascii"), "big")


class PropertyAddress(c.Structure):
    _fields_ = [
        ("selector", c.c_uint32),
        ("scope", c.c_uint32),
        ("element", c.c_uint32),
    ]


class CoreAudio:
    def __init__(self):
        audio = c.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
        self.get_data = audio.AudioObjectGetPropertyData
        self.get_data.argtypes = [
            c.c_uint32, c.POINTER(PropertyAddress), c.c_uint32, c.c_void_p,
            c.POINTER(c.c_uint32), c.c_void_p,
        ]
        self.get_data.restype = c.c_int32
        self.get_size = audio.AudioObjectGetPropertyDataSize
        self.get_size.argtypes = self.get_data.argtypes[:-1]
        self.get_size.restype = c.c_int32

        foundation = c.CDLL(
            "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
        )
        self.get_string = foundation.CFStringGetCString
        self.get_string.argtypes = [c.c_void_p, c.c_void_p, c.c_long, c.c_uint32]
        self.get_string.restype = c.c_ubyte
        self.release = foundation.CFRelease
        self.release.argtypes = [c.c_void_p]
        self.release.restype = None
        self.device_ids = ()
        self.blackhole_id = None

    def read(self, device, selector, value_type, array=False):
        address = PropertyAddress(fourcc(selector), fourcc("glob"), 0)
        element_size = c.sizeof(value_type)
        size = c.c_uint32(element_size)
        if array:
            status = self.get_size(device, c.byref(address), 0, None, c.byref(size))
            if status:
                raise RuntimeError(f"Core Audio property {selector}: {status}")
            value_type = value_type * (size.value // element_size)
        value = value_type()
        status = self.get_data(device, c.byref(address), 0, None, c.byref(size), c.byref(value))
        if status:
            raise RuntimeError(f"Core Audio property {selector}: {status}")
        if array:
            return tuple(value[:size.value // element_size])
        return value.value

    def device_name(self, device):
        name = self.read(device, "lnam", c.c_void_p)
        try:
            buffer = c.create_string_buffer(1024)
            if not self.get_string(name, buffer, len(buffer), 0x08000100):
                raise RuntimeError(f"Cannot read audio device name for {device}")
            return buffer.value.decode("utf-8")
        finally:
            self.release(name)

    def routes_to_blackhole(self, device):
        if "BlackHole" in self.device_name(device):
            return True
        if self.read(device, "tran", c.c_uint32) == fourcc("grup"):
            subdevices = self.read(device, "agrp", c.c_uint32, array=True)
            return any(self.routes_to_blackhole(subdevice) for subdevice in subdevices)
        return False

    def input_rate(self):
        # PortAudio caches device information. Read live rates and routing from the HAL.
        devices = self.read(SYSTEM_OBJECT, "dev#", c.c_uint32, array=True)
        if devices != self.device_ids:
            matches = [device for device in devices if self.device_name(device) == BLACKHOLE_NAME]
            self.blackhole_id = matches[0] if len(matches) == 1 else None
            self.device_ids = devices
        if self.blackhole_id is None:
            raise RuntimeError(f"{BLACKHOLE_NAME} is unavailable")

        return self.read(self.blackhole_id, "nsrt", c.c_double)

    def configuration(self):
        input_rate = self.input_rate()
        output = self.read(SYSTEM_OBJECT, "dOut", c.c_uint32)
        if not output or self.routes_to_blackhole(output):
            raise RuntimeError("Choose a default output that does not include BlackHole")
        output_rate = self.read(output, "nsrt", c.c_double)
        if input_rate <= 0 or output_rate <= 0:
            raise RuntimeError("Audio device sample rate is unavailable")
        return self.blackhole_id, input_rate, output, output_rate


HOME = Path.home() / "Library/Application Support/MixFormGod"
STATUS = HOME / "monitor.json"
VERSION = "1.7.0"


def snapshot(path=STATUS):
    try:
        info = json.loads(path.read_text())
        age = time.time() - info["timestamp"]
        if not 0 <= age <= 4:
            return dict(state="stale", age_s=round(age, 2))
        info["age_s"] = round(age, 2)
        return info
    except FileNotFoundError:
        return dict(state="not_detected")
    except (OSError, ValueError, TypeError, KeyError):
        return dict(state="unreadable")


def publish(report, path=STATUS):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(report, timestamp=time.time(), version=VERSION),
                              ensure_ascii=False, allow_nan=False))
    tmp.replace(path)


class Monitor:
    def __init__(self, audio=None):
        global np, sd
        import numpy as np
        import sounddevice as sd
        self.audio = audio or CoreAudio()
        self.stream = self.active_configuration = None
        self.running = self.portaudio_initialized = True
        self.frames = self.xruns = self.opens = self.failures = 0
        self.safe_config = None
        self.wake = threading.Event()
        self.reset_meter()

    def reset_meter(self):
        self.last_callback = time.monotonic()
        self.last_xruns = self.xruns
        self.bad_windows = 0
        self.peaks = np.zeros((2, 2))
        self.fault = None
        self.fade = 0
        self.signal_at = [0., 0.]
        self.onset_clock = self.last_sound = 0.
        self.block_frames = 0

    def stop(self, *_):
        self.running = False
        self.wake.set()

    def forward(self, input_data, output_data, frames, timing, status):
        if status:
            self.xruns += 1
            self.wake.set()
        if self.fault or not np.isfinite(input_data).all():
            output_data.fill(0)
            self.fault = "Invalid input samples"
            return
        output_data[:] = input_data
        n_faded = self.fade
        if n_faded:
            n = min(self.fade, frames)
            start = len(self.ramp) - self.fade
            output_data[:n] *= self.ramp[start:start+n, None]
            self.fade -= n
        peaks = self.peaks
        submitted = np.max(np.abs(output_data), axis=0)
        received = np.max(np.abs(input_data), axis=0) if n_faded else submitted
        np.maximum(peaks[0], received, out=peaks[0])
        np.maximum(peaks[1], submitted, out=peaks[1])
        self.frames += frames
        self.block_frames = frames
        self.last_callback = time.monotonic()
        if submitted[0] > .00015 or submitted[1] > .00015:
            if self.last_callback - self.last_sound > .1:
                self.onset_clock = self.last_callback
            self.last_sound = self.last_callback

    def close_stream(self):
        stream, self.stream = self.stream, None
        self.active_configuration = None
        if stream is not None:
            try:
                stream.abort()
            finally:
                stream.close()

    def open_stream(self, configuration):
        _, input_rate, output_device, output_rate = configuration
        self.close_stream()
        # Refresh cached indices and the default output after unplugging a device.
        if self.portaudio_initialized:
            sd._terminate()
            self.portaudio_initialized = False
        sd._initialize()
        self.portaudio_initialized = True
        source = next(
            (index for index, device in enumerate(sd.query_devices())
             if device["name"] == BLACKHOLE_NAME and device["max_input_channels"] >= 2),
            None,
        )
        target = sd.default.device[1]
        if source is None or target < 0:
            raise RuntimeError("BlackHole or the default output is unavailable")
        output = sd.query_devices(target)
        if output["max_output_channels"] < 2 or output["name"] != self.audio.device_name(output_device):
            raise RuntimeError("The default stereo output changed or is unavailable")
        # Keep the output at its native rate and let Core Audio convert the input if needed.
        settings = sd.CoreAudioSettings(change_device_parameters=False)
        self.stream = sd.Stream(
            device=(source, target),
            channels=2,
            samplerate=output_rate,
            dtype="float32",
            latency="high" if configuration == self.safe_config else (.005 if input_rate == output_rate else .010),
            callback=self.forward,
            extra_settings=(settings, settings),
        )
        if configuration != self.audio.configuration():
            self.close_stream()
            raise RuntimeError("Audio routing changed while reopening the stream")
        self.reset_meter()
        self.ramp = np.linspace(0, 1, round(output_rate * .02), dtype="float32")
        self.fade = len(self.ramp)
        self.target = output["name"]
        self.stream.start()
        self.active_configuration = configuration
        self.opens += 1
        print(
            f"monitoring BlackHole ({input_rate:g} Hz) -> "
            f"{output['name']} ({output_rate:g} Hz)",
            flush=True,
        )

    def tick(self):
        config = self.audio.configuration()
        if config != self.active_configuration or self.stream is None or not self.stream.active:
            self.open_stream(config)
        if self.fault:
            raise RuntimeError(self.fault)
        if time.monotonic() - self.last_callback > 2:
            raise RuntimeError("Audio callbacks stalled")
        self.bad_windows = self.bad_windows + 1 if self.xruns != self.last_xruns else 0
        self.last_xruns = self.xruns
        if self.bad_windows >= 4:
            self.safe_config = config
            raise RuntimeError("Repeated buffer errors")
        peaks, self.peaks = self.peaks, np.zeros((2, 2))
        levels = np.round(20 * np.log10(np.maximum(peaks, 1e-8)), 2).tolist()
        for i, pair in enumerate(levels):
            if max(pair) > -80:
                self.signal_at[i] = time.time()
        return dict(state="degraded" if self.bad_windows else "running",
                    onset_clock=self.onset_clock, block_frames=self.block_frames,
                    buffer_mode="high" if self.safe_config == config else "low",
                    last_signal_at=self.signal_at,
                    input_hz=config[1], output_hz=config[3], output=self.target,
                    input_dbfs=levels[0], submitted_dbfs=levels[1],
                    stream_latency_ms=[round(t*1000, 2) for t in self.stream.latency],
                    callback_age_ms=round((time.monotonic()-self.last_callback)*1000, 1))

    def run(self):
        signal.signal(signal.SIGINT, self.stop)
        signal.signal(signal.SIGTERM, self.stop)
        retry = 0
        healthy = 0
        try:
            while self.running:
                try:
                    report = self.tick()
                    healthy += 1
                    if healthy >= 10:
                        retry = 0
                except (RuntimeError, OSError, ValueError, sd.PortAudioError) as exc:
                    if self.active_configuration is not None:
                        self.safe_config = self.active_configuration
                    self.close_stream()
                    healthy = 0
                    retry = min(4, retry + 1)
                    self.failures += 1
                    report = dict(state="recovering", error=str(exc)[:200])
                publish(dict(report, pid=os.getpid(), frames=self.frames, buffer_errors=self.xruns,
                             stream_opens=self.opens, failures=self.failures))
                if healthy and self.running:
                    # Check the shared HAL clock faster than the telemetry refresh.
                    deadline = time.monotonic() + CHECK_INTERVAL
                    while time.monotonic() < deadline:
                        self.wake.wait(min(.05, max(0, deadline-time.monotonic())))
                        self.wake.clear()
                        if not self.running:
                            break
                        try:
                            if self.audio.configuration() == self.active_configuration:
                                continue
                        except (RuntimeError, OSError):
                            pass
                        self.close_stream()
                        time.sleep(.1)
                        break
                    continue
                for _ in range(2**max(0, retry-1) if not healthy else 1):
                    time.sleep(CHECK_INTERVAL)
                    if not self.running:
                        break
        finally:
            self.close_stream()
            publish(dict(state="stopped"))


if __name__ == "__main__":
    os.umask(0o077)
    HOME.mkdir(parents=True, exist_ok=True)
    with (HOME / "monitor.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        Monitor().run()
