import copy
import math
import unittest
import zlib

from cs_data import decode_capture, decode_steps, estimate_distance, fields, fit_phase, pct_iq, verify_pair


def pack(i, q):
    return ((i & 4095) | ((q & 4095) << 12)).to_bytes(3, "little")


class DecodeTests(unittest.TestCase):
    def test_signed_iq_extremes(self):
        for i in (-2048, -1, 0, 1, 2047):
            for q in (-2048, -1, 0, 1, 2047):
                self.assertEqual(pct_iq(pack(i, q)), (i, q))

    def test_frame_truncation(self):
        for raw in (b"\x02", b"\x02\x28", b"\x02\x28\x09\x00"):
            with self.assertRaises(ValueError):
                decode_steps(raw, 0)

    def test_quality_and_extension_preserved(self):
        data = b"\x00" + pack(-3, 2047) + b"\x00" + pack(0, -2048) + b"\x23"
        steps = decode_steps(bytes((2, 40, len(data))) + data + b"\x02\x29\x00", 0)
        self.assertEqual(steps[0]["tones"][0]["i"], -3)
        self.assertEqual(steps[0]["tones"][1]["extension"], 2)
        self.assertEqual(steps[0]["tones"][1]["quality"], 3)
        self.assertEqual(steps[1]["length"], 0)

    def test_hex_tokens_keep_leading_zeros(self):
        self.assertEqual(fields("RAW hex=000123 crc32=00123456")["hex"], "000123")
        self.assertEqual(fields("TONE pct=000000")["pct"], "000000")

    def test_known_phase_slope(self):
        for distance in (-3.0, 0.0, 1.75, 8.5):
            points = []
            for channel in range(40, 75):
                frequency = (2402 + channel) * 1e6
                phase = -4*math.pi*frequency*distance/299792458 + 0.9
                phase = math.atan2(math.sin(phase), math.cos(phase))
                points.append((frequency, phase))
            fit = fit_phase(points)
            self.assertTrue(fit["available"])
            self.assertAlmostEqual(fit["signed_distance_m"], distance, places=7)

    def test_fit_requires_enough_channels(self):
        self.assertFalse(fit_phase([(2442e6, 0.0)])["available"])

    def test_crc_reference(self):
        self.assertEqual(zlib.crc32(b"123456789"), 0xCBF43926)

    def test_pair_validation_rejects_mismatch(self):
        config = dict(role=0, run=1, nonce=0x1234, channels=20,
                      prefix=3, offset=0, overflow=0)
        status = dict(proc=0, sub=0, proc_abort=0, sub_abort=0, abort_step=255, n_ap=2)
        steps = [dict(index=j, mode=0 if j < 3 else 2,
                      channel=40 + (j if j < 3 else j-3),
                      tones=[dict(extension=0), dict(extension=0), dict(extension=1)] if j >= 3 else []) for j in range(23)]
        a = dict(config=config, results=[status], steps=steps,
                 summary=dict(empty=0, malformed=0, overflow=0), operations={})
        b = copy.deepcopy(a)
        b["config"]["role"] = 1
        self.assertEqual(verify_pair(a, b, 0, operations=False), [])
        self.assertIn("missing_operations", verify_pair(a, b, 0))
        b["config"]["nonce"] += 1
        self.assertIn("paired_nonce", verify_pair(a, b, 0))
        b["steps"][6]["channel"] += 1
        self.assertIn("channel_or_index", verify_pair(a, b, 0))

    def test_crc_failure_detected_on_capture(self):
        text = (
            "CAPTURE run=1 role=0 offset=0 channels=20 prefix=3 nonce=1 "
            "events=1 bytes=3 overflow=0\n"
            "RESULT run=1 event=0 steps=1\n"
            "RAW run=1 event=0 bytes=3 crc32=00000000 hex=022800\n"
        )
        with self.assertRaisesRegex(ValueError, "CRC"):
            decode_capture(text)

    def test_heterofrequency_fit_is_disabled(self):
        side = dict(config=dict(offset=1))
        result = estimate_distance(side, side, [])
        self.assertFalse(result["available"])
        self.assertIn("heterofrequency", result["reason"])


if __name__ == "__main__":
    unittest.main()
