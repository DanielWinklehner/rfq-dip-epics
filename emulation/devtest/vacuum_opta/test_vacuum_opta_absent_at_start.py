"""The IOC starts while the vacuum Opta is not there, and the board comes later.

The first half was seen on hardware on 2026-12-09 (STATUS, the lab session's entry of that day):
the rack IOC started while the board answered neither a ping nor a connect. Here the board is the
simulator with its fault down (the connection dropped, a connect refused); a board without power,
which answers nothing at all to a connect, cannot be made in a container network.

While the board is absent: every reading of it is INVALID (the identity and the check of the
channel list with status COMM, the readings behind the array with LINK, as on hardware), the check
of the channel list reads "not checked" and not "as expected", and nothing is sent. When the board
comes: the first valid array within asyn's wait between two connects (20 s) and a poll or two, each
request takes over its relay's state (first_contact.db) with no alarm, the check reads "as
expected", and no set has reached the board.

The order in which the foreline valve's records lose INVALID, by the IOC's time stamps (seen on
hardware the same morning: the position with the array, the relay's read-back 0.50 s later, the
agreement 0.99 s later): the read-back reads the valves' array through a Channel Access link
(solenoidbox.db) and so shows it one poll late; the request takes over at the read-back, started
through a Channel Access link as well, in another thread; the agreement is worked out after each
poll and needs the request, so it comes at the read-back's poll when the take-over has finished by
then (against the simulator: five runs of five) and one poll later when not (on the board: one
run). Until then it is INVALID, which is what it should be: the request is not known.

The times are written to build/absent_at_start.txt."""
import os
import time

import epics

from test_vacuum_opta import (AGREES, BUILD, DISAGREES, INVALID, MAP, MOVING, NO_ALARM, OPEN, V1,  # noqa: F401
                              ctl, read, restart_ioc, sets, travel, value, wait_for)
from test_vacuum_opta import put

COMM, LINK = 9, 14            # menuAlarmStat
RETRY = 20.0                  # s: asyn's wait after a failed connect (asynManager.c:48)
POLL = 0.5                    # s: VACOPTA:data's scan
NOT_CHECKED, AS_EXPECTED = 0, 1
ON = (V1 + ":set", "VALVE:s4:set", "TURBO1:start:set")
OFF = ("VALVE:s2:set", "TURBO2:start:set")


def alarm(name):
    """Value, severity and alarm status of a record, read now."""
    pv = epics.get_pv(name, form="time")
    v = pv.get(use_monitor=False, timeout=2.0)
    assert v is not None, "%s did not answer" % name
    return v, pv.severity, pv.status


def test_ioc_starts_without_the_board_and_takes_over_when_it_comes(ctl, travel):
    for req in ON:
        put(req, 1)
    wait_for(V1 + ":agree:get", lambda v, s: v == AGREES and value(V1 + ":position:get") == OPEN,
             timeout=travel[1] + 2)
    before = {c: ctl.get(c)["value"] for c in MAP if c[0] in "sr"}
    assert [before[c] for c in ("s1", "s4", "r1", "s2", "r2")] == [1, 1, 1, 0, 0]

    ctl.fault("down")
    ctl.stats(reset=True)
    restart_ioc()
    time.sleep(3.0)
    wait_for("DEVTEST:heartbeat", lambda v, s: v >= 1, timeout=60.0)
    time.sleep(6.0)               # started, PINI done, the array polled a few times

    # the board absent: what the lab session read on hardware, and the requests
    seen = {n: alarm(n) for n in ("VALVE:id", "VALVE:firmware", "VACOPTA:channels:check",
                                  "VACOPTA:data", "VACOPTA:expansion:get", V1 + ":get",
                                  V1 + ":closed:get", V1 + ":open:get", V1 + ":position:get",
                                  V1 + ":agree:get") + ON + OFF}
    text = "\n".join("%-26s %r" % item for item in seen.items())
    for n in ("VALVE:id", "VALVE:firmware", "VACOPTA:channels:check"):
        assert seen[n][1:] == (INVALID, COMM), text
    assert seen["VACOPTA:channels:check"][0] == NOT_CHECKED, text
    assert epics.caget("VACOPTA:channels:check", as_string=True, timeout=2.0) == "not checked"
    for n, v in (("VACOPTA:expansion:get", 0), (V1 + ":get", 0), (V1 + ":closed:get", 0),
                 (V1 + ":open:get", 0), (V1 + ":position:get", MOVING), (V1 + ":agree:get", DISAGREES)):
        assert seen[n] == (v, INVALID, LINK), text
    for req in ON + OFF:          # not taken over yet: nothing has been read
        assert seen[req][0] == 0, text
    assert sets(ctl) == 0

    # the board comes
    first = {}                    # record -> the IOC's time stamp of its first update with no alarm
    watched = ("VACOPTA:data", V1 + ":position:get", V1 + ":get", V1 + ":set", V1 + ":agree:get")

    def note(pvname=None, severity=None, timestamp=None, **kw):
        if severity == NO_ALARM:
            first.setdefault(pvname, timestamp)

    pvs = [epics.PV(n, form="time", auto_monitor=True, callback=note) for n in watched]
    assert all(pv.wait_for_connection(2.0) for pv in pvs)
    time.sleep(0.5)
    assert first == {}, first
    ctl.stats(reset=True)
    ctl.clear()
    t_back = time.time()
    wait_for("VACOPTA:data", lambda v, s: s == NO_ALARM, timeout=RETRY + 3 * POLL + 1.0)
    back = time.time() - t_back
    for req in ON:
        wait_for(req, lambda v, s: v == 1 and s == NO_ALARM, timeout=5.0)      # taken over
        assert epics.caget(req + ".SIMM", as_string=True, timeout=2.0) == "NO"
    for req in OFF:
        wait_for(req, lambda v, s: v == 0 and s == NO_ALARM, timeout=5.0)
    wait_for(V1 + ":agree:get", lambda v, s: v == AGREES and s == NO_ALARM)
    # the identity and the check are read every 10 s
    wait_for("VACOPTA:channels:check", lambda v, s: (v, s) == (AS_EXPECTED, NO_ALARM), timeout=12.0)
    wait_for("VALVE:id", lambda v, s: (v, s) == ("VacuumOpta", NO_ALARM), timeout=12.0)
    time.sleep(2.0)
    for pv in pvs:
        pv.clear_callbacks()
        pv.disconnect()
    assert sets(ctl) == 0, "a set reached the board that no client wrote: %s" % ctl.stats()["heads"]
    assert {c: ctl.get(c)["value"] for c in before} == before
    # the order of the first valid values, after the array's (the IOC's time stamps)
    assert set(first) == set(watched), first
    after = {n: first[n] - first["VACOPTA:data"] for n in watched}
    order = "\n".join("%-26s %+.3f s" % (n, after[n]) for n in watched)
    assert 0 <= after[V1 + ":position:get"] < 0.1, order               # with the array
    assert after[V1 + ":position:get"] <= after[V1 + ":get"] <= POLL + 0.1, order
    assert after[V1 + ":get"] <= after[V1 + ":set"] <= after[V1 + ":agree:get"], order
    assert after[V1 + ":agree:get"] <= 2 * POLL + 0.1, order           # two polls at most
    with open(os.path.join(BUILD, "absent_at_start.txt"), "w") as f:
        f.write("first valid VACOPTA:data %.2f s after the board's return\n\nfirst value with no "
                "alarm, after the array's:\n%s\n\nwhile absent (value, severity, status):\n%s\n"
                % (back, order, text))
    print("first valid VACOPTA:data %.2f s after the board's return\n%s" % (back, order))
