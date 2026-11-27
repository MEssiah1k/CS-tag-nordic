"""Compare ordered OFF / ON / OFF V2 sessions captured at one placement."""
import argparse
import json
from pathlib import Path
from statistics import median


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def compare(folders):
    sessions = [read(folder / "session.json") for folder in folders]
    if [session["tag_state"] for session in sessions] != ["off", "on", "off"]:
        raise ValueError("expected OFF / ON / OFF sessions in order")
    if any(before["ended_at"] > after["started_at"] for before, after in zip(sessions, sessions[1:])):
        raise ValueError("sessions must be chronological and non-overlapping")
    for key in ("version_id", "schema_version", "config_id", "declared_firmware_sha256",
                "initiator_serial", "reflector_serial", "tag_hw_id", "placement", "setup_notes",
                "calibration_id", "source_sha256"):
        if any(session[key] != sessions[0][key] for session in sessions[1:]):
            raise ValueError(f"session comparison mismatch: {key}")
    phases = []
    for session, folder in zip(sessions, folders):
        reports = [read(path) for path in sorted(folder.glob("round-*/tag-link.json"))]
        valid = [report for report in reports if report["execution_pass"]]
        if (len(reports) != session["attempted"] or len(valid) != session["completed"]
                or [report["round_id"] for report in reports] != list(range(1, len(reports) + 1))
                or any(report["tag_state"] != session["tag_state"] for report in reports)):
            raise ValueError(f"inconsistent round records: {folder}")
        directions = {}
        for direction in ("A_to_B", "B_to_A"):
            directions[direction] = {}
            for path in ("1", "2"):
                observations = [report["directions"][direction]["paths"][path] for report in valid]
                usable = [obs["usable_points"] for obs in observations]
                magnitudes = [obs["median_iq_magnitude"] for obs in observations
                              if obs["median_iq_magnitude"] is not None]
                directions[direction][path] = dict(
                    rounds_with_usable_points=sum(points > 0 for points in usable),
                    median_usable_points=median(usable) if usable else None,
                    median_iq_magnitude=median(magnitudes) if magnitudes else None)
        phases.append(dict(session_id=session["session_id"], tag_state=session["tag_state"],
                           state=session["state"], attempted=len(reports), completed=len(valid),
                           completion_fraction=len(valid) / len(reports) if reports else None,
                           directions=directions))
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

