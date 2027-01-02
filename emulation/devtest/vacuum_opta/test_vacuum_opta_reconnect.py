"""The vacuum Opta's link over TCP (T36): how long the IOC is without valid readings of the board,
with asyn's option disconnectOnReadTimeout (as in ports.real.cmd and ports.sim.cmd) and without it,
and that nothing is sent by itself after the link comes back.

Four cases, each made by the simulator's control port:
  silent  the board takes input and answers nothing for 3 s (fault silent), then answers again
  close   the board closes the connection and takes a new one at once (fault close, cleared at once)
  down5   the board is gone for 5 s: the connection dropped, a connect refused (fault down), back
  down30  the same for 30 s
For each: the time from the board's return (the fault cleared) to the first valid VACOPTA:data
(severity below INVALID), the time without valid data in all (from the last valid one before the
fault), the connections the board took from the fault on (the simulator's log). Written to build/reconnect.txt, one line per case and option.

Before each case a valve and turbopump 1 are requested on; during down5 and down30 the board also
restarts (fault trip: its relays released). Afterwards the requests still hold what was asked,
the read-backs show what the board has, and no set reached the board that no client wrote.

"with" is the IOC as ioc.cmd sets it up (the option on, as in the port files); the run without
it appends a line that switches it off to build/ioc.cmd (the IOC's copy of ioc.cmd) and restarts
the IOC; the module takes the line out again at the end. A board that is switched off (no answer at
all to a connect, no reset) cannot be made in a container network: not a case here."""
import os
import re
import time
from datetime import datetime

import epics
import pytest

from test_vacuum_opta import (BUILD, INVALID, NO_ALARM, V1, ctl, put, read, restart_ioc,  # noqa: F401
                              sets, value, wait_for)

# Appended to the IOC's copy of ioc.cmd for the run without the option: the last setting wins.
OFF = 'asynSetOption("VACOPTA",0,"disconnectOnReadTimeout","N")  # test_vacuum_opta_reconnect.py\n'
CASES = {"silent": ("silent", 3.0, False), "close": ("close", 0.0, False),
         "down5": ("down", 5.0, True), "down30": ("down", 30.0, True)}
RETRY = 20.0          # s: asyn's wait after a failed connect (asynManager.c:48, the firmware's README)
POLL = 0.5            # s: VACOPTA:data's scan
SIM_LOG = os.path.join(BUILD, "sim.log")
CONNECT = re.compile(r"^(\S+ \S+) mist2sim\.vacuum_opta INFO client \(.*\) connected")
REQUESTS = ("VALVE:s2:set", "TURBO1:start:set")
READBACKS = ("VALVE:s2:get", "TURBO1:start:get")
RESULTS = {}


