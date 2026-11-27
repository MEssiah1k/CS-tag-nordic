"""Run, retain and independently verify both CS Test endpoints.

Usage: python experiment.py --repeat 3 --offsets 0 1 2 3
Requires pyserial; analysis/replay and unit tests use only Python stdlib.
"""
import argparse
import csv
from datetime import datetime
import json
from pathlib import Path
import subprocess
import time

from cs_data import decode_capture, estimate_distance, fields, verify_pair


def save_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")


class Link:
    def __init__(self, port):
        import serial
        self.port = serial.Serial(port, 115200, timeout=0, write_timeout=2)

    def send(self, text):
        self.port.write((text + "\r").encode("ascii"))
        self.port.flush()

    def read(self):
        return self.port.read(self.port.in_waiting).decode("ascii", errors="replace")


def collect(links, timeout=15, marker="READY "):
    buffers = {name: "" for name in links}
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for name, link in links.items():
            buffers[name] += link.read()
        if all(marker in text and text.rstrip().splitlines()[-1].startswith(marker)
               for text in buffers.values()):
            return buffers
        time.sleep(0.01)
    raise TimeoutError("UART timeout; partial output: " + repr(buffers))


def command(links, commands):
    for name, link in links.items():
        link.send(commands[name])
    logs = collect(links)
    if any("ERROR" in text or "HELP" in text for text in logs.values()):
        raise RuntimeError("command rejected: " + repr(logs))
    return logs


def csv_rows(path, rows):
    if not rows:
        return
    keys = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="", encoding="utf-8-sig") as output:
        writer = csv.DictWriter(output, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)


