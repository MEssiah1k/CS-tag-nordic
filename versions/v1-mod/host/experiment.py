"""Capture V1-mod with all Steps shifted by +3 MHz from A to B."""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import signal
import time
from uuid import uuid4

from cs_data import OFFSET_MHZ, PROFILE, channel_arrays, endpoint_config
from replay import ROLES, analyze, operations, save_json

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = ROOT / "configs" / "default.json"


def now():
    return datetime.now(timezone.utc).isoformat()


def send(port, command):
    port.write((command + "\r").encode("ascii"))
    port.flush()


def exchange(folder, ports, commands, delay=0, timeout=15, response=None):
    texts = dict.fromkeys(commands, "")
    ready = set()
    with ExitStack() as stack:
        logs = {role: stack.enter_context((folder / f"{role}.log").open("w", encoding="utf-8", newline=""))
                    for role in commands}
        for index, (role, command) in enumerate(commands.items()):
            if index and delay:
                time.sleep(delay)
            send(ports[role], command)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for role in commands:
                port = ports[role]
                chunk = port.read(port.in_waiting).decode("latin-1")
                logs[role].write(chunk)
                logs[role].flush()
                texts[role] += chunk
                lines = texts[role].split("\n")
                complete = [line for line in lines[:-1] if line.strip()]
                if (complete and complete[-1].startswith("READY role=")
                        and (response is None or operations(texts[role], response))):
                    ready.add(role)
            if len(ready) == len(commands):
                return texts
            time.sleep(0.01)
    raise TimeoutError("UART READY timeout: " + ", ".join(commands.keys() - ready))


def configure(folder, ports, config):
    sync = config["sync_channels"]
    arrays = channel_arrays(config["channels"], sync)
    sync_arg = ",".join(map(str, sync))
    reset_sync = ",".join(map(str, json.loads(DEFAULT_CONFIG.read_bytes())["sync_channels"]))
    commands = (
        dict.fromkeys(ROLES, "show"),
        dict(zip(ROLES, ("role initiator", "role reflector"))),
        dict.fromkeys(ROLES, f"sync-base {reset_sync}"),
        dict.fromkeys(ROLES, f"channels {config['channels']}"),
        dict.fromkeys(ROLES, f"nonce {config['nonce']}"),
        dict.fromkeys(ROLES, f"sync-base {sync_arg}"),
        dict.fromkeys(ROLES, "show"),
    )
    for index, pair in enumerate(commands):
        path = folder / "controls" / f"{index:02d}"
        path.mkdir(parents=True)
        replies = exchange(path, ports, pair, response="CONFIG" if index in (0, len(commands) - 1) else "ACK")
        if any("ERROR" in text or "HELP" in text for text in replies.values()):
            raise RuntimeError(f"configuration rejected: {pair}")
        if index == 0:
            for role, text in replies.items():
                declared = operations(text, "CONFIG")[-1]
                if declared.get("profile") != PROFILE or declared.get("pair_offset_mhz") != OFFSET_MHZ:
                    raise RuntimeError(f"{role}: flash V1-mod +{OFFSET_MHZ} MHz firmware before capture")
    effective_config = {}
    for index, role in enumerate(ROLES):
        expected = dict(endpoint_config(index, arrays[index], OFFSET_MHZ),
                        nonce=config["nonce"], pair_offset_mhz=OFFSET_MHZ,
                        n_ap=1, antenna="A1_B1", mode0=3, main=2)
        effective = operations(replies[role], "CONFIG")
        if len(effective) != 1 or any(effective[0].get(key) != value for key, value in expected.items()):
            raise RuntimeError(f"{role}: effective CONFIG mismatch")
        channel_lines = [line.split()[1:] for line in replies[role].splitlines()
                         if line.startswith("CHANNELS ")]
        if channel_lines != [list(map(str, arrays[index]))]:
            raise RuntimeError(f"{role}: effective CHANNELS mismatch")
        effective_config[role] = dict(effective[0], channel_array=list(arrays[index]))
    return effective_config


def recover(folder, ports, idle):
    pending = {role: "stop" for role in ROLES if not idle.get(role)}
    if not pending:
        return True
    path = folder / "recovery"
    path.mkdir()
    # A delayed run can print READY before processing stop. Require the stop reply itself.
    try:
        replies = exchange(path, ports, pending, timeout=15, response="RECOVERY")
    except (OSError, TimeoutError):
        return False
    return all(operations(text, "RECOVERY") == [{"stop": 0, "end": 0}]
               for text in replies.values())


