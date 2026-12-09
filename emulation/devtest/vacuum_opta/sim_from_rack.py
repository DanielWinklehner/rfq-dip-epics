"""Start the vacuum Opta's simulator and both NT 20 exactly as the emulation configures them
(emulation/sim/config/rack.yaml), so that this case tests the emulation's configuration. Only the
pumps' ramp times are shortened, so that a run-up is seen within seconds, and the board's firmware
string has the form the sketch reports (__DATE__ with its two spaces before a one-digit day, and a
word after it), so that the identity's parsing meets spaces."""
import os
import sys

import yaml

RACK = "/repo/emulation/sim/config/rack.yaml"
OUT = "/tmp/vacuum_opta_case.yaml"
NAMES = ("vacuum_opta", "nt20_1", "nt20_2", "mat_opt")   # mat_opt: test_interlock.py (T37)
FAST = {"ramp_up_s": 4.0, "run_down_s": 4.0, "brake_s": 2.0}
FIRMWARE = "Dec  8 2026 tcp"     # test_vacuum_opta.py checks VALVE:firmware against it

with open(RACK) as f:
    entries = [e for e in yaml.safe_load(f) if e["name"] in NAMES]
assert sorted(e["name"] for e in entries) == sorted(NAMES), entries
for e in entries:
    if e["type"] == "nt20_monitor":
        e["options"] = dict(e["options"], **FAST)
    if e["name"] == "vacuum_opta":
        e["options"] = dict(e["options"], firmware=FIRMWARE)
with open(OUT, "w") as f:
    yaml.safe_dump(entries, f, sort_keys=False)
os.execvp(sys.executable, [sys.executable, "-m", "mist2sim", "--config", OUT])
