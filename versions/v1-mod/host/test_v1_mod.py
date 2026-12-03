"""Exercise complete and aborted paired captures."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zlib

from cs_data import channel_arrays
from replay import analyze


def uart_log(role, channels, *, abort=False, wrong_first_channel=False):
    sync = ",".join(map(str, channels[:3]))
    steps = [] if abort else [(0, ch) for ch in channels[:3]] + [(2, ch) for ch in channels]
    if wrong_first_channel:
        steps[0] = (0, steps[0][1] - 1)
    raw = bytearray()
    records = []
    for index, (mode, ch) in enumerate(steps):
        data = bytes.fromhex("00ca01") + (b"\0\0" if role == 0 else b"")
        if mode == 2:
            data = bytes.fromhex("000100000000000023")
        raw.extend(bytes((mode, ch, len(data))) + data)
        records.append(f"STEP run=1 index={index} mode={mode} channel={ch} len={len(data)} hex={data.hex()}")
        if mode == 2:
            records += [
                f"TONE run=1 index={index} slot=0 permutation=0 pct=010000 i=1 q=0 "
                "quality=0 extension=0 quality_ok=1",
                f"TONE run=1 index={index} slot=1 permutation=0 pct=000000 i=0 q=0 "
                "quality=3 extension=2 quality_ok=0",
            ]
    sub_reason = "NO_CS_SYNC" if abort else "NONE"
    return "\n".join([
        *(f"{op} run=1 err=0" for op in ("START_RETURN", "WAIT_RESULT", "STOP_RETURN", "WAIT_END")),
        f"CAPTURE run=1 role={role} offset={role} channels=20 prefix=0 nonce=4660 sync={sync} "
        f"events=1 bytes={len(raw)} overflow=0 profile=v1-mod",
        f"RESULT run=1 event=0 steps={len(steps)} proc={15 if abort else 0} sub={15 if abort else 0} "
        f"proc_abort=0 sub_abort={2 if abort else 0} abort_step={0 if abort else 255} n_ap=1 "
        f"ref_power=-41 freq_comp_raw=32412 sub_reason={sub_reason}",
        f"RAW run=1 event=0 bytes={len(raw)} crc32={zlib.crc32(raw):08x} hex={raw.hex()}",
        *records,
        f"SUMMARY run=1 steps={len(steps)} mode0={0 if abort else 3} mode2={0 if abort else 20} "
        "empty=0 malformed=0 overflow=0",
        f"READY role={role}",
        "",
    ])


class FullShiftTests(unittest.TestCase):
    def run_capture(self, *, abort=False, wrong_first_channel=False):
        config = dict(session_id="fixture", round_id=1, offset_mhz=1, prefix=0, channels=20,
                      sync_channels=[30, 31, 32], nonce=4660, tag_state="off" if abort else "on")
        plans = channel_arrays(20, config["sync_channels"])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for role, name in enumerate(("initiator", "reflector")):
                (root / f"{name}.log").write_text(
                    uart_log(role, plans[role], abort=abort,
                             wrong_first_channel=role == 1 and wrong_first_channel), encoding="utf-8")
            execution, report = analyze(root, config, root)
            with (root / "steps.csv").open(encoding="utf-8-sig", newline="") as stream:
                steps = list(csv.DictReader(stream))
            return execution, report, steps

    def test_default_plan_is_shifted_in_every_step(self):
        a, b = channel_arrays(20, (30, 31, 32))
        self.assertEqual(a, (30, 31, 32) + tuple(range(43, 60)))
        self.assertEqual(b, (31, 32, 33) + tuple(range(44, 61)))
        execution, report, steps = self.run_capture()
        self.assertTrue(execution["execution_pass"], execution["errors"])
        self.assertTrue(report["all_mode0_aa_ok"])
        self.assertEqual(len(steps), 46)
        self.assertEqual({row["delta_hz"] for row in steps}, {"1000000"})
        for direction in report["directions"].values():
            self.assertEqual(direction["ordinary_points"], 20)

    def test_reject_cochannel_first_mode0_step(self):
        execution, report, _ = self.run_capture(wrong_first_channel=True)
        self.assertIn("channel_or_index", execution["errors"])
        self.assertFalse(report["all_mode0_aa_ok"])
        self.assertFalse(report["directions"])

    def test_sync_abort_keeps_controller_evidence_and_idle_state(self):
        execution, report, steps = self.run_capture(abort=True)
        self.assertFalse(execution["execution_pass"])
        self.assertTrue(all(execution["idle"].values()))
        self.assertEqual(report["controller"]["reflector"][0]["sub_reason"], "NO_CS_SYNC")
        self.assertFalse(report["all_mode0_aa_ok"])
        self.assertFalse(report["directions"])
        self.assertFalse(steps)

    def test_checks_base_and_shifted_tuning_limits(self):
        for sync in ((22, 31, 32), (76, 31, 32), (30, 30, 32), (30, 31, 43)):
            with self.subTest(sync=sync), self.assertRaises(ValueError):
                channel_arrays(20, sync)
        a, b = channel_arrays(20, (30, 31, 60))
        self.assertEqual((a[2], b[2]), (60, 61))


if __name__ == "__main__":
    unittest.main()
