"""Capture one fixed-configuration V2 session. Ctrl+C finishes the current round."""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import signal
import time
from uuid import uuid4

from replay import ROLES, analyze, operations, save_json, wire_timing

ROOT = Path(__file__).resolve().parents[1]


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
    commands = (
        dict.fromkeys(ROLES, "show"),
        dict.fromkeys(ROLES, "prefix 3"),
        dict.fromkeys(ROLES, f"channels {config['channels']}"),
        dict.fromkeys(ROLES, f"prefix {config['prefix']}"),
        dict.fromkeys(ROLES, f"nonce {config['nonce']}"),
        {"reflector": "offset 1"},
        dict.fromkeys(ROLES, "show"),
    )
    for index, pair in enumerate(commands):
        path = folder / "controls" / f"{index:02d}"
        path.mkdir(parents=True)
        replies = exchange(path, ports, pair, response="CONFIG" if index in (0, len(commands) - 1) else "ACK")
        if any("ERROR" in text or "HELP" in text for text in replies.values()):
            raise RuntimeError(f"configuration rejected: {pair}")
    for index, role in enumerate(ROLES):
        expected = dict(role=index, offset=index, channels=config["channels"], prefix=config["prefix"],
                        nonce=config["nonce"], n_ap=2, antenna="A1_B2", local_antennas=index+1,
                        mode0=3, main=2, **wire_timing(config))
        effective = operations(replies[role], "CONFIG")
        if len(effective) != 1 or any(effective[0].get(key) != value for key, value in expected.items()):
            raise RuntimeError(f"{role}: effective CONFIG mismatch")
    return {role: operations(replies[role], "CONFIG")[0] for role in ROLES}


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
            exchange(case, ports, {role: f"run {run}" for role in reversed(ROLES)}, delay=0.2, timeout=20)
        except (OSError, TimeoutError, serial_error) as exc:
            transport_error = str(exc)
        exchange_finished_at = now()
        execution, report = analyze(case, round_config, case, transport_error)
        execution.update(host_uart_exchange_finished_at=exchange_finished_at,
                         ended_at=now(), transport_error=transport_error)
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
    parser.add_argument("--tag-state", required=True, choices=("off", "on", "unknown"))
    parser.add_argument("--tag-hw-id", required=True)
    parser.add_argument("--placement", required=True, help="A/B/tag positions and experimental setup")
    parser.add_argument("--setup-notes", default="", help="wiring, supply, LO and gain settings")
    parser.add_argument("--calibration", type=Path, default=ROOT / "calibration" / "array.template.json")
    parser.add_argument("--switch-us", type=int, choices=(1, 2, 4, 10), default=2)
    for role in ROLES:
        parser.add_argument(f"--{role}-firmware", type=Path, default=ROOT / "bin" / role / "merged.hex")
    args = parser.parse_args()
    if not 0 <= args.rounds <= 0x7fffffff or args.initiator.upper() == args.reflector.upper():
        parser.error("use distinct ports and 0..2147483647 rounds")
    import serial

    config_bytes = (ROOT / "configs" / "default.json").read_bytes()
    config = json.loads(config_bytes)
    config["timing_us"]["t_sw"] = args.switch_us
    calibration_bytes = args.calibration.read_bytes()
    calibration = json.loads(calibration_bytes)
    if calibration["reference_reflector_antenna"] not in (1, 2):
        parser.error("reference reflector antenna must be 1 or 2")
    if calibration["switch"]["configured_us"] != args.switch_us:
        parser.error("calibration switch time and --switch-us must match")
    config.update(calibration_id=calibration["calibration_id"],
                  calibration_sha256=hashlib.sha256(calibration_bytes).hexdigest(),
                  reference_reflector_antenna=calibration["reference_reflector_antenna"])
    version = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))
    firmware_hash = {role: hashlib.sha256(getattr(args, f"{role}_firmware").read_bytes()).hexdigest()
                     for role in ROLES}
    session_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:12]
    folder = ROOT / "captures" / session_id
    folder.mkdir(parents=True)
    (folder / "calibration.json").write_bytes(calibration_bytes)
    session = dict({key: str(value.resolve()) if isinstance(value, Path) else value
                    for key, value in vars(args).items()}, session_id=session_id,
                   calibration_id=config["calibration_id"],
                   version_id=version["version_id"], revision=version["revision"],
                   schema_version=version["data_schema_version"], config=config,
                   config_id=hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest(), source_sha256=source_hash(),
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