def export_case(path, texts, offset, channels, prefix):
    path.mkdir(parents=True, exist_ok=True)
    sides, tone_rows, step_rows = {}, [], []
    for name, text in texts.items():
        (path / (name + ".log")).write_text(text, encoding="utf-8")
        decoded, binaries = decode_capture(text)
        sides[name] = decoded
        save_json(path / (name + ".json"), decoded)
        for event, raw in enumerate(binaries):
            (path / f"{name}-event{event}.bin").write_bytes(raw)
        for step in decoded["steps"]:
            step_rows.append(dict(role=name, **{k: v for k, v in step.items()
                                               if k not in ("tones", "mode0")}))
            for tone in step["tones"]:
                tone_rows.append(dict(role=name, index=step["index"],
                                      channel=step["channel"], nominal_mhz=step["nominal_mhz"],
                                      **tone))
    a, b = sides["initiator"], sides["reflector"]
    errors = verify_pair(a, b, offset, channels, prefix)
    distance = estimate_distance(a, b, errors)
    result = dict(run=a["config"]["run"], offset_mhz=offset, channels=channels,
                  execution_pass=not errors, validation_errors=errors, distance=distance)
    csv_rows(path / "steps.csv", step_rows)
    csv_rows(path / "tones.csv", tone_rows)
    save_json(path / "result.json", result)
    return result, sides


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--initiator", default="COM12")
    parser.add_argument("--reflector", default="COM10")
    parser.add_argument("--offsets", nargs="+", type=int, default=[0, 1, 2, 3])
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--channels", type=int, default=20)
    parser.add_argument("--prefix", type=int, default=3)
    parser.add_argument("--nonce", type=lambda s: int(s, 0), default=0x1234)
    parser.add_argument("--output", type=Path, default=Path("captures"))
    parser.add_argument("--reset", action="store_true")
    parser.add_argument("--nrfutil", default="C:/nrfutil/nrfutil.exe")
    parser.add_argument("--serials", default="001057777779,001057733221")
    parser.add_argument("--swap-test", action="store_true",
                        help="also swap runtime roles on the same firmware")
    args = parser.parse_args()
    if args.repeat < 1 or not 15 <= args.channels <= 35 or not 3 <= args.prefix <= args.channels:
        parser.error("repeat >=1, channels 15..35 and prefix 3..channels required")
    root = args.output / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    root.mkdir(parents=True)
    save_json(root / "session.json", {key: str(value) if isinstance(value, Path) else value
                                     for key, value in vars(args).items()})
    links = {}
    records, controls = [], []
    try:
        links = dict(initiator=Link(args.initiator), reflector=Link(args.reflector))
        if args.reset:
            subprocess.run([args.nrfutil, "device", "reset", "--serial-number", args.serials],
                           check=True, timeout=30)
            boot = collect(links, timeout=20)
        else:
            for link in links.values():
                link.read()
                link.send("show")
            boot = collect(links)
        for name, text in boot.items():
            (root / f"boot-{name}.log").write_text(text, encoding="utf-8")
        def setup():
            # Clear offset before switching a device from reflector to initiator.
            for commands in (
                dict.fromkeys(links, "offset 0"),
                dict(initiator="role initiator", reflector="role reflector"),
                dict.fromkeys(links, f"prefix 3"),
                dict.fromkeys(links, f"channels {args.channels}"),
                dict.fromkeys(links, f"prefix {args.prefix}"),
                dict.fromkeys(links, f"nonce {args.nonce}"),
            ):
                controls.append(command(links, commands))
        setup()
        run_id = 1000
        for offset in args.offsets:
            controls.append(command(links, dict(initiator="offset 0",
                                                 reflector=f"offset {offset}")))
            controls.append(command(links, dict.fromkeys(links, "show")))
            for repeat in range(1, args.repeat + 1):
                run_id += 1
                links["reflector"].send(f"run {run_id}")
                time.sleep(0.2)
                links["initiator"].send(f"run {run_id}")
                texts = collect(links, timeout=20)
                case = root / f"k{offset}-r{repeat}"
                # Save before decoding so any parser failure retains its evidence.
                case.mkdir()
                for name, text in texts.items():
                    (case / f"{name}.log").write_text(text, encoding="utf-8")
                result, sides = export_case(case, texts, offset, args.channels, args.prefix)
                records.append(result)
                save_json(root / "results.json", records)
                print(json.dumps(result, ensure_ascii=False), flush=True)
                if not result["execution_pass"]:
                    raise RuntimeError("execution validation failed")
                # Retained capture must replay byte for byte after the run.
                if repeat == 1:
                    replay = command(links, dict.fromkeys(links, "dump"))
                    for name, text in replay.items():
                        (case / f"{name}-dump.log").write_text(text, encoding="utf-8")
                        retained, _ = decode_capture(text)
                        if retained["steps"] != sides[name]["steps"]:
                            raise RuntimeError("dump replay differs")
        # Invalid UART input must not silently alter effective configuration.
        before = command(links, dict.fromkeys(links, "show"))
        for link in links.values():
            link.send("offset 999")
        invalid = collect(links)
        if not all("ERROR invalid" in text for text in invalid.values()):
            raise RuntimeError("invalid offset was accepted")
        after = command(links, dict.fromkeys(links, "show"))
        def config(text):
            return next(fields(line) for line in text.replace("\r", "").splitlines()
                        if line.startswith("CONFIG "))
        if any(config(before[name]) != config(after[name]) for name in links):
            raise RuntimeError("invalid input changed configuration")
        controls.append(dict(invalid=invalid, after=after))
        if args.swap_test:
            links = dict(initiator=links["reflector"], reflector=links["initiator"])
            setup()
            run_id += 1
            links["reflector"].send(f"run {run_id}")
            time.sleep(0.2)
            links["initiator"].send(f"run {run_id}")
            texts = collect(links, timeout=20)
            result, _ = export_case(root / "runtime-role-swap", texts, 0, args.channels, args.prefix)
            result["runtime_role_swap"] = True
            records.append(result)
            print(json.dumps(result), flush=True)
            if not result["execution_pass"]:
                raise RuntimeError("runtime role swap failed")
            # Restore original board roles, offset zero and idle state.
            links = dict(initiator=links["reflector"], reflector=links["initiator"])
            setup()
        save_json(root / "results.json", records)
        csv_rows(root / "summary.csv", [
            {k: v for k, v in record.items() if k not in ("distance", "validation_errors")}
            | {"distance_available": record["distance"]["available"],
               "signed_distance_m": record["distance"].get("signed_distance_m"),
               "accepted_channels": record["distance"].get("accepted_channels")}
            for record in records])
        print("SAVED", root, flush=True)
    finally:
        save_json(root / "controls.json", controls)
        for link in links.values():
            link.port.close()


if __name__ == "__main__":
    main()
