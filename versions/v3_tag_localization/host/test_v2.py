import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cs_data import decode_steps
from replay import analyze
from synthetic_fixture import write_fixture


class ArrayReplayTests(unittest.TestCase):
    def test_reference_path_and_quality_follow_permutation(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = write_fixture(root)
            execution, report = analyze(root, config, root)
            self.assertTrue(execution["execution_pass"], execution["errors"])
            self.assertEqual(report["directions"]["A_to_B"]["paths"]["2"]["usable_points"], 16)
            self.assertEqual(report["usable_reference_pairs"], 17)
            with (root / "reference-pairs.csv").open(encoding="utf-8-sig", newline="") as source:
                rows = list(csv.DictReader(source))
            self.assertEqual(len(rows), 17)
            self.assertEqual([row["b_slot"] for row in rows[:2]], ["0", "1"])
            self.assertEqual({row["delta_hz"] for row in rows}, {"1000000"})
            self.assertEqual({row["path"] for row in rows}, {"1"})
            self.assertEqual(rows[1]["b_slot_start_from_first_slot_us"], "42")
            with (root / "reflector-phase.csv").open(encoding="utf-8-sig", newline="") as source:
                phases = list(csv.DictReader(source))
            self.assertEqual(phases[0]["uncalibrated_phase_difference_rad"], "")
            self.assertEqual(phases[1]["other_minus_reference_slot_time_us"], "-42")
            self.assertNotEqual(phases[1]["uncalibrated_phase_difference_rad"], "")
            config["reference_reflector_antenna"] = 2
            execution, report = analyze(root, config, root)
            self.assertTrue(execution["execution_pass"], execution["errors"])
            self.assertEqual(report["usable_reference_pairs"], 16)

    def test_wrong_path_count_retains_raw_and_fails_pair(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = write_fixture(root)
            log = root / "reflector.log"
            log.write_text(log.read_text().replace("abort_step=255 n_ap=2", "abort_step=255 n_ap=1"))
            execution, report = analyze(root, config, root)
            self.assertFalse(execution["execution_pass"])
            self.assertEqual(report["directions"], {})
            self.assertTrue((root / "reflector-event0.bin").exists())

    def test_impossible_permutation_and_missing_extension_fail_decode(self):
        with self.assertRaisesRegex(ValueError, "slot count or permutation"):
            decode_steps(bytes((2, 40, 13, 2)) + bytes(12), 0, n_ap=2)
        with self.assertRaisesRegex(ValueError, "slot count or permutation"):
            decode_steps(bytes((2, 40, 9, 0)) + bytes(8), 0, n_ap=2)