def capture_session(args, config, ports, session, folder, stop, serial_error):
    for role in ROLES:
        ports[role].reset_input_buffer()
    session["effective_config"] = configure(folder, ports, config)
    save_json(folder / "session.json", session)
    while not stop[0] and (args.rounds == 0 or session["attempted"] < args.rounds):
        run = session["attempted"] + 1
        if run > 0x7fffffff:
            break
        case = folder / f"round-{run:06d}"
        case.mkdir()
        round_config = dict(config, session_id=session["session_id"], round_id=run,
                            tag_state=args.tag_state, config_id=session["config_id"], started_at=now())
        save_json(case / "config.json", round_config)
        transport_error = None
        try:
            exchange(case, ports, {role: f"run {run}" for role in reversed(ROLES)}, delay=0.2,
                     timeout=20, response="START_RETURN")
        except (OSError, TimeoutError, serial_error) as exc:
            transport_error = str(exc)
        execution, report = analyze(case, round_config, case, transport_error)
        execution.update(ended_at=now(), transport_error=transport_error)
        if not execution["execution_pass"]:
            execution["recovered"] = recover(case, ports, execution["idle"])
            if not execution["recovered"]:
                session["state"] = "recovery_failed"
        save_json(case / "execution.json", execution)
        session["attempted"] += 1
        session["completed"] += int(execution["execution_pass"])
        save_json(folder / "session.json", session)
        print(json.dumps(report), flush=True)
        if session["state"] == "recovery_failed":
            return
    session["state"] = "stopped" if stop[0] else "finished"


def source_hash():
    digest = hashlib.sha256()
    for path in sorted(ROOT.glob("firmware/**/*")) + sorted((ROOT / "host").glob("*.py")):
        if path.is_file():
            digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--initiator", default="COM12")
    parser.add_argument("--reflector", default="COM10")
    parser.add_argument("--initiator-serial", default="001057777779")
    parser.add_argument("--reflector-serial", default="001057733221")
    parser.add_argument("--rounds", type=int, default=0, help="0 runs until Ctrl+C")
    parser.add_argument("--sync-channels", metavar="CH1,CH2,CH3",
                        help=f"set A's three Mode-0 channels; B is automatically shifted by +{OFFSET_MHZ} MHz")
    parser.add_argument("--tag-state", required=True, choices=("off", "on", "unknown"))
    parser.add_argument("--tag-hw-id", required=True)
    parser.add_argument("--placement", required=True, help="A/B/tag positions and experimental setup")
    parser.add_argument("--setup-notes", default="", help="wiring, supply, LO and gain settings")
    parser.add_argument("--calibration-id", default="unavailable")
    parser.add_argument("--firmware", type=Path, default=ROOT / "bin" / "merged.hex")
    args = parser.parse_args()
    if not 0 <= args.rounds <= 0x7fffffff or args.initiator.upper() == args.reflector.upper():
        parser.error("use distinct ports and 0..2147483647 rounds")
    import serial

    config = json.loads(DEFAULT_CONFIG.read_bytes())
    try:
        if args.sync_channels is not None:
            config["sync_channels"] = [int(ch) for ch in args.sync_channels.split(",")]
        if (config["prefix"] != 0 or config["offset_mhz"] != OFFSET_MHZ
                or config["tag_shift_hz"] != OFFSET_MHZ * 1_000_000):
            raise ValueError(f"V1-mod uses a fixed +{OFFSET_MHZ} MHz offset in every Step")
        channel_arrays(config["channels"], config["sync_channels"])
    except ValueError as exc:
        parser.error(str(exc))
    config_bytes = json.dumps(config, sort_keys=True, separators=(",", ":")).encode("utf-8")
    version = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))
    firmware_hash = hashlib.sha256(args.firmware.read_bytes()).hexdigest()
    session_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:12]
    folder = ROOT / "captures" / session_id
    folder.mkdir(parents=True)
    session = dict(vars(args), firmware=str(args.firmware.resolve()), session_id=session_id,
                   version_id=version["version_id"], revision=version["revision"],
                   schema_version=version["data_schema_version"], config=config,
                   config_id=hashlib.sha256(config_bytes).hexdigest(), source_sha256=source_hash(),
                   declared_firmware_sha256=firmware_hash, started_at=now(), state="running",
                   attempted=0, completed=0, hardware_timestamp="unavailable")
    save_json(folder / "session.json", session)
    stop = [False]
    previous = signal.signal(signal.SIGINT, lambda *_: stop.__setitem__(0, True))
    try:
        with ExitStack() as stack:
            ports = {role: stack.enter_context(serial.Serial(getattr(args, role), 115200,
                                                            timeout=0, write_timeout=2))
                     for role in ROLES}
            capture_session(args, config, ports, session, folder, stop, serial.SerialException)
    except (OSError, RuntimeError, TimeoutError) as exc:
        session.update(state="failed", error=str(exc))
        print(str(exc), flush=True)
    finally:
        signal.signal(signal.SIGINT, previous)
        session.update(ended_at=now(), failed=session["attempted"] - session["completed"])
        save_json(folder / "session.json", session)
        print(f"SAVED {folder}", flush=True)
    return int(session["state"] in ("failed", "recovery_failed") or session["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
