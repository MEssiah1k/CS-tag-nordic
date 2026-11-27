import json
import pathlib
import re
import subprocess
import time

import serial

ROOT = pathlib.Path("D:/cs-test-mode/logs")
ports = {}
records = []


def collect(seconds, predicate=None):
    buffers = {role: "" for role in ports}
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        for role, port in ports.items():
            buffers[role] += port.read(port.in_waiting).decode(errors="replace")
        if predicate and predicate(buffers):
            break
        time.sleep(0.02)
    return buffers


try:
    ports["initiator"] = serial.Serial("COM12", 115200, timeout=0)
    ports["reflector"] = serial.Serial("COM10", 115200, timeout=0)
    subprocess.run(
        [
            "C:/nrfutil/nrfutil.exe", "device", "reset",
            "--serial-number", "001057777779,001057733221",
        ],
        check=True,
    )
    boot = collect(12, lambda b: all("READY" in text for text in b.values()))
    for role, text in boot.items():
        (ROOT / f"sweep-boot-{role}.log").write_text(text, encoding="utf-8")
        print(role, text, flush=True)
    if not all("READY" in text for text in boot.values()):
        raise RuntimeError("Both boards must report READY before starting the sweep")
    for offset in range(4):
        for repeat in range(1, 4):
            ports["reflector"].write(f"run {offset}\r\n".encode())
            time.sleep(0.2)
            ports["initiator"].write(b"run 0\r\n")
            logs = collect(
                10,
                lambda b: all("SUMMARY" in text and "READY" in text
                              for text in b.values()),
            )
            record = {"offset_mhz": offset, "repeat": repeat, "boards": {}}
            for role, text in logs.items():
                path = ROOT / f"sweep-k{offset}-r{repeat}-{role}.log"
                path.write_text(text, encoding="utf-8")
                steps = [
                    {"index": int(i), "mode": int(m), "channel": int(c), "data_len": int(n)}
                    for i, m, c, n in re.findall(
                        r"STEP run=\d+ index=(\d+) mode=(\d+) channel=(\d+) freq_mhz=\d+ len=(\d+)", text
                    )
                ]
                result_lines = re.findall(r"(?m)^RESULT[^\r\n]+", text)
                summary_lines = re.findall(r"SUMMARY[^\r\n]+", text)
                record["boards"][role] = {
                    "results": result_lines, "summaries": summary_lines,
                    "steps": steps, "log": str(path),
                }
                print(f"k={offset} repeat={repeat} {role}: "
                      f"{result_lines} {summary_lines}", flush=True)
            sides = record["boards"]
            paired = list(zip(sides["initiator"]["steps"], sides["reflector"]["steps"]))
            record["execution_pass"] = (
                len(paired) == 23
                and all(
                    len(side["steps"]) == 23
                    and len(side["results"]) == 1
                    and "proc=0 sub=0 proc_abort=0 sub_abort=0" in side["results"][0]
                    and [s["mode"] for s in side["steps"]] == [0] * 3 + [2] * 20
                    and all(s["data_len"] > 0 for s in side["steps"])
                    for side in sides.values()
                )
                and all(
                    a["index"] == b["index"]
                    and b["channel"] - a["channel"] == (offset if a["index"] >= 6 else 0)
                    for a, b in paired
                )
            )
            print("execution_pass=", record["execution_pass"], flush=True)
            records.append(record)
            (ROOT / "sweep-results.json").write_text(
                json.dumps(records, indent=2), encoding="utf-8"
            )
            if not all("SUMMARY" in text and "READY" in text for text in logs.values()):
                raise RuntimeError("A board did not finish; inspect logs before continuing")
            time.sleep(0.2)
    if not all(record["execution_pass"] for record in records):
        raise RuntimeError("At least one hardware run failed step/status verification")
finally:
    for port in ports.values():
        port.close()
