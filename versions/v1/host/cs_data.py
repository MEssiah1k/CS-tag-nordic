"""Lossless CS Test UART decoder and conservative two-ended Mode-2 PBR fit.

SPDX-License-Identifier: Apache-2.0
PCT packing and phase-product convention follow NCS v3.1.0 Zephyr cs.c
and samples/bluetooth/channel_sounding/src/distance_estimation.c.
No third-party numeric libraries required.
"""
import math
import re
import zlib

LEGACY_SYNC_CHANNELS = (40, 41, 42)


def channel_arrays(channels, prefix, offset, sync_channels):
    sync = tuple(sync_channels)
    if len(sync) != 3 or any(type(ch) is not int for ch in sync) or len(set(sync)) != 3:
        raise ValueError("sync_channels must contain three distinct CS channel indices")
    if not 15 <= channels <= 35 or not 3 <= prefix <= channels:
        raise ValueError("expected 15..35 channels and a common prefix of 3..channels")
    a = sync + tuple(range(43, 40 + channels))
    b = a[:prefix] + tuple(ch + offset for ch in a[prefix:])
    for array in (a, b):
        if any(not 2 <= ch <= 76 or 23 <= ch <= 25 for ch in array):
            raise ValueError("channel array contains a reserved or out-of-range CS channel")
        if set(sync).intersection(array[3:]):
            raise ValueError("sync_channels overlap the remaining channels")
    return a, b


def capture_sync(config):
    sync = config.get("sync")
    return LEGACY_SYNC_CHANNELS if sync is None else tuple(map(int, sync.split(",")))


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
        raw = bytes.fromhex(str(record["hex"]))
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


def verify_pair(a, b, offset, channels=20, prefix=3, operations=True, *, sync_channels=None):
    errors = []
    ca, cb = a["config"], b["config"]
    sync = capture_sync(ca) if sync_channels is None else tuple(sync_channels)
    expected_a, expected_b = channel_arrays(channels, prefix, offset, sync)
    if capture_sync(ca) != sync or capture_sync(cb) != sync:
        errors.append("effective_sync_channels")
    if ca["role"] != 0 or cb["role"] != 1:
        errors.append("roles")
    for key in ("run", "nonce", "channels", "prefix"):
        if ca[key] != cb[key]:
            errors.append("paired_" + key)
    for config, expected_offset in ((ca, 0), (cb, offset)):
        if (config["offset"] != expected_offset or config["channels"] != channels
                or config["prefix"] != prefix or config["overflow"]):
            errors.append("effective_config")
    for side in (a, b):
        statuses = side["results"]
        if not statuses or statuses[-1]["proc"] != 0:
            errors.append("procedure_not_complete")
        for status in statuses:
            if (status["sub"] or status["proc_abort"] or status["sub_abort"]
                    or status["abort_step"] != 255 or status["n_ap"] != 1):
                errors.append("controller_status")
        if operations:
            if set(side["operations"]) != {
                    "START_RETURN", "WAIT_RESULT", "STOP_RETURN", "WAIT_END"}:
                errors.append("missing_operations")
            for name, records in side["operations"].items():
                if len(records) != 1 or records[0]["err"]:
                    errors.append(name)
        if any(side["summary"][key] for key in ("empty", "malformed", "overflow")):
            errors.append("summary_error")
        steps = side["steps"]
        if len(steps) != channels + 3 or [s["mode"] for s in steps] != [0]*3 + [2]*channels:
            errors.append("Step_sequence")
    sa, sb = a["steps"], b["steps"]
    if len(sa) == len(sb):
        # Mode-0 and Mode-2 independently start at array index zero.
        for x, y, ch_a, ch_b in zip(sa, sb, expected_a[:3] + expected_a, expected_b[:3] + expected_b):
            if (x["channel"] != ch_a or y["channel"] != ch_b
                    or x["index"] != y["index"] or x["mode"] != y["mode"]):
                errors.append("channel_or_index")
                break
    else:
        errors.append("unequal_Step_counts")
    return sorted(set(errors))


def fit_phase(points):
    """OLS with phase unwrapping, points=(frequency Hz, wrapped phase radians)."""
    if len(points) < 8:
        return dict(available=False, reason="fewer_than_8_accepted_channels")
    points = sorted(points)
    frequencies, phases = [], []
    for frequency, phase in points:
        if phases:
            while phase - phases[-1] > math.pi:
                phase -= 2 * math.pi
            while phase - phases[-1] < -math.pi:
                phase += 2 * math.pi
        frequencies.append(frequency)
        phases.append(phase)
    xmean, ymean = sum(frequencies)/len(points), sum(phases)/len(points)
    denominator = sum((x-xmean)**2 for x in frequencies)
    if not denominator:
        return dict(available=False, reason="zero_frequency_span")
    slope = sum((x-xmean)*(y-ymean) for x, y in zip(frequencies, phases))/denominator
    residual = sum((y - ymean - slope*(x-xmean))**2 for x, y in zip(frequencies, phases))
    total = sum((y-ymean)**2 for y in phases)
    return dict(available=True, signed_distance_m=-slope*299792458/(4*math.pi),
                phase_rmse_rad=math.sqrt(residual/len(points)),
                r_squared=1-residual/total if total else None,
                slope_rad_per_hz=slope, accepted_channels=len(points),
                span_mhz=(max(frequencies)-min(frequencies))/1e6,
                accuracy_verified=False,
                warning="Experimental PBR fit; no ground truth or calibration.")


def estimate_distance(a, b, errors=None):
    if errors is None:
        errors = verify_pair(a, b, b["config"]["offset"],
                             a["config"]["channels"], a["config"]["prefix"])
    if errors:
        return dict(available=False, reason="execution_or_pair_validation_failed")
    if a["config"]["offset"] or b["config"]["offset"]:
        return dict(available=False, reason="heterofrequency_not_a_ranging_measurement")
    points, rejected = [], []
    for x, y in zip(a["steps"], b["steps"]):
        if x["mode"] != 2:
            continue
        tx = [t for t in x["tones"] if t["slot"] == 0 and t["extension"] == 0]
        ty = [t for t in y["tones"] if t["slot"] == 0 and t["extension"] == 0]
        if (len(tx) != 1 or len(ty) != 1 or tx[0]["permutation"] != ty[0]["permutation"]
                or any(t["quality"] > 1 or (t["i"] == 0 and t["q"] == 0) for t in tx+ty)):
            rejected.append(x["index"])
            continue
        za, zb = complex(tx[0]["i"], tx[0]["q"]), complex(ty[0]["i"], ty[0]["q"])
        product = za*zb
        points.append((x["nominal_mhz"]*1e6, math.atan2(product.imag, product.real)))
    result = fit_phase(points)
    result["rejected_step_indices"] = rejected
    return result
