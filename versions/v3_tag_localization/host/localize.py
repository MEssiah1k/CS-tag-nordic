"""Calibrated, bounded 2D localization from paired V2/V3 UART captures."""
import argparse
import cmath
import csv
import hashlib
import json
import math
import re
import tempfile
from pathlib import Path
from statistics import mean

from replay import analyze, save_csv, save_json

C = 299792458
TAU = math.tau
REVISION = "0.1.0"
ROOT = Path(__file__).resolve().parents[1]


def rms(residuals):
    return math.sqrt(mean(value * value for value in residuals))


def minima(score, low, high, step, tolerance, limit):
    """Bracket minima on a bounded grid, then refine each in its bracket."""
    intervals = max(1, math.ceil((high - low) / step))
    if intervals > 20000:
        raise ValueError("search bounds exceed the supported grid size")
    grid = [low + (high - low) * i / intervals for i in range(intervals + 1)]
    values = [score(x) for x in grid]
    candidates = []
    for i, value in enumerate(values):
        if (i and values[i - 1] < value) or (i < intervals and values[i + 1] < value):
            continue
        left, right = grid[max(0, i - 1)], grid[min(intervals, i + 1)]
        for _ in range(32):
            a, b = (2 * left + right) / 3, (left + 2 * right) / 3
            if score(a) <= score(b):
                right = b
            else:
                left = a
        x = min((grid[i], (left + right) / 2), key=score)
        candidates.append((score(x), x))
    best = min(score for score, _ in candidates)
    return [(x, score) for score, x in sorted(candidates)
            if score <= limit and score <= best + tolerance]


def geometry(d, path_sum, eta):
    cosine = math.cos(eta)
    theta = math.acos(max(-1, min(1, cosine)))
    denominator = 2 * (path_sum - d * cosine)
    if path_sum < d or denominator <= 2e-6 * max(1, d, path_sum):
        return dict(status="invalid_or_degenerate_geometry")
    b = (path_sum - d) * (path_sum + d) / denominator
    a = path_sum - b
    x, y = b * cosine, b * math.sin(eta)
    if min(a, b) <= 1e-9 or abs(a - math.hypot(x - d, y)) > 1e-7 * max(1, path_sum):
        return dict(status="invalid_or_degenerate_geometry")
    return dict(status="valid", theta_deg=math.degrees(theta), a_m=a, b_m=b, tag_xy_m=[x, y])


def finite(value):
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("calibration values must be finite")
    return value


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def validate(cal, config):
    origin = config.get("data_origin")
    expected_status = "synthetic" if origin == "synthetic" else "measured"
    if (cal["status"] != expected_status or config["tag_state"] != "on"
            or cal["model"] != "reciprocal_shift_v1" or cal["tag_shift_hz"] != 1000000
            or cal["reciprocity_validated"] is not True
            or cal["array_calibration_id"] != config["calibration_id"]
            or cal["reference_reflector_antenna"] != config["reference_reflector_antenna"]
            or cal["timing_us"] != config["timing_us"]
            or not config.get("tag_hw_id") or cal["tag_hw_id"] != config["tag_hw_id"]
            or cal.get("array_calibration_sha256") != config.get("calibration_sha256")):
        raise ValueError("capture and validated localization calibration do not match")
    if expected_status == "measured" and not re.fullmatch(r"[0-9a-f]{64}", cal["array_calibration_sha256"] or ""):
        raise ValueError("measured calibration requires the captured V2 calibration hash")


