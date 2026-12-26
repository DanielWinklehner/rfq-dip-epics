"""E3 of T41: the IOC after a device went away and came back, measured, nothing asserted.

    emulation/devtest/run.sh emulation/devtest/usb_dropout measure_dropout.py -s

Not collected by a plain run of the case (its name does not start with test_). For each device
(the TIC, which the IOC asks every second; the NT 20 no. 1, which it only listens to) and each
time away (5 s, 60 s): the IOC's CPU share over 30 s with the device there, and over the time
away (30 s of the 60, all 5 of the 5); its log lines while the device was away and after it came
back, until the first valid reading or 150 s; the seconds from the return to the first valid
reading (a reading with a timestamp after the return and no alarm), or "never" within 150 s;
the IOC's open descriptors before and after. One line per case in build/e3.txt. The IOC is
restarted after a case whose device did not come back, so that the next case starts clean.
"""
import os
import time

import pytest

from dropout import BUILD, bridge, cpu_over, ioc, log_lines, read, restart_ioc, wait_for

WAIT = 150.0
DEVICES = {   # bridge, the PV of a valid reading
    "tic": ("tic", "TIC:gauge1:getpressure"),
    "nt20": ("nt20-1", "TURBO1:nt20:CRC:get"),
}


def valid_after(t):
    return lambda v, s, ts: s == 0 and ts > t


@pytest.mark.parametrize("away", [5, 60])
@pytest.mark.parametrize("device", ["tic", "nt20"])
def test_measure(device, away):
    name, pv = DEVICES[device]
    assert bridge(name, "state").startswith("present")
    assert wait_for(pv, lambda v, s, ts: s == 0, 20) is not None, "%s not valid at the start" % pv
    fds0 = ioc()["fds"]
    cpu_there = cpu_over(30)
    if device == "nt20":         # between two records, as the most of the time is
        assert wait_for("TURBO1:age:get", lambda v, s, ts: v <= 1, 15) is not None
        time.sleep(1.5)
    n0 = len(log_lines())
    assert bridge(name, "away") == "ok away"
    t_away = time.time()
    cpu_away = cpu_over(min(away, 30))
    time.sleep(max(0.0, t_away + away - time.time()))
    n1 = len(log_lines())
    answer = bridge(name, "back")
    t_back = time.time()
    took = wait_for(pv, valid_after(t_back), WAIT)
    n2 = len(log_lines())
    fds1 = ioc()["fds"]
    row = ("%-5s away %3d s: back after %s; log lines away %d, after %d; CPU there %.4f, away "
           "%.4f of a core; fds %d -> %d; %s" % (
               device, away, "never (%d s)" % WAIT if took is None else "%.1f s" % took,
               n1 - n0, n2 - n1, cpu_there, cpu_away, fds0, fds1, answer))
    print("\nE3 " + row)
    print("   log while away:\n      " + "\n      ".join(log_lines()[n0:n1][:20]))
    print("   log after:\n      " + "\n      ".join(log_lines()[n1:n2][:20]))
    with open(os.path.join(BUILD, "e3.txt"), "a") as f:
        f.write(row + "\n")
    if took is None:
        restart_ioc()
