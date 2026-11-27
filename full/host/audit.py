"""Recheck every saved pair from UART bytes; write an aggregate evidence report."""
import argparse
import json
from pathlib import Path
import statistics
from collections import Counter

from cs_data import decode_capture, estimate_distance, verify_pair
from experiment import csv_rows, save_json

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("captures", type=Path)
args = parser.parse_args()
rows, distances = [], {}
totals = Counter()
for logfile in sorted(args.captures.glob("*/*/initiator.log")):
    case = logfile.parent
    a, ra = decode_capture(logfile.read_text(encoding="utf-8"))
    b, rb = decode_capture((case / "reflector.log").read_text(encoding="utf-8"))
    ca, cb = a["config"], b["config"]
    errors = verify_pair(a, b, cb["offset"], ca["channels"], ca["prefix"])
    distance = estimate_distance(a, b, errors)
    for role, side, binaries in (("initiator", a, ra), ("reflector", b, rb)):
        for event, binary in enumerate(binaries):
            if binary != (case / f"{role}-event{event}.bin").read_bytes():
                raise ValueError(f"binary export mismatch: {case} {role}")
        totals["procedures"] += 1
        totals["steps"] += len(side["steps"])
        totals["raw_bytes"] += sum(map(len, binaries))
        totals["tone_records"] += sum(len(step["tones"]) for step in side["steps"])
        for step in side["steps"]:
            if step["mode"] == 2:
                for tone in step["tones"]:
                    totals[f"quality_{tone['quality']}"] += 1
    if distance["available"]:
        distances.setdefault(str(ca["channels"]), []).append(distance["signed_distance_m"])
    rows.append(dict(session=case.parent.name, case=case.name, run=ca["run"],
                     offset=cb["offset"], channels=ca["channels"],
                     execution_pass=not errors, errors=",".join(errors),
                     signed_distance_m=distance.get("signed_distance_m"),
                     accepted_channels=distance.get("accepted_channels"),
                     phase_rmse_rad=distance.get("phase_rmse_rad"),
                     r_squared=distance.get("r_squared")))
    if errors:
        raise ValueError(f"verification failed: {case}: {errors}")
report = dict(paired_runs=len(rows), all_passed=bool(rows) and all(r["execution_pass"] for r in rows),
              totals=dict(totals), distance_statistics={
                  count: dict(n=len(values), minimum_m=min(values), maximum_m=max(values),
                              mean_m=statistics.mean(values),
                              sample_stdev_m=statistics.stdev(values) if len(values)>1 else None,
                              accuracy_verified=False)
                  for count, values in distances.items()})
csv_rows(args.captures / "verified-summary.csv", rows)
save_json(args.captures / "audit.json", report)
print(json.dumps(report, indent=2))
if not report["all_passed"]:
    raise SystemExit(1)
