"""Decode paired V2 UART logs and report directional receive observations."""
import argparse
import csv
import json
import math
from pathlib import Path
from statistics import median

from cs_data import decode_capture, fields, verify_pair

ROLES = ("initiator", "reflector")


def save_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def save_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as output:
        if rows:
            writer = csv.DictWriter(output, fieldnames=list(dict.fromkeys(
                key for row in rows for key in row)))
            writer.writeheader()
            writer.writerows(rows)


def operations(text, tag):
    return [fields(line) for line in text.splitlines() if line.startswith(tag + " ")]


def ended(text, run):
    return operations(text, "WAIT_END") == [{"run": run, "err": 0}]


def wire_timing(config):
    timing = config["timing_us"]
    return dict(t_pm=timing["t_pm"], t_sw=timing["t_sw"], subevent_us=timing["subevent"])


def tone_metadata(tone, timing):
    ordinary = tone["slot"] < tone["n_ap"] and tone["extension"] == 0
    if not ordinary:
        status = "extension_or_invalid_slot"
    elif not tone["quality_ok"]:
        status = "low_or_unavailable_quality"
    elif not (tone["i"] or tone["q"]):
        status = "zero_iq"
    else:
        status = "usable"
    return dict(ordinary=ordinary, sample_status=status, hardware_timestamp="unavailable",
                slot_start_from_first_slot_us=tone["slot"] * (timing["t_pm"] + timing["t_sw"]),
                slot_time_source="protocol_nominal", **timing)


