"""Regression coverage for paired capture and failure retention."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from replay import analyze
from experiment import exchange


class FakePort:
    def __init__(self, text):
        self.chunks = iter(text)
        self.chunk = b""

    @property
    def in_waiting(self):
        self.chunk = next(self.chunks, b"")
        return len(self.chunk)

    def read(self, size):
        return self.chunk[:size]

    def write(self, data):
        return len(data)

    def flush(self):
        pass


class CaptureTests(unittest.TestCase):
    def test_recovery_waits_for_stop_reply_after_stale_ready(self):
        with TemporaryDirectory() as tmp:
            port = FakePort([b"READY role=0\r\n", b"RECOVERY stop=0 end=0\r\nREADY role=0\r\n"])
            result = exchange(Path(tmp), {"initiator": port}, {"initiator": "stop"}, response="RECOVERY")
            self.assertIn("RECOVERY stop=0 end=0", result["initiator"])

    def test_uart_timeout_keeps_partial_log(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            port = FakePort([b"partial\r\n"])
            with self.assertRaises(TimeoutError):
                exchange(root, {"initiator": port}, {"initiator": "show"}, timeout=0.05)
            self.assertEqual((root / "initiator.log").read_bytes(), b"partial\r\n")

    def test_missing_capture_never_produces_directional_evidence(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = dict(round_id=2, offset_mhz=1, channels=20, prefix=3, tag_state="on")
            (root / "initiator.log").write_text("WAIT_END run=1 err=0\nREADY role=0\n")
            execution, report = analyze(root, config, root)
            self.assertFalse(execution["execution_pass"])
            self.assertFalse(execution["idle"]["initiator"])
            self.assertEqual(report["directions"], {})

    def test_historical_pair_and_direction_selection(self):
        fixture = Path(__file__).resolve().parents[1] / "evidence" / "historical-replay-input"
        import json
        config = json.loads((fixture / "config.json").read_text(encoding="utf-8"))
        with TemporaryDirectory() as tmp:
            output = Path(tmp)
            execution, report = analyze(fixture, config, output)
            self.assertTrue(execution["execution_pass"], execution["errors"])
            self.assertEqual(set(report["directions"]), {"A_to_B", "B_to_A"})
            for direction in report["directions"].values():
                self.assertEqual(direction["ordinary_points"], 17)
                self.assertEqual(direction["usable_points"], 0)
            self.assertEqual(len(list(output.glob("*-event0.bin"))), 2)
