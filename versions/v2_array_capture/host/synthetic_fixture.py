"""A deterministic UART fixture with alternating RF path order and quality."""
import json
from pathlib import Path
import zlib

from replay import ROLES, save_json

ROOT = Path(__file__).resolve().parents[1]


def capture(role):
    raw = bytearray()
    records = []
    for index in range(23):
        mode = 0 if index < 3 else 2
        channel = 40 + (index if mode == 0 else index - 3) + (role if index >= 6 else 0)
        if mode == 0:
            data = bytes.fromhex("00d0010000" if role == 0 else "00d001")
        else:
            permutation = index % 2
            data = bytes((permutation,))
            for slot, path in enumerate((1, 2, 2) if not permutation else (2, 1, 1)):
                extension = int(slot == 2)
                quality = 3 if extension else (2 if role and index == 6 and path == 2 else 0)
                i, q = (0, 0) if extension else (100 + role * 100 + path * 10 + index, -path)
                pct = (i | ((q & 4095) << 12)).to_bytes(3, "little")
                data += pct + bytes((quality | extension << 4,))
                records.append(f"TONE run=1 index={index} slot={slot} permutation={permutation} "
                               f"pct={pct.hex()} i={i} q={q} quality={quality} extension={extension} "
                               f"quality_ok={int(quality <= 1)} n_ap=2 path={path} initiator_antenna=1 "
                               f"reflector_antenna={path}")
        raw.extend(bytes((mode, channel, len(data))) + data)
        records.append(f"STEP run=1 index={index} mode={mode} channel={channel} len={len(data)} hex={data.hex()}")
    operations = [f"{name} run=1 err=0" for name in ("START_RETURN", "WAIT_RESULT", "STOP_RETURN", "WAIT_END")]
    return "\n".join(operations + [
        f"CAPTURE run=1 role={role} offset={role} channels=20 prefix=3 nonce=4660 events=1 "
        f"bytes={len(raw)} overflow=0 t_pm=40 t_sw=2 subevent_us=24000",
        "RESULT run=1 event=0 steps=23 proc=0 sub=0 proc_abort=0 sub_abort=0 abort_step=255 n_ap=2",
        f"RAW run=1 event=0 bytes={len(raw)} crc32={zlib.crc32(raw):08x} hex={raw.hex()}",
        *records, "SUMMARY run=1 steps=23 mode0=3 mode2=20 empty=0 malformed=0 overflow=0",
        f"READY role={role}", ""
    ])


def write_fixture(folder):
    folder.mkdir(parents=True, exist_ok=True)
    config = json.loads((ROOT / "configs" / "default.json").read_text())
    config.update(session_id="synthetic-a1-b2", round_id=1, tag_state="unknown",
                  data_origin="synthetic", calibration_id="unavailable", reference_reflector_antenna=1)
    save_json(folder / "config.json", config)
    for role, name in enumerate(ROLES):
        (folder / f"{name}.log").write_text(capture(role), encoding="utf-8")
    return config


if __name__ == "__main__":
    write_fixture(ROOT / "evidence" / "synthetic-replay-input")
