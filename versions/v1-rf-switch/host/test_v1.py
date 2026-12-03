"""Regression coverage for paired capture and failure retention."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from compare import mode0_by_channel
from cs_data import channel_arrays, decode_capture, verify_pair
from replay import analyze
from experiment import exchange

FIXTURE = Path(__file__).resolve().parents[1] / "evidence" / "historical-replay-input"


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
            config = dict(round_id=2, offset_mhz=1, channels=20, prefix=3, tag_state="on",
                          initiator_sync_antenna=2)
            (root / "initiator.log").write_text("WAIT_END run=1 err=0\nREADY role=0\n")
            execution, report = analyze(root, config, root)
            self.assertFalse(execution["execution_pass"])
            self.assertFalse(execution["idle"]["initiator"])
            self.assertEqual(report["directions"], {})

    def test_switch_profile_and_direction_selection(self):
        config = json.loads((FIXTURE / "config.json").read_text(encoding="utf-8"))
        config["initiator_sync_antenna"] = 2
        with TemporaryDirectory() as tmp:
            sample = Path(tmp) / "input"
            sample.mkdir()
            output = Path(tmp) / "output"
            for role, switch, antenna in (("initiator", "external", 2), ("reflector", "none", 1)):
                original = (FIXTURE / f"{role}.log").read_text(encoding="utf-8")
                text = "\n".join(
                    f"{line} profile=v1-rf-switch switch={switch} sync_ant={antenna}"
                    if line.startswith("CAPTURE ") else line for line in original.splitlines()
                )
                (sample / f"{role}.log").write_text(text + "\n", encoding="utf-8")
            execution, report = analyze(sample, config, output)
            self.assertTrue(execution["execution_pass"], execution["errors"])
            self.assertEqual(set(report["directions"]), {"A_to_B", "B_to_A"})
            self.assertEqual(report["mode0_antenna_requested"], {"initiator": 2, "reflector": 1})
            self.assertEqual(report["mode2_switch_waveform"], "not_captured_by_uart")
            for direction in report["directions"].values():
                self.assertEqual(direction["ordinary_points"], 17)
                self.assertEqual(direction["usable_points"], 0)
            self.assertEqual(len(list(output.glob("*-event0.bin"))), 2)
            for side in report["mode0"].values():
                self.assertEqual([sample["channel"] for sample in side], [40, 41, 42])
            config["sync_channels"] = [30, 31, 32]
            execution, _ = analyze(sample, config, output)
            self.assertFalse(execution["execution_pass"])
            self.assertIn("effective_sync_channels", execution["errors"])
            config.pop("sync_channels")
            config["initiator_sync_antenna"] = 1
            execution, report = analyze(sample, config, output)
            self.assertFalse(execution["execution_pass"])
            self.assertEqual(report["directions"], {})
            self.assertIn("initiator: wrong firmware profile or Mode-0 antenna", execution["errors"])

            config["initiator_sync_antenna"] = 2
            initiator = sample / "initiator.log"
            initiator.write_text(initiator.read_text(encoding="utf-8").replace(
                "switch=external", "switch=emulated"), encoding="utf-8")
            execution, _ = analyze(sample, config, output)
            self.assertFalse(execution["execution_pass"])
            self.assertIn("initiator: wrong firmware profile or Mode-0 antenna", execution["errors"])

    def test_sync_changes_only_shared_triplet(self):
        ends = [decode_capture((FIXTURE / f"{role}.log").read_text(encoding="utf-8"))[0]
                for role in ("initiator", "reflector")]
        sync = (30, 31, 32)
        old = channel_arrays(20, 3, 1, (40, 41, 42))
        new = channel_arrays(20, 3, 1, sync)
        for side, previous, selected in zip(ends, old, new):
            self.assertEqual(selected[:3], sync)
            self.assertEqual(selected[3:], previous[3:])
            side["config"]["sync"] = "30,31,32"
            for step, channel in zip(side["steps"], selected[:3] + selected):
                step["channel"] = channel
        self.assertEqual(verify_pair(*ends, 1, sync_channels=sync), [])
        wrong = deepcopy(ends[1])
        wrong["steps"][3]["channel"] = 40
        self.assertIn("channel_or_index", verify_pair(ends[0], wrong, 1, sync_channels=sync))

    def test_sync_validation_checks_both_arrays(self):
        for sync in ((30, 30, 32), (22, 23, 29), (29, 30, 43), (30, 31, 60)):
            with self.subTest(sync=sync), self.assertRaises(ValueError):
                channel_arrays(20, 3, 1, sync)

    def test_mode0_summary_separates_aa_and_rssi_availability(self):
        def sample(aa, rssi):
            return dict(channel=30, nominal_mhz=2432, aa=aa, rssi_dbm=rssi)

        reports = [{"mode0": {"initiator": [record]}} for record in
                   (sample(0, -50), sample(0, -54), sample(1, -30), sample(0, None))]
        summary = mode0_by_channel(reports)["initiator"]["30"]
        self.assertEqual((summary["reported"], summary["aa_ok"], summary["rssi_samples"]), (4, 3, 2))
        self.assertEqual(summary["median_rssi_dbm"], -52)
