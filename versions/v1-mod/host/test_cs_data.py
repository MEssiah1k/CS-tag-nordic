import unittest
import zlib

from cs_data import decode_capture, decode_steps, fields, pct_iq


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

    def test_crc_reference(self):
        self.assertEqual(zlib.crc32(b"123456789"), 0xCBF43926)

    def test_crc_failure_detected_on_capture(self):
        text = (
            "CAPTURE run=1 role=0 offset=0 channels=20 prefix=3 nonce=1 "
            "events=1 bytes=3 overflow=0\n"
            "RESULT run=1 event=0 steps=1\n"
            "RAW run=1 event=0 bytes=3 crc32=00000000 hex=022800\n"
        )
        with self.assertRaisesRegex(ValueError, "CRC"):
            decode_capture(text)

if __name__ == "__main__":
    unittest.main()
