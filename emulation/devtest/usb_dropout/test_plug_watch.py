"""T43: EPICS/ioc/host/plug-watch.sh, the plug test's readings on the IOC's computer in one command.

The script runs by dash in the IOC's container (the image's sh is dash, as on the rack server),
started by the TIC's bridge ("run", ptybridge.c) with the signals of a program started from a
terminal, and stopped with INT as Ctrl-C stops it. It watches the case's names under /dev/mist2:
TURBO2's device goes away for 3 s and comes back (of the other tests only the last,
test_silence_is_quiet_and_100_closings_cost_nothing, uses TURBO2, minutes later, when it has
long been read again), the TIC's stays, nt20-absent
is never there. The times it prints are compared with the times the bridge acted; both are read
from the same clock (the containers share the kernel's).

These tests run before those of test_usb_dropout.py (pytest takes the files by name).
"""
import datetime
import os
import re
import shutil
import socket
import time

import pytest

from dropout import BUILD, CTL, IOC, bridge, ioc

SCRIPT = "/repo/EPICS/ioc/host/plug-watch.sh"
IN_IOC = "/case/build/plug-watch.sh"        # the case directory, as the IOC's container sees it
EVERY = 4                                   # the CPU interval in the test, in place of 30 s


@pytest.fixture(autouse=True)
def nothing_left_running():
    """A test that failed while the script ran: end it, so that the next can start one."""
    yield
    if bridge("tic", "wait") == "running":
        bridge("tic", "kill 9")
        while bridge("tic", "wait") == "running":
            time.sleep(0.1)


def run(args):
    """Start the script by dash in the IOC's container."""
    shutil.copy(SCRIPT, os.path.join(BUILD, "plug-watch.sh"))
    answer = bridge("tic", "run dash %s %s" % (IN_IOC, args))
    assert answer.startswith("ok run "), answer


def output():
    with socket.create_connection((IOC, CTL["tic"]), timeout=10) as s:
        s.sendall(b"output\n")
        lines = []
        for line in s.makefile(errors="replace"):
            line = line.rstrip("\n")
            if line == ".":
                return lines
            lines.append(line)
    raise AssertionError("no end of the output")


def finish(sig=None, timeout=5.0):
    """INT (2) as Ctrl-C sends it, or nothing; then wait for the end: (how it ended, output)."""
    if sig is not None:
        assert bridge("tic", "kill %d" % sig) == "ok kill"
    end = time.time() + timeout
    while time.time() < end:
        state = bridge("tic", "wait")
        if state != "running":
            return state, output()
        time.sleep(0.1)
    bridge("tic", "kill 9")
    raise AssertionError("the script did not end within %.0f s: %s" % (timeout, output()))


def wait_output(text, timeout=5.0, count=1):
    """Wait until `count` lines of the output hold `text`."""
    end = time.time() + timeout
    while time.time() < end:
        out = output()
        if sum(text in line for line in out) >= count:
            return out
        time.sleep(0.1)
    raise AssertionError("%r not printed: %s" % (text, output()))


def summary(out):
    starts = [i for i, l in enumerate(out) if l.startswith("=== plug-watch summary")]
    assert len(starts) == 1, out
    part = out[starts[0]:]
    assert part[-1] == "=== end of the summary ===", out
    return part


def utc(text):
    return datetime.datetime.strptime(text, "%Y-%m-%d %H:%M:%S.%f").replace(
        tzinfo=datetime.timezone.utc).timestamp()


def node(name):
    state = bridge(name, "state").split()
    assert state[0] == "present", state
    return state[1]


def test_watch_a_device_away_and_back():
    """The whole run: a name away and back, one there throughout, one never there; INT; the
    summary checked against what the bridge did and what /proc shows."""
    before = ioc()
    node0, tic_node = node("nt20-2"), node("tic")
    run("-t %d /dev/mist2/nt20-2 /dev/mist2/tic_station /dev/mist2/nt20-absent" % EVERY)
    wait_output("CPU ticks in %d s" % EVERY, EVERY + 3)      # one interval, every name there
    t_away = time.time()
    assert bridge("nt20-2", "away") == "ok away"
    t_away = (t_away + time.time()) / 2
    time.sleep(3.0)
    t_back = time.time()
    answer = bridge("nt20-2", "back")
    t_back = (t_back + time.time()) / 2
    assert answer.startswith("ok back /dev/pts/")
    node1 = answer.split()[2]
    assert node1 != node0
    wait_output("(a name away)", 2 * EVERY + 3)
    wait_output("(every name there)", 2 * EVERY + 3, count=2)   # after the one with it away
    after_fds = ioc()["fds"]
    ended, out = finish(2)
    print("\n" + "\n".join(out))
    assert ended == "exit 0"
    part = summary(out)
    assert len(part) <= 25

    went = [l for l in out if "/dev/mist2/nt20-2 went away" in l]
    back = [l for l in out if "/dev/mist2/nt20-2 back on " + node1 in l]
    assert len(went) == 1 and len(back) == 1, out
    line = [l for l in part if l.startswith("/dev/mist2/nt20-2:")]
    assert line == ["/dev/mist2/nt20-2: %s at the start; away and back 1 time(s)" % node0], part
    ep = part[part.index(line[0]) + 1]
    m = re.match(r"  went (\S+ \S+), back (\S+ \S+) \(away ([\d.]+) s\), then (\S+)$", ep)
    assert m, ep
    print("bridge: away %.3f, back %.3f; script: went %+.3f s, back %+.3f s of those"
          % (t_away, t_back, utc(m.group(1)) - t_away, utc(m.group(2)) - t_back))
    assert abs(utc(m.group(1)) - t_away) < 1.0
    assert abs(utc(m.group(2)) - t_back) < 1.0
    assert abs(float(m.group(3)) - (t_back - t_away)) < 1.0
    assert m.group(4) == node1

    assert "/dev/mist2/tic_station: on %s at the start, never went away" % tic_node in part
    assert "/dev/mist2/nt20-absent: absent at the start, never came" in part
    assert "IOC process: %d at the start and at the end (not restarted)" % before["pid"] in part
    assert "IOC descriptors: %d at the start, %d at the end" % (before["fds"], after_fds) in part
    there = [l for l in part if "every name there:" in l]
    away = [l for l in part if "a name away in the interval:" in l]
    assert len(there) == 1 and re.search(r": [1-9]\d* interval\(s\), min \d+, mean", there[0]), part
    assert len(away) == 1 and re.search(r": [1-9]\d* interval\(s\), min \d+, mean", away[0]), part


def test_no_name_is_a_usage_line():
    run("")
    ended, out = finish()
    assert ended == "exit 2"
    assert len(out) == 1 and out[0].startswith("usage: plug-watch.sh"), out


def test_no_such_process():
    """A process number that is not there: said, and the watch goes on without its numbers."""
    run("-p 999999 /dev/mist2/tic_station")
    wait_output("tic_station on ", 3)
    ended, out = finish(15)                                   # TERM
    assert ended == "exit 0"
    assert any("IOC process: process 999999 not found; going on without its numbers" in l
               for l in out), out
    part = summary(out)
    assert any(l.startswith("IOC process: none at the start (process 999999 not found)")
               for l in part), part
    assert "IOC descriptors: no process at the start, no process at the end" in part