def connects():
    """Times (s since the epoch) of the board's accepted connections, from the simulator's log."""
    out = []
    with open(SIM_LOG) as f:
        for line in f:
            m = CONNECT.match(line)
            if m:
                out.append(datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S,%f").timestamp())
    return out


def option_off():
    with open(os.path.join(BUILD, "ioc.cmd")) as f:
        return f.read().endswith(OFF)


def set_option(on):
    """The IOC as ioc.cmd sets it up (on), or with the option switched off by a last line of its
    copy of ioc.cmd (off); the IOC restarted."""
    path = os.path.join(BUILD, "ioc.cmd")
    with open(path) as f:
        text = f.read()
    text = text[:-len(OFF)] if text.endswith(OFF) else text
    text = text if text.endswith("\n") else text + "\n"
    with open(path, "w") as f:
        f.write(text if on else text + OFF)
    restart_ioc()
    time.sleep(3.0)
    wait_for("DEVTEST:heartbeat", lambda v, s: v >= 1, timeout=60.0)
    wait_for("VACOPTA:data", lambda v, s: s == NO_ALARM, timeout=10.0)


@pytest.fixture(scope="module", autouse=True)
def report():
    yield
    set_option(True)
    with open(os.path.join(BUILD, "reconnect.txt"), "w") as f:
        f.write("option  case    back_s  without_s  connections  read-backs\n")
        for (option, case), r in sorted(RESULTS.items()):
            f.write("%-7s %-7s %6.2f  %9.2f  %11d  %s\n" % (option, case, r["back"], r["gap"],
                                                            r["connects"], r["readbacks"]))


def measure(ctl, mode, seconds, trip):
    """One case: the fault for `seconds`, then cleared. Returns back, gap, connects, read-backs."""
    for req in REQUESTS:
        put(req, 1)
    for rb in READBACKS:
        wait_for(rb, lambda v, s: v == 1 and s == NO_ALARM)
    seen = []
    pv = epics.PV("VACOPTA:data", form="time", auto_monitor=True,
                  callback=lambda severity=None, timestamp=None, **kw: seen.append((time.time(), severity)))
    assert pv.wait_for_connection(2.0)
    time.sleep(1.0)
    n_conn = len(connects())
    ctl.stats(reset=True)
    t_fault = time.time()
    ctl.fault(mode)
    if trip:
        ctl.fault("trip")
    time.sleep(seconds)
    ctl.clear()
    t_back = time.time()
    end = t_back + RETRY + 10.0
    while time.time() < end and not any(t > t_back and s != INVALID for t, s in seen):
        time.sleep(0.05)
    time.sleep(2.0)
    pv.clear_callbacks()
    pv.disconnect()
    first = next((t for t, s in seen if t > t_back and s != INVALID), None)
    assert first is not None, "no valid VACOPTA:data within %g s of the board's return" % (RETRY + 10)
    last_valid = max((t for t, s in seen if t <= t_fault and s != INVALID), default=t_fault)
    new = [t for t in connects()[n_conn:]]
    readbacks = [value(rb) for rb in READBACKS]
    # E5: the requests keep what was asked, the read-backs show the board, nothing was sent
    for req in REQUESTS:
        assert read(req)[0] == 1, "%s lost its value: %r" % (req, read(req))
    assert sets(ctl) == 0, "a set reached the board that no client wrote: %s" % ctl.stats()["heads"]
    want = [0, 0] if trip else [1, 1]
    for rb, w in zip(READBACKS, want):
        wait_for(rb, lambda v, s: v == w and s == NO_ALARM)
    assert [ctl.get(c)["value"] for c in ("s2", "r1")] == want
    for req in REQUESTS:
        put(req, 0)
    return dict(back=first - t_back, gap=first - last_valid, connects=len(new),
                after_back=[round(t - t_back, 2) for t in new], readbacks=readbacks)


@pytest.mark.parametrize("case", list(CASES))
@pytest.mark.parametrize("option", ["with", "without"])      # the slower one: one IOC restart
def test_link_comes_back(ctl, option, case):
    mode, seconds, trip = CASES[case]
    if (option == "without") != option_off():
        set_option(option == "with")
    r = RESULTS[(option, case)] = measure(ctl, mode, seconds, trip)
    print("%s the option, %s: back after %.2f s, %.2f s without valid data, %d connections %s"
          % (option, case, r["back"], r["gap"], r["connects"], r["after_back"]))
    if mode == "down":
        # the connect is refused while the board is gone: asyn tries again RETRY s after its last
        # failed connect, so the board's return is seen within RETRY s and a poll or two
        assert r["back"] <= RETRY + 3 * POLL + 1.0, r
        assert r["connects"] == 1, r
    else:
        assert r["back"] <= 3.0, r
    if case == "silent":
        # the option's property: a read that runs into its timeout closes the connection and asyn
        # connects again at once (again at each timeout while the board stays silent); without
        # it the connection is kept
        assert (r["connects"] >= 1) if option == "with" else (r["connects"] == 0), r
    if case == "close":
        assert r["connects"] >= 1, r
