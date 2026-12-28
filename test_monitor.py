import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
import blackhole_monitor as bh
from session_audio import compare_monitor, Capture, IsolatedCapture


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.audio = Mock()
        self.config = (1, 48000, 2, 48000)
        self.audio.configuration.return_value = self.config
        self.m = bh.Monitor(self.audio)
        self.m.active_configuration = self.config
        self.m.stream = Mock(active=True, latency=(.02, .04))
        self.m.target = 'speakers'

    def send(self, value, error=False):
        data = np.full((512, 2), value, dtype='float32')
        out = np.empty_like(data)
        self.m.forward(data, out, len(data), None, error)
        return out

    def test_silence_and_stall(self):
        self.send(0)
        self.assertEqual(self.m.tick()['state'], 'running')
        self.m.last_callback -= 3
        with self.assertRaisesRegex(RuntimeError, 'stalled'):
            self.m.tick()

    def test_fade_and_levels(self):
        self.m.ramp = np.linspace(0, 1, 960)
        self.m.fade = 960
        self.assertEqual(self.send(.5)[0, 0], 0)
        self.assertEqual(self.send(.5)[-1, 0], .5)
        report = self.m.tick()
        self.assertEqual(report['submitted_dbfs'], [-6.02]*2)
        self.assertTrue(all(report['last_signal_at']))

    def test_invalid(self):
        self.assertFalse(self.send(np.nan).any())
        with self.assertRaisesRegex(RuntimeError, 'Invalid'):
            self.m.tick()

    def test_errors(self):
        for _ in range(3):
            self.send(.02, True)
            self.assertEqual(self.m.tick()['state'], 'degraded')
        self.send(.02, True)
        with self.assertRaisesRegex(RuntimeError, 'Repeated'):
            self.m.tick()
        self.assertEqual(self.m.safe_config, self.config)

    def test_no_callback_cancels_before_play(self):
        with patch('session_audio.loopback', return_value=dict(index=1,rate=48000)), \
                patch('sounddevice.InputStream') as stream, patch('sounddevice.CoreAudioSettings'), \
                patch('session_audio.time.monotonic', side_effect=[0, 2]):
            with self.assertRaisesRegex(RuntimeError, 'Playback cancelled'):
                with Capture():
                    self.fail("Playback must not start")
            stream.return_value.close.assert_called_once()

    def test_switch(self):
        with patch.object(bh, 'sd') as sd:
            sd.default.device = (0, 1)
            sd.query_devices.side_effect = lambda *a: dict(name='USB', max_output_channels=2) if a else [
                dict(name='BlackHole 2ch', max_input_channels=2)]
            self.audio.device_name.return_value = 'USB'
            sd.Stream.return_value.latency = (.1, .1)
            for rate in [44100, 48000, 96000] * 20:
                self.audio.configuration.return_value = (1, rate, 3, 48000)
                self.assertEqual(self.m.tick()['input_hz'], rate)
                self.assertEqual(sd.Stream.call_args.kwargs["latency"],
                                 .005 if rate == 48000 else .010)
            self.assertEqual(self.m.opens, 60)
            self.assertEqual(sd.Stream.call_count, 60)
            self.assertEqual(sd.Stream.return_value.close.call_count, 59)

    def test_worker_timeout(self):
        with patch('session_audio.subprocess.Popen') as popen, \
                patch('session_audio.select.select', return_value=([], [], [])):
            proc = popen.return_value
            proc.poll.return_value = None
            with self.assertRaisesRegex(RuntimeError, "acknowledge"):
                with IsolatedCapture():
                    self.fail("Timed-out worker must not arm playback")
            proc.kill.assert_called_once()
            proc.communicate.assert_called_once()

    def test_worker_capture(self):
        with patch('session_audio.subprocess.Popen') as popen, \
                patch('session_audio.select.select', return_value=([1], [], [])):
            proc = popen.return_value
            proc.returncode = 0
            proc.stdout.readline.side_effect = [b'96000\n', b'ready\n']
            raw = np.full((96000, 2), .01, dtype=np.float32)
            proc.communicate.return_value = raw.tobytes(), b''
            with IsolatedCapture() as cap:
                cap.reset()
            samples, rate = cap.result(.5)
            self.assertEqual(rate, 96000)
            np.testing.assert_array_equal(samples, raw[:48000])
            proc.stdin.write.assert_called_once_with(b'start\n')
            proc.communicate.assert_called_once_with(b'finish\n', timeout=3)

    def test_worker_fault_is_not_silence(self):
        with patch('session_audio.subprocess.Popen') as popen, \
                patch('session_audio.select.select', return_value=([1], [], [])):
            proc = popen.return_value
            proc.returncode = 1
            proc.stdout.readline.side_effect = [b'44100\n', b'ready\n']
            proc.communicate.return_value = b'', b'Sample rate changed'
            with self.assertRaisesRegex(RuntimeError, "Sample rate changed"):
                with IsolatedCapture() as cap:
                    cap.reset()

    def test_feedback(self):
        audio = Mock()
        audio.device_name.return_value = 'BlackHole 2ch'
        self.assertTrue(bh.CoreAudio.routes_to_blackhole(audio, 2))

    def test_recovery(self):
        self.m.last_callback -= 3
        reports = []
        def reopened(config):
            self.m.stream = Mock(active=True, latency=(.02, .04))
            self.m.active_configuration = config
            self.m.reset_meter()
            self.send(.1)
        def publish(report):
            reports.append(report['state'])
            if report['state'] == 'running':
                self.m.running = False
        with patch.object(self.m, 'open_stream', reopened), patch.object(bh, 'publish', publish), \
                patch.object(bh.signal, 'signal'), patch.object(bh.time, 'sleep'):
            self.m.run()
        self.assertEqual(reports, ['recovering', 'running', 'stopped'])

    def test_status(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'test.json'
            self.assertEqual(bh.snapshot(path)['state'], 'not_detected')
            path.write_text('{')
            self.assertEqual(bh.snapshot(path)['state'], 'unreadable')
            with patch.object(bh.time, 'time', return_value=1):
                bh.publish(dict(state='running'), path)
            self.assertEqual(bh.snapshot(path)['state'], 'stale')

    def test_compare(self):
        old = dict(state='running', frames=10, timestamp=4, pid=1, buffer_errors=1)
        new = dict(old, frames=50, last_signal_at=[5, 5])
        self.assertTrue(compare_monitor(old, new)['recent_input_and_submission'])
        self.assertFalse(compare_monitor(old, dict(new, pid=2))['advanced'])
