"""Exercise complete and aborted paired captures."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zlib

from cs_data import OFFSET_MHZ, channel_arrays
from compare import compare
from experiment import DEFAULT_CONFIG, configure
from replay import analyze, save_json


def uart_log(role, channels, offset_mhz, *, abort=False, abort_after_sync=False,
             wrong_first_channel=False):
    sync = ",".join(map(str, channels[:3]))
    mode0_steps = [] if abort else [(0, ch) for ch in channels[:3]]
    mode2_steps = [] if abort or abort_after_sync else [(2, ch) for ch in channels]
    steps = mode0_steps + mode2_steps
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
    aborted = abort or abort_after_sync
    return "\n".join([
        *(f"{op} run=1 err=0" for op in ("START_RETURN", "WAIT_RESULT", "STOP_RETURN", "WAIT_END")),
        f"CAPTURE run=1 role={role} offset={role * offset_mhz} channels=20 prefix=0 nonce=4660 sync={sync} "
        f"events=1 bytes={len(raw)} overflow=0 profile=v1-mod",
        f"RESULT run=1 event=0 steps={len(steps)} proc={15 if aborted else 0} sub={15 if aborted else 0} "
        f"proc_abort=0 sub_abort={2 if abort else 0} abort_step={len(steps) if aborted else 255} n_ap=1 "
        f"ref_power=-41 freq_comp_raw=32412 sub_reason={sub_reason}",
        f"RAW run=1 event=0 bytes={len(raw)} crc32={zlib.crc32(raw):08x} hex={raw.hex()}",
        *records,
        f"SUMMARY run=1 steps={len(steps)} mode0={len(mode0_steps)} mode2={len(mode2_steps)} "
        "empty=0 malformed=0 overflow=0",
        f"READY role={role}",
        "",
    ])


class FullShiftTests(unittest.TestCase):
    def run_capture(self, *, abort=False, abort_after_sync=False, wrong_first_channel=False,
                    round_id=1, sync_channels=None, offset_mhz=OFFSET_MHZ):
        config = dict(session_id="fixture", round_id=round_id, offset_mhz=offset_mhz, prefix=0, channels=20,
                      sync_channels=sync_channels or json.loads(DEFAULT_CONFIG.read_bytes())["sync_channels"],
                      nonce=4660, tag_state="off" if abort else "on")
        plans = channel_arrays(20, config["sync_channels"], offset_mhz)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for role, name in enumerate(("initiator", "reflector")):
                (root / f"{name}.log").write_text(
                    uart_log(role, plans[role], offset_mhz, abort=abort, abort_after_sync=abort_after_sync,
                             wrong_first_channel=role == 1 and wrong_first_channel), encoding="utf-8")
            execution, report = analyze(root, config, root)
            with (root / "steps.csv").open(encoding="utf-8-sig", newline="") as stream:
                steps = list(csv.DictReader(stream))
            return execution, report, steps

    def test_default_plan_is_shifted_in_every_step(self):
        config = json.loads(DEFAULT_CONFIG.read_bytes())
        self.assertEqual((config["offset_mhz"], config["tag_shift_hz"]), (3, 3_000_000))
        a, b = channel_arrays(20, config["sync_channels"], config["offset_mhz"])
        self.assertEqual(a, (19, 26, 33) + tuple(range(43, 60)))
        self.assertEqual(b, (22, 29, 36) + tuple(range(46, 63)))
        cross_step_delta = {abs(ch_b - ch_a) for i, ch_a in enumerate(a[:3])
                            for j, ch_b in enumerate(b[:3]) if i != j}
        self.assertEqual(cross_step_delta, {4, 10, 11, 17})
        execution, report, steps = self.run_capture()
        self.assertTrue(execution["execution_pass"], execution["errors"])
        self.assertTrue(report["all_mode0_aa_ok"])
        self.assertEqual(report["mode0_overlap_channels"], [])
        self.assertTrue(report["isolated_mode0_aa_ok"])
        self.assertEqual(len(steps), 46)
        self.assertEqual({row["delta_hz"] for row in steps}, {"3000000"})
        for direction in report["directions"].values():
            self.assertEqual(direction["ordinary_points"], 20)

    def test_reject_cochannel_first_mode0_step(self):
        execution, report, _ = self.run_capture(wrong_first_channel=True)
        self.assertIn("channel_or_index", execution["errors"])
        self.assertFalse(report["all_mode0_aa_ok"])
        self.assertFalse(report["directions"])

    def test_overlapping_plan_cannot_count_as_isolated_sync(self):
        execution, report, steps = self.run_capture(sync_channels=[30, 31, 32], offset_mhz=1)
        self.assertTrue(execution["execution_pass"], execution["errors"])
        self.assertTrue(report["all_mode0_aa_ok"])
        self.assertEqual(report["mode0_overlap_channels"], [31, 32])
        self.assertFalse(report["isolated_mode0_aa_ok"])
        self.assertEqual({row["delta_hz"] for row in steps}, {"1000000"})
        for direction in report["directions"].values():
            self.assertEqual(direction["ordinary_points"], 20)

    def test_previous_round_does_not_contribute_sync_success(self):
        execution, report, _ = self.run_capture(round_id=2)
        self.assertFalse(execution["execution_pass"])
        self.assertFalse(report["all_mode0_aa_ok"])
        self.assertEqual(report["mode0"], {"initiator": [], "reflector": []})
        self.assertEqual(report["controller"], {})

    def test_sync_can_succeed_before_later_abort(self):
        execution, report, _ = self.run_capture(abort_after_sync=True)
        self.assertFalse(execution["execution_pass"])
        self.assertTrue(report["all_mode0_aa_ok"])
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
        for sync in ((20, 31, 32), (24, 31, 32), (74, 31, 32), (30, 30, 32), (30, 31, 43)):
            with self.subTest(sync=sync), self.assertRaises(ValueError):
                channel_arrays(20, sync)
        a, b = channel_arrays(20, (30, 31, 60))
        self.assertEqual((a[2], b[2]), (60, 63))
        self.assertEqual(channel_arrays(34, (19, 26, 33))[1][-1], 76)
        self.assertEqual(channel_arrays(35, (19, 26, 33), 1)[1][-1], 75)
        with self.assertRaises(ValueError):
            channel_arrays(35, (19, 26, 33))

    def test_capture_rejects_old_firmware_before_changing_roles(self):
        config = json.loads(DEFAULT_CONFIG.read_bytes())
        legacy_show = "CONFIG role=0 offset=0 profile=v1-mod\nREADY role=0\n"
        current_show = "CONFIG role=0 offset=0 pair_offset_mhz=3 profile=v1-mod\nREADY role=0\n"
        with TemporaryDirectory() as tmp, patch("experiment.exchange", return_value={
            "initiator": current_show, "reflector": legacy_show,
        }) as exchange:
            with self.assertRaisesRegex(RuntimeError, r"reflector: flash V1-mod \+3 MHz"):
                configure(Path(tmp), {}, config)
            exchange.assert_called_once()

    def test_off_on_off_rejects_an_empty_session(self):
        keys = ("version_id", "schema_version", "config_id", "declared_firmware_sha256",
                "initiator_serial", "reflector_serial", "tag_hw_id", "placement", "setup_notes",
                "calibration_id", "source_sha256")
        with TemporaryDirectory() as tmp:
            sessions = []
            for index, state in enumerate(("off", "on", "off")):
                folder = Path(tmp) / str(index)
                folder.mkdir()
                save_json(folder / "session.json",
                          dict.fromkeys(keys, "fixture") | dict(tag_state=state, attempted=0,
                                                               completed=0, started_at=index, ended_at=index))
                sessions.append(folder)
            with self.assertRaisesRegex(ValueError, "no captured rounds"):
                compare(sessions)


if __name__ == "__main__":
    unittest.main()