def observations(folder, cal):
    samples = {"range": [], "angle": []}
    diagnostics = []
    for row in read_rows(folder / "reference-pairs.csv"):
        f = int(row["a_nominal_frequency_hz"])
        channel = cal["channels"].get(str(f))
        item = dict(observable="range", step=int(row["index"]), frequency_hz=f,
                    reference_path=int(row["path"]), a_status=row["a_sample_status"],
                    b_status=row["b_sample_status"], status="rejected_tone")
        diagnostics.append(item)
        if row["usable_pair"] != "True":
            continue
        side = [complex(int(row[f"{end}_i"]), int(row[f"{end}_q"])) for end in ("a", "b")]
        item["raw_phase_rad"] = cmath.phase(side[0] * side[1])
        if channel is None:
            item["status"] = "missing_channel_calibration"
            continue
        z = 1 + 0j
        for end, iq in zip(("a", "b"), side):
            if cal["iq_sign"][end] == -1:
                iq = iq.conjugate()
            slot = int(row[f"{end}_slot_start_from_first_slot_us"])
            z *= iq / abs(iq) * cmath.exp(-1j * slot * finite(channel[f"{end}_slot_rad_per_us"]))
        corrected = cmath.phase(z * cmath.exp(-1j * finite(channel["range_bias_rad"])))
        item.update(status="used", corrected_phase_rad=corrected)
        samples["range"].append((f, corrected))
    for row in read_rows(folder / "reflector-phase.csv"):
        g = int(row["b_nominal_frequency_hz"])
        channel = cal["channels"].get(str(g - cal["tag_shift_hz"]))
        item = dict(observable="angle", step=int(row["index"]), frequency_hz=g,
                    reference_path=int(row["reference_path"]), other_path=int(row["other_path"]),
                    reference_status=row["reference_status"], other_status=row["other_status"],
                    status="rejected_tone")
        diagnostics.append(item)
        if not row["uncalibrated_phase_difference_rad"]:
            continue
        raw = float(row["uncalibrated_phase_difference_rad"])
        item["raw_phase_rad"] = raw
        if channel is None:
            item["status"] = "missing_channel_calibration"
            continue
        slot = int(row["other_minus_reference_slot_time_us"])
        phase = (raw * cal["iq_sign"]["b"] - slot * finite(channel["b_slot_rad_per_us"])
                 - finite(channel["array_bias_rad"]))
        corrected = cmath.phase(cmath.exp(1j * phase))
        item.update(status="used", corrected_phase_rad=corrected)
        samples["angle"].append((g, corrected))
    return samples, diagnostics


def solve(samples, cal):
    baseline = finite(cal["baseline_m"])
    low, high = map(finite, cal["path_bounds_m"])
    minimum_span = finite(cal["min_range_span_hz"])
    tolerance = finite(cal["ambiguity_rms_rad"])
    limit = finite(cal["max_phase_rms_rad"])
    dx, dy = map(finite, cal["other_minus_reference_m"])
    bearing = math.radians(finite(cal["array_x_from_ba_deg"]))
    sector = list(map(finite, cal["direction_sector_deg"]))
    length = math.hypot(dx, dy)
    if (not 0 < baseline <= low < high or not 0 < length or not 0 < minimum_span
            or not 0 < tolerance <= limit < math.pi
            or not sector[0] < sector[1] <= sector[0] + 360):
        raise ValueError("invalid geometry, search bounds or quality settings")
    ranges, angles = [], []
    r = sorted(samples["range"])
    observations_count = len({f for f, _ in r})
    span = r[-1][0] - r[0][0] if r else 0
    if observations_count >= 3 and span >= minimum_span:
        def range_score(distance):
            residuals = [cmath.exp(1j * (phase + 2 * TAU * (f - r[0][0]) * distance / C))
                         for f, phase in r]
            intercept = cmath.phase(sum(residuals))
            return rms(cmath.phase(z * cmath.exp(-1j * intercept)) for z in residuals)

        ranges = [dict(path_sum_m=x, phase_rms_rad=residual)
                  for x, residual in minima(range_score, low, high, C / (32 * span), tolerance, limit)]
    if len({f for f, _ in samples["angle"]}) >= 3:
        # Solve for the array-axis projection first. A two-element array gives
        # two planar bearings for each interior projection.
        def angle_score(projection):
            return rms(cmath.phase(cmath.exp(1j * (phase - TAU * f * projection / C)))
                       for f, phase in samples["angle"])

        axis = math.atan2(dy, dx) + bearing
        max_frequency = max(f for f, _ in samples["angle"])
        seen = []
        for projection, residual in minima(angle_score, -length, length,
                                           C / (16 * max_frequency), tolerance, limit):
            separation = math.acos(max(-1, min(1, projection / length)))
            for eta in (axis + separation, axis - separation):
                degrees = sector[0] + (math.degrees(eta) - sector[0]) % 360
                if degrees <= sector[1] and all(abs(math.remainder(degrees - old, 360)) > 1e-6
                                                 for old in seen):
                    seen.append(degrees)
                    eta = math.radians(degrees)
                    angles.append(dict(bearing_deg=degrees, direction_ba_xy=[math.cos(eta), math.sin(eta)],
                                       phase_rms_rad=residual))
    positions = [dict(path_sum_m=rng["path_sum_m"], bearing_deg=angle["bearing_deg"],
                      **geometry(baseline, rng["path_sum_m"], math.radians(angle["bearing_deg"])))
                 for rng in ranges for angle in angles]
    if not positions:
        status = "insufficient_or_inconsistent_observations"
    elif len(positions) > 1:
        status = "ambiguous"
    else:
        status = positions[0]["status"]
    return dict(status=status, range_points=observations_count, range_span_hz=span,
                angle_points=len(samples["angle"]), range_candidates=ranges,
                direction_candidates=angles, position_candidates=positions)


