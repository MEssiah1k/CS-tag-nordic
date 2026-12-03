"""Compare ordered OFF / ON / OFF V1-mod sessions captured at one placement."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import median


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def mode0_by_channel(reports):
    observations = defaultdict(list)
    for report in reports:
        for role, samples in report.get("mode0", {}).items():
            for sample in samples:
                observations[role, sample["channel"]].append(sample)
    summary = {}
    for (role, channel), samples in sorted(observations.items()):
        matched = [sample for sample in samples if sample["aa"] == 0]
        rssi = [sample["rssi_dbm"] for sample in matched if sample["rssi_dbm"] is not None]
        summary.setdefault(role, {})[str(channel)] = dict(
            nominal_mhz=samples[0]["nominal_mhz"], reported=len(samples), aa_ok=len(matched),
            rssi_samples=len(rssi), median_rssi_dbm=median(rssi) if rssi else None)
    return summary


def compare(folders):
    sessions = [read(folder / "session.json") for folder in folders]
    if [session["tag_state"] for session in sessions] != ["off", "on", "off"]:
        raise ValueError("expected OFF / ON / OFF sessions in order")
    if any(before["ended_at"] > after["started_at"] for before, after in zip(sessions, sessions[1:])):
        raise ValueError("sessions must be chronological and non-overlapping")
    for key in ("version_id", "schema_version", "config_id", "declared_firmware_sha256",
                "initiator_serial", "reflector_serial", "tag_hw_id", "placement", "setup_notes",
                "calibration_id", "source_sha256"):
        if len({session[key] for session in sessions}) != 1:
            raise ValueError(f"session comparison mismatch: {key}")
    phases = []
    for session, folder in zip(sessions, folders):
        reports = [read(path) for path in sorted(folder.glob("round-*/tag-link.json"))]
        if not reports:
            raise ValueError(f"session contains no captured rounds: {folder}")
        valid = [report for report in reports if report["execution_pass"]]
        if (len(reports) != session["attempted"] or len(valid) != session["completed"]
                or [report["round_id"] for report in reports] != list(range(1, len(reports) + 1))
                or any(report["tag_state"] != session["tag_state"] for report in reports)):
            raise ValueError(f"inconsistent round records: {folder}")
        directions = {}
        for direction in ("A_to_B", "B_to_A"):
            observations = [report["directions"][direction] for report in valid]
            usable = [obs["usable_points"] for obs in observations]
            magnitudes = [obs["median_iq_magnitude"] for obs in observations
                          if obs["median_iq_magnitude"] is not None]
            directions[direction] = dict(
                rounds_with_usable_points=sum(points > 0 for points in usable),
                median_usable_points=median(usable) if usable else None,
                median_iq_magnitude=median(magnitudes) if magnitudes else None)
        phases.append(dict(session_id=session["session_id"], tag_state=session["tag_state"],
                           state=session["state"], attempted=len(reports), completed=len(valid),
                           all_mode0_aa_ok_rounds=sum(report["all_mode0_aa_ok"] for report in reports),
                           isolated_mode0_aa_ok_rounds=sum(report["isolated_mode0_aa_ok"] for report in reports),
                           no_cs_sync_rounds={
                               role: sum(any(event["sub_reason"] == "NO_CS_SYNC" for event in
                                             report["controller"].get(role, [])) for report in reports)
                               for role in ("initiator", "reflector")
                           },
                           completion_fraction=len(valid) / len(reports),
                           mode0_by_channel=mode0_by_channel(reports), directions=directions))
    return dict(evidence_status="pending_rf_validation", phases=phases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sessions", type=Path, nargs=3, metavar="SESSION")
    args = parser.parse_args()
    try:
        print(json.dumps(compare(args.sessions), indent=2))
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
