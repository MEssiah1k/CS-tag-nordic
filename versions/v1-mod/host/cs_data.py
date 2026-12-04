"""Lossless CS Test UART decoder and V1-mod channel plan verification.

SPDX-License-Identifier: Apache-2.0
PCT packing follows NCS v3.1.0 Zephyr cs.c.
No third-party numeric libraries required.
"""
import re
import zlib

PROFILE = "v1-mod"
OFFSET_MHZ = 3


def channel_arrays(channels, sync_channels, offset_mhz=OFFSET_MHZ):
    if offset_mhz not in (1, OFFSET_MHZ):
        raise ValueError("expected a +3 MHz plan or a historical +1 MHz plan")
    sync = tuple(sync_channels)
    if len(sync) != 3 or any(type(ch) is not int for ch in sync) or len(set(sync)) != 3:
        raise ValueError("sync_channels must contain three distinct CS channel indices")
    # The final base index is 39 + channels; the shifted index must be at most 76.
    max_channels = min(35, 76 - 39 - offset_mhz)
    if not 15 <= channels <= max_channels:
        raise ValueError(f"expected 15..{max_channels} channels for +{offset_mhz} MHz")
    a = sync + tuple(range(43, 40 + channels))
    b = tuple(ch + offset_mhz for ch in a)
    for array in (a, b):
        if any(not 2 <= ch <= 76 or 23 <= ch <= 25 for ch in array):
            raise ValueError("channel array contains a reserved or out-of-range CS channel")
        if set(array[:3]).intersection(array[3:]):
            raise ValueError("sync_channels overlap the remaining channels")
    return a, b


def endpoint_config(role, array, offset_mhz):
    return dict(profile=PROFILE, role=role, offset=role * offset_mhz,
                channels=len(array), prefix=0, sync=",".join(map(str, array[:3])))


def fields(line):
    result = {}
    for key, value in re.findall(r"(\w+)=([^\s]+)", line):
        if key in ("hex", "pct", "crc32"):
            result[key] = value
            continue
        try:
            result[key] = int(value)
        except ValueError:
            result[key] = value
    return result


def signed12(value):
    value &= 0xFFF
    return value - 4096 if value & 0x800 else value


def pct_iq(pct):
    if len(pct) != 3:
        raise ValueError("PCT must have exactly three bytes")
    word = int.from_bytes(pct, "little")
    return signed12(word), signed12(word >> 12)


def decode_steps(raw, role):
    """Decode even empty/aborted steps; reject truncated data without guessing."""
    steps, pos = [], 0
    while pos < len(raw):
        if len(raw) - pos < 3:
            raise ValueError("truncated Step header")
        mode, channel, length = raw[pos:pos + 3]
        pos += 3
        if pos + length > len(raw):
            raise ValueError("truncated Step payload")
        payload = raw[pos:pos + length]
        pos += length
        step = dict(index=len(steps), mode=mode, channel=channel,
                    nominal_mhz=2402 + channel, length=length,
                    hex=payload.hex(), tones=[])
        if length and mode == 0:
            if length != (5 if role == 0 else 3):
                raise ValueError("unexpected Mode-0 length")
            step["mode0"] = dict(
                aa=payload[0] & 15, bit_errors=payload[0] >> 4,
                rssi=int.from_bytes(payload[1:2], "little", signed=True),
                antenna=payload[2],
                freq_offset_raw=int.from_bytes(payload[3:5], "little")
                if role == 0 else None)
        elif length and mode == 2:
            if length < 5 or (length - 1) % 4:
                raise ValueError("unexpected Mode-2 length")
            for slot, start in enumerate(range(1, length, 4)):
                pct = payload[start:start + 3]
                i, q = pct_iq(pct)
                quality, extension = payload[start + 3] & 15, payload[start + 3] >> 4
                step["tones"].append(dict(
                    slot=slot, permutation=payload[0], pct=pct.hex(),
                    i=i, q=q, quality=quality, extension=extension,
                    quality_ok=int(quality <= 1)))
        steps.append(step)
    return steps


