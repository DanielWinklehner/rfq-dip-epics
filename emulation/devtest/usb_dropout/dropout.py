"""Helpers of the case usb_dropout: the bridges' control ports, the IOC's process, its log."""
import os
import socket
import time

import epics

IOC = os.environ["IOC_HOST"]
BUILD = os.environ["DEVTEST_BUILD"]
CTL = {"nt20-1": 7001, "nt20-2": 7002, "tic": 7034}     # ptybridge's control ports (ioc-pre.sh)
INVALID = 3


def bridge(name, cmd, timeout=10.0):
    """One command to the bridge of a device, its one line of answer."""
    with socket.create_connection((IOC, CTL[name]), timeout=timeout) as s:
        s.sendall((cmd + "\n").encode())
        return s.makefile().readline().strip()


def ioc():
    """The IOC process: {'pid', 'ticks', 'hz', 'fds'} (from /proc in its container)."""
    answer = bridge("tic", "ioc")
    assert answer.startswith("pid="), answer
    return {k: int(v) for k, v in (kv.split("=") for kv in answer.split())}


def cpu_over(seconds):
    """The IOC's CPU time over the next `seconds`, as a share of one core."""
    a = ioc()
    t0 = time.time()
    time.sleep(seconds)
    b = ioc()
    assert a["pid"] == b["pid"], "the IOC restarted"
    return (b["ticks"] - a["ticks"]) / a["hz"] / (time.time() - t0)


def log_lines():
    with open(os.path.join(BUILD, "ioc.log"), errors="replace") as f:
        return f.read().splitlines()


def read(name):
    """(value, severity, timestamp) of a PV, read now."""
    pv = epics.get_pv(name, form="time")
    value = pv.get(use_monitor=False, timeout=2.0)
    assert value is not None, "%s did not answer" % name
    return value, pv.severity, pv.timestamp


def put(name, value):
    return epics.caput(name, value, wait=True, timeout=5.0)


def wait_for(name, test, timeout):
    """Polls a PV until test(value, severity, timestamp); returns the time it took, or None."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        if test(*read(name)):
            return time.time() - t0
        time.sleep(0.2)
    return None


def restart_ioc():
    """Restart the IOC process (compose.yaml); the bridges stay, the pseudo-terminals too."""
    old = ioc()["pid"]
    with open(os.path.join(BUILD, "ioc-restart"), "a") as f:
        f.write("x")
    end = time.time() + 30
    while time.time() < end:           # the old process gone, the new one answering
        try:
            pid = ioc()["pid"]
        except AssertionError:
            pid = None
        if pid and pid != old and epics.caget("DEVTEST:heartbeat", timeout=1.0) is not None:
            time.sleep(2.0)
            return
        time.sleep(0.5)
    raise AssertionError("the IOC did not restart")
