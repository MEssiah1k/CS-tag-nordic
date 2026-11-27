"""Regenerate decoded JSON/CSV and distance fit from a saved case's UART logs."""
import argparse
from pathlib import Path
from cs_data import decode_capture
from experiment import export_case

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("case", type=Path)
args = parser.parse_args()
texts = {role: (args.case / f"{role}.log").read_text(encoding="utf-8")
         for role in ("initiator", "reflector")}
capture, _ = decode_capture(texts["reflector"])
config = capture["config"]
result, _ = export_case(args.case, texts, config["offset"], config["channels"], config["prefix"])
print(result)
if not result["execution_pass"]:
    raise SystemExit(1)