def analyze(folder, config, output, transport_error=None):
    output.mkdir(parents=True, exist_ok=True)
    errors = [transport_error] if transport_error else []
    sides, steps, tones, idle = {}, [], [], {}
    run = config["round_id"]
    if config["offset_mhz"] != 1 or config.get("reference_reflector_antenna") not in (1, 2):
        errors.append("invalid V2 frequency offset or reference reflector antenna")
    offset, count, prefix = (config[key] for key in ("offset_mhz", "channels", "prefix"))
    for role in ROLES:
        try:
            text = (folder / f"{role}.log").read_text(encoding="utf-8")
            ready = text.rstrip().splitlines()
            idle[role] = (bool(ready) and ready[-1] == f"READY role={ROLES.index(role)}"
                          and ended(text, run))
            if not idle[role]:
                errors.append(f"{role}: READY or successful WAIT_END missing")
            def save_raw(event, raw):
                (output / f"{role}-event{event}.bin").write_bytes(raw)

            side, _ = decode_capture(text, raw_sink=save_raw, require_array=True)
            timing = wire_timing(config)
            if any(side["config"].get(key) != value for key, value in timing.items()):
                errors.append(f"{role}: capture timing mismatch")
            sides[role] = side
            save_json(output / f"{role}.json", side)
            for step in side["steps"]:
                index = step["index"]
                tag_step = step["mode"] == 2 and index >= 3 + prefix
                channel_a = 40 + (index if index < 3 else index - 3)
                channel_b = channel_a + (offset if tag_step else 0)
                pair = dict(session_id=config["session_id"], round_id=run, role=role,
                            index=index, channel=step["channel"], config_id=config.get("config_id"),
                            calibration_id=config.get("calibration_id"),
                            nominal_frequency_hz=step["nominal_mhz"] * 1000000,
                            expected_a_channel=channel_a, expected_b_channel=channel_b,
                            expected_delta_hz=(channel_b-channel_a)*1000000,
                            common_prefix=step["mode"] == 2 and not tag_step)
                steps.append(dict(pair, **{k: v for k, v in step.items()
                                           if k not in ("tones", "mode0", "channel", "index")}))
                tones.extend(dict(pair, **tone, **tone_metadata(tone, timing))
                             for tone in step["tones"])
            if side["config"]["run"] != run or side["config"]["nonce"] != config["nonce"]:
                errors.append(f"{role}: unexpected run or nonce")
            for tag, records in side["operations"].items():
                if records != [{"run": run, "err": 0}]:
                    errors.append(f"{role}: {tag} failed or mismatched")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"{role}: {exc}")
    if all(role in sides for role in ROLES):
        try:
            errors.extend(verify_pair(*(sides[role] for role in ROLES), offset, count, prefix))
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"paired capture metadata: {exc}")
        step_pairs = zip(*(sides[role]["steps"] for role in ROLES))
        frequencies = {a["index"]: (a["channel"], b["channel"]) for a, b in step_pairs
                       if a["index"] == b["index"]}
        for row in steps + tones:
            channels = frequencies.get(row["index"])
            if channels is not None:
                a, b = channels
                row.update(a_channel=a, b_channel=b, a_nominal_frequency_hz=(2402+a)*1000000,
                           b_nominal_frequency_hz=(2402+b)*1000000, delta_hz=(b-a)*1000000)
    save_csv(output / "steps.csv", steps)
    save_csv(output / "tones.csv", tones)
    execution = dict(round_id=run, execution_pass=not errors, errors=errors, idle=idle,
                     transport_error=transport_error)
    save_json(output / "execution.json", execution)
    report = dict(round_id=run, tag_state=config["tag_state"], execution_pass=not errors,
                  evidence_status="pending_rf_validation", directions={})
    reference = config.get("reference_reflector_antenna", 1)
    reference_pairs, reflector_phases = [], []
    if not errors:
        tag_samples = [tone for tone in tones if tone["ordinary"] and tone["delta_hz"] == 1000000]
        for role, direction in zip(ROLES, ("B_to_A", "A_to_B")):
            by_path = {}
            for path in (1, 2):
                samples = [tone for tone in tag_samples if tone["role"] == role and tone["path"] == path]
                by_path[str(path)] = dict(
                    expected_points=count-prefix, ordinary_points=len(samples),
                    usable_points=sum(row["sample_status"] == "usable" for row in samples),
                    median_iq_magnitude=median(math.hypot(row["i"], row["q"]) for row in samples)
                    if samples else None)
            report["directions"][direction] = dict(receiver=role, paths=by_path)
        reflector_samples = {(row["index"], row["path"]): row for row in tag_samples
                             if row["role"] == "reflector"}
        for index in range(3 + prefix, 3 + count):
            ref = reflector_samples[index, reference]
            other = reflector_samples[index, 3 - reference]
            usable = all(row["sample_status"] == "usable" for row in (ref, other))
            product = complex(other["i"], other["q"]) * complex(ref["i"], -ref["q"])
            reflector_phases.append(dict(
                session_id=config["session_id"], round_id=run, index=index,
                b_nominal_frequency_hz=ref["b_nominal_frequency_hz"],
                calibration_id=config.get("calibration_id"), reference_path=reference,
                other_path=other["path"], reference_status=ref["sample_status"],
                other_status=other["sample_status"],
                other_minus_reference_slot_time_us=(other["slot_start_from_first_slot_us"]
                                                    - ref["slot_start_from_first_slot_us"]),
                uncalibrated_phase_difference_rad=math.atan2(product.imag, product.real) if usable else None))
        ref_samples = {(row["role"], row["index"]): row for row in tag_samples
                       if row["path"] == reference}
        for index in range(3 + prefix, 3 + count):
            a, b = (ref_samples[(role, index)] for role in ROLES)
            row = {key: a[key] for key in ("session_id", "round_id", "config_id", "calibration_id",
                                           "index", "a_channel", "b_channel", "a_nominal_frequency_hz",
                                           "b_nominal_frequency_hz", "delta_hz", "path",
                                           "initiator_antenna", "reflector_antenna")}
            for prefix_name, tone in (("a", a), ("b", b)):
                for key in ("slot", "permutation", "pct", "i", "q", "quality", "sample_status",
                            "slot_start_from_first_slot_us"):
                    row[f"{prefix_name}_{key}"] = tone[key]
            row["usable_pair"] = all(tone["sample_status"] == "usable" for tone in (a, b))
            reference_pairs.append(row)
    report.update(reference_reflector_antenna=reference,
                  usable_reference_pairs=sum(row["usable_pair"] for row in reference_pairs))
    save_csv(output / "reference-pairs.csv", reference_pairs)
    save_csv(output / "reflector-phase.csv", reflector_phases)
    save_json(output / "tag-link.json", report)
    return execution, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("round", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    config = json.loads((args.round / "config.json").read_text(encoding="utf-8"))
    previous = args.round / "execution.json"
    transport_error = (json.loads(previous.read_text(encoding="utf-8")).get("transport_error")
                       if previous.exists() else None)
    if args.output.resolve() == args.round.resolve() or (args.output.exists() and any(args.output.iterdir())):
        parser.error("choose an empty output directory separate from the source")
    execution, report = analyze(args.round, config, args.output, transport_error)
    print(json.dumps(report))
    return 0 if execution["execution_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())


