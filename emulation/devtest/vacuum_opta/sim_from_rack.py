"""Start the vacuum Opta's simulator and both NT 20 exactly as the emulation configures them
(emulation/sim/config/rack.yaml), so that this case tests the emulation's configuration. Only the
pumps' ramp times are shortened, so that a run-up is seen within seconds."""
import os
import sys

import yaml

RACK = "/repo/emulation/sim/config/rack.yaml"
OUT = "/tmp/vacuum_opta_case.yaml"
NAMES = ("vacuum_opta", "nt20_1", "nt20_2")
FAST = {"ramp_up_s": 4.0, "run_down_s": 4.0, "brake_s": 2.0}

with open(RACK) as f:
    entries = [e for e in yaml.safe_load(f) if e["name"] in NAMES]
assert sorted(e["name"] for e in entries) == sorted(NAMES), entries
for e in entries:
    if e["type"] == "nt20_monitor":
        e["options"] = dict(e["options"], **FAST)
with open(OUT, "w") as f:
    yaml.safe_dump(entries, f, sort_keys=False)
os.execvp(sys.executable, [sys.executable, "-m", "mist2sim", "--config", OUT])