def localize(source, calibration, results):
    names = ["config.json", "initiator.log", "reflector.log"]
    if (source / "execution.json").exists():
        names.append("execution.json")
    payload = {name: (source / name).read_bytes() for name in names}
    cal_bytes = calibration.read_bytes()
    config = json.loads(payload["config.json"])
    cal = json.loads(cal_bytes)
    session = config["session_id"]
    round_id = config["round_id"]
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", session) or type(round_id) is not int or round_id < 1:
        raise ValueError("invalid session or round identifier")
    output = results / session / REVISION / f"round-{round_id:06d}"
    if output.resolve().is_relative_to(source.resolve()):
        raise ValueError("results must be outside the capture round")
    report = dict(session_id=session, round_id=round_id, algorithm_revision=REVISION,
                  data_origin=config.get("data_origin", "capture"), input_round=str(source.resolve()),
                  input_sha256={name: hashlib.sha256(data).hexdigest() for name, data in payload.items()},
                  calibration_sha256=hashlib.sha256(cal_bytes).hexdigest(),
                  algorithm_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    rows = []
    with tempfile.TemporaryDirectory() as temporary:
        staged = Path(temporary)
        for name, data in payload.items():
            (staged / name).write_bytes(data)
        replay = staged / "decoded"
        previous = json.loads(payload.get("execution.json", b"{}"))
        execution, _ = analyze(staged, config, replay, previous.get("transport_error"))
        if not execution["execution_pass"]:
            report.update(status="invalid_capture", errors=execution["errors"])
        else:
            try:
                validate(cal, config)
                if any(cal["iq_sign"][end] not in (-1, 1) for end in ("a", "b")):
                    raise ValueError("IQ signs must be +1 or -1")
                samples, rows = observations(replay, cal)
                report.update(solve(samples, cal))
            except (ValueError, KeyError, TypeError) as exc:
                report.update(status="invalid_calibration", errors=[str(exc)])
    output.mkdir(parents=True, exist_ok=False)
    save_csv(output / "phase-diagnostics.csv", rows)
    save_json(output / "localization.json", report)
    return report, output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("round", type=Path)
    parser.add_argument("--calibration", type=Path, required=True)
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    args = parser.parse_args()
    try:
        report, output = localize(args.round, args.calibration, args.results)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(dict(status=report["status"], output=str(output)), ensure_ascii=False))
    return 0 if report["status"] == "valid" else 1


if __name__ == "__main__":
    raise SystemExit(main())