def decode_capture(text):
    lines = text.replace("\r", "").splitlines()
    def tagged(tag):
        return [fields(line) for line in lines if line.startswith(tag + " ")]
    caps = tagged("CAPTURE")
    if len(caps) != 1:
        raise ValueError("expected exactly one capture")
    config = caps[0]
    raws, results = tagged("RAW"), tagged("RESULT")
    if len(raws) != config["events"] or len(results) != len(raws):
        raise ValueError("missing result event or RAW payload")
    steps, binaries = [], []
    for event, (record, status) in enumerate(zip(raws, results)):
        if (record["run"] != config["run"] or status["run"] != config["run"]
                or record["event"] != event or status["event"] != event):
            raise ValueError("event/run mismatch")
        raw = bytes.fromhex(str(record.get("hex", "")))
        if len(raw) != record["bytes"] or zlib.crc32(raw) != int(str(record["crc32"]), 16):
            raise ValueError("RAW length/CRC mismatch")
        decoded = decode_steps(raw, config["role"])
        if len(decoded) != status["steps"]:
            raise ValueError("controller reported Step count differs from RAW")
        for step in decoded:
            step["index"] += len(steps)
        steps.extend(decoded)
        binaries.append(raw)
    if sum(map(len, binaries)) != config["bytes"]:
        raise ValueError("capture byte count mismatch")
    printed_steps = tagged("STEP")
    if len(printed_steps) != len(steps):
        raise ValueError("firmware Step log count differs from RAW")
    for step, printed in zip(steps, printed_steps):
        for key, expected in dict(index=step["index"], mode=step["mode"],
                                  channel=step["channel"], len=step["length"]).items():
            if printed.get(key) != expected:
                raise ValueError("firmware Step metadata differs from RAW")
        if str(printed.get("hex", "")) != step["hex"]:
            raise ValueError("firmware Step payload differs from RAW")
    printed_tones = tagged("TONE")
    expected_tones = [(s["index"], t) for s in steps for t in s["tones"]]
    if len(printed_tones) != len(expected_tones):
        raise ValueError("firmware tone count differs from RAW")
    for printed, (index, tone) in zip(printed_tones, expected_tones):
        if printed.get("index") != index:
            raise ValueError("firmware tone Step index mismatch")
        for key, expected in tone.items():
            actual = printed.get(key)
            if actual != expected:
                raise ValueError(f"firmware/Python PCT decode mismatch: {key}")
    summary = tagged("SUMMARY")
    if len(summary) != 1:
        raise ValueError("missing SUMMARY")
    counts = dict(steps=len(steps), mode0=sum(s["mode"] == 0 for s in steps),
                  mode2=sum(s["mode"] == 2 for s in steps),
                  empty=sum(s["length"] == 0 for s in steps))
    if any(summary[0].get(key) != value for key, value in counts.items()):
        raise ValueError("SUMMARY differs from independently decoded RAW")
    if any(record.get("run") != config["run"] for record in
           printed_steps + printed_tones + summary):
        raise ValueError("decoded record run ID mismatch")
    return dict(config=config, results=results, steps=steps, summary=summary[0],
                operations={tag: tagged(tag) for tag in
                            ("START_RETURN", "WAIT_RESULT", "STOP_RETURN", "WAIT_END")}), binaries


def verify_pair(a, b, channels, sync_channels, offset_mhz):
    errors = []
    ca, cb = a["config"], b["config"]
    expected_a, expected_b = channel_arrays(channels, sync_channels, offset_mhz)
    if ca["role"] != 0 or cb["role"] != 1:
        errors.append("roles")
    for key in ("run", "nonce"):
        if ca[key] != cb[key]:
            errors.append("paired_" + key)
    for role, (config, array) in enumerate(((ca, expected_a), (cb, expected_b))):
        expected = endpoint_config(role, array, offset_mhz)
        if config.get("sync") != expected.pop("sync"):
            errors.append("effective_sync_channels")
        if any(config.get(key) != value for key, value in expected.items()) or config["overflow"]:
            errors.append("effective_config")
    for side in (a, b):
        statuses = side["results"]
        if not statuses or statuses[-1]["proc"] != 0:
            errors.append("procedure_not_complete")
        for status in statuses:
            if (status["sub"] or status["proc_abort"] or status["sub_abort"]
                    or status["abort_step"] != 255 or status["n_ap"] != 1):
                errors.append("controller_status")
        for name, records in side["operations"].items():
            if records != [{"run": side["config"]["run"], "err": 0}]:
                errors.append(name)
        if any(side["summary"][key] for key in ("empty", "malformed", "overflow")):
            errors.append("summary_error")
        steps = side["steps"]
        if len(steps) != channels + 3 or [s["mode"] for s in steps] != [0]*3 + [2]*channels:
            errors.append("Step_sequence")
    sa, sb = a["steps"], b["steps"]
    if len(sa) == len(sb):
        # Mode-0 and Mode-2 independently start at array index zero.
        for index, (x, y, ch_a, ch_b) in enumerate(
                zip(sa, sb, expected_a[:3] + expected_a, expected_b[:3] + expected_b)):
            if (x["channel"] != ch_a or y["channel"] != ch_b
                    or x["index"] != index or y["index"] != index):
                errors.append("channel_or_index")
                break
    else:
        errors.append("unequal_Step_counts")
    return sorted(set(errors))
