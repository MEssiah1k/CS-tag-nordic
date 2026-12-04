"""Decode paired V1-mod UART logs and report sync packets and shifted tones."""
import argparse
import csv
import json
import math
from pathlib import Path
from statistics import median

from cs_data import channel_arrays, decode_capture, endpoint_config, fields, verify_pair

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


def analyze(folder, config, output, transport_error=None):
    output.mkdir(parents=True, exist_ok=True)
    errors = [transport_error] if transport_error else []
    sides, steps, tones, idle = {}, [], [], {}
    run = config["round_id"]
    count, sync = (config[key] for key in ("channels", "sync_channels"))
    offset_mhz = config["offset_mhz"]
    if config["prefix"] != 0:
        raise ValueError("V1-mod capture must request the offset in every Step")
    a_plan, b_plan = channel_arrays(count, sync, offset_mhz)
    sync_overlap = sorted(set(a_plan[:3]).intersection(b_plan[:3]))
    expected_pairs = list(zip(a_plan[:3] + a_plan, b_plan[:3] + b_plan))
    mode0 = {role: [] for role in ROLES}
    controller = {}
    sync_captures = set()
    for role_index, (role, plan) in enumerate(zip(ROLES, (a_plan, b_plan))):
        try:
            text = (folder / f"{role}.log").read_text(encoding="utf-8")
            ready = text.rstrip().splitlines()
            idle[role] = (bool(ready) and ready[-1] == f"READY role={ROLES.index(role)}"
                          and ended(text, run))
            if not idle[role]:
                errors.append(f"{role}: READY or successful WAIT_END missing")
            side, binaries = decode_capture(text)
            sides[role] = side
            controller[role] = side["results"]
            expected = dict(endpoint_config(role_index, plan, offset_mhz),
                            run=run, nonce=config["nonce"], overflow=0)
            if (all(side["config"].get(key) == value for key, value in expected.items())
                    and side["operations"]["START_RETURN"] == [{"run": run, "err": 0}]):
                sync_captures.add(role)
            save_json(output / f"{role}.json", side)
            for event, raw in enumerate(binaries):
                (output / f"{role}-event{event}.bin").write_bytes(raw)
            for step in side["steps"]:
                index = step["index"]
                channel_a, channel_b = expected_pairs[index] if index < len(expected_pairs) else (None, None)
                pair = dict(session_id=config["session_id"], round_id=run, role=role,
                            index=index, channel=step["channel"],
                            nominal_frequency_hz=step["nominal_mhz"] * 1000000,
                            expected_a_channel=channel_a, expected_b_channel=channel_b,
                            expected_delta_hz=(channel_b-channel_a)*1000000 if channel_a is not None else None)
                row = dict(pair, **{k: v for k, v in step.items()
                                    if k not in ("tones", "mode0", "channel", "index")})
                if step["mode"] == 0:
                    sample = step.get("mode0", {})
                    rssi = sample.get("rssi")
                    if role in sync_captures:
                        mode0[role].append(dict(
                            channel=step["channel"], nominal_mhz=step["nominal_mhz"],
                            aa=sample.get("aa"),
                            rssi_dbm=rssi if rssi is not None and -127 <= rssi <= 20 else None))
                    row.update({f"mode0_{key}": value for key, value in sample.items()})
                steps.append(row)
                tones.extend(dict(pair, n_ap=1, initiator_antenna=1, reflector_antenna=1, **tone)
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
            errors.extend(verify_pair(*(sides[role] for role in ROLES), count, sync, offset_mhz))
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
                     transport_error=transport_error, controller=controller)
    save_json(output / "execution.json", execution)
    all_sync_aa_ok = all(
        len(mode0[role]) == 3
        and [sample["channel"] for sample in mode0[role] if sample["aa"] == 0] == list(plan[:3])
        for role, plan in zip(ROLES, (a_plan, b_plan))
    )
    report = dict(round_id=run, tag_state=config["tag_state"], execution_pass=not errors,
                  all_mode0_aa_ok=all_sync_aa_ok,
                  mode0_overlap_channels=sync_overlap,
                  isolated_mode0_aa_ok=all_sync_aa_ok and not sync_overlap,
                  evidence_status="pending_rf_validation", mode0=mode0,
                  controller={role: controller[role] for role in ROLES if role in sync_captures},
                  directions={})
    if not errors:
        for role, direction in zip(ROLES, ("B_to_A", "A_to_B")):
            samples = [row for row in tones if row["role"] == role
                       and row.get("delta_hz") == offset_mhz * 1_000_000
                       and row["slot"] == 0 and row["extension"] == 0]
            usable = [row for row in samples if row["quality_ok"] and (row["i"] or row["q"])]
            report["directions"][direction] = dict(
                receiver=role, expected_points=count, ordinary_points=len(samples),
                usable_points=len(usable), quality_counts={str(q): sum(row["quality"] == q for row in samples)
                                                           for q in sorted({row["quality"] for row in samples})},
                median_iq_magnitude=median(math.hypot(row["i"], row["q"]) for row in samples)
                if samples else None)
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
    if args.output.resolve() == args.round.resolve():
        parser.error("choose a separate output directory")
    execution, report = analyze(args.round, config, args.output, transport_error)
    print(json.dumps(report))
    return 0 if execution["execution_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
