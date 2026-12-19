"""The interlock on the vacuum Opta (T37): the contact of IBA's interlock system on the Opta's own
input I8 (channel i8, the array's place 19), read by interlock_input.db as INTLK:good:get and
interlock_open, after each poll of the board. With the ion source's AU supply (mat_opt), whose
permit is interlock_open, as in the rack IOC.

The contact closed (good), open, the board silent, the expansion lost (the input is on the Opta
itself: it stays valid), openings of more than one poll, of one poll and of less (no hold time:
the IOC reads the level of the moment every 0.5 s), and the IOC started without the board with
the board coming later with the contact closed (interlock_open valid and 0, nothing sent to the
board, the supply not switched on by it).

The numbers are written to build/interlock.txt."""
import os
import random
import time

import epics
import pytest

from mist2sim.control import ControlClient
from test_vacuum_opta import (BUILD, INVALID, MAJOR, NO_ALARM, SIM, V1, Recorder,  # noqa: F401
                              ctl, read, restart_ioc, sets, value, wait_for)
from test_vacuum_opta import put

INPUT = "i8"                       # the Opta's own I8 (st.cmd: INPUT=19)
GOOD = "INTLK:good:get"
PERMIT = "interlock_open"
NOT_GOOD_WORD, GOOD_WORD = "not good", "good"
SUPPLY = "AU-20P15-1"
MAT = 6008                         # control port of mat_opt (config/rack.yaml + 1000)
POLL = 0.5                         # s: VACOPTA:data's scan
RETRY = 20.0                       # s: asyn's wait after a failed connect (T36)
GRACE_LIMIT = 30.0                 # s: the supply's first contact (probe every 1 s), then GRACE 5 s
SWITCH_LIMIT = 3.0                 # s: permit -> output off (CP links, the switching protocol)
LONGER = POLL + 0.1                # s: an opening longer than one poll, always seen
SHORT = (POLL, POLL / 2, 0.1)      # s: one poll and less: can go unseen


def note(text):
    with open(os.path.join(BUILD, "interlock.txt"), "a") as f:
        f.write(text.rstrip() + "\n")
    print(text)


def words(name):
    return epics.caget(name, as_string=True, use_monitor=False, timeout=2.0)


def good():
    return read(GOOD) == (1, NO_ALARM) and read(PERMIT) == (0, NO_ALARM)


def output():
    with ControlClient(SIM, MAT) as c:
        return c.get("1.output")["value"]


def gate_enabled():
    wait_for(SUPPLY + ":OutputIntlk.DISA", lambda v, s: v == 0, timeout=GRACE_LIMIT)


@pytest.fixture
def supply():
    """The ion source's supply switched on (its limit set first); off again afterwards."""
    gate_enabled()
    assert epics.caput(SUPPLY + ":current:limit", 1.0, wait=True, timeout=5.0) == 1
    put(SUPPLY + ":SetToggleOutput", 1)
    end = time.time() + SWITCH_LIMIT + 2
    while output() != 1.0:
        assert time.time() < end, "the supply did not switch on"
        time.sleep(0.1)
    yield
    put(SUPPLY + ":SetToggleOutput", 0)
    end = time.time() + 10
    while output() != 0.0 and time.time() < end:
        time.sleep(0.1)


def output_off_within(seconds):
    end = time.time() + seconds
    while output() != 0.0:
        assert time.time() < end, "the supply's output still on after %g s" % seconds
        time.sleep(0.05)


# --- the cases --------------------------------------------------------------------------------------

def test_good_at_rest(ctl):
    """The contact closed (the simulator's i8 at 1, rack.yaml): good, interlock_open 0, no alarm."""
    assert ctl.get(INPUT)["value"] == 1
    assert good(), (read(GOOD), read(PERMIT))
    assert words(GOOD) == GOOD_WORD
    assert value("VACOPTA:data")[19] == 1


def test_open_switches_the_supply_off_and_latches(ctl, supply):
    t0 = time.time()
    ctl.force(INPUT, 0)
    wait_for(GOOD, lambda v, s: (v, s) == (0, MAJOR))
    assert words(GOOD) == NOT_GOOD_WORD
    wait_for(PERMIT, lambda v, s: (v, s) == (1, MAJOR))
    output_off_within(SWITCH_LIMIT)
    off = time.time() - t0
    wait_for(SUPPLY + ":SetToggleOutput", lambda v, s: v == 0)     # the request cleared (latch)
    ctl.release(INPUT)
    wait_for(PERMIT, lambda v, s: (v, s) == (0, NO_ALARM))
    assert read(GOOD) == (1, NO_ALARM)
    time.sleep(3.0)                                              # the gate scans every 1 s
    assert output() == 0.0 and value(SUPPLY + ":SetToggleOutput") == 0
    note("opening: the supply's output off %.2f s after the input went to 0" % off)


def test_board_silent(ctl, supply):
    """Not read: both INVALID (MS), the supply off; back: valid, the supply stays off."""
    ctl.fault("silent")
    t0 = time.time()
    for n in (GOOD, PERMIT):
        wait_for(n, lambda v, s: s == INVALID, timeout=4.0)
    invalid = time.time() - t0
    output_off_within(SWITCH_LIMIT + 1)
    ctl.clear("silent")
    wait_for(PERMIT, lambda v, s: (v, s) == (0, NO_ALARM), timeout=4.0)
    assert read(GOOD) == (1, NO_ALARM)
    time.sleep(3.0)
    assert output() == 0.0 and value(SUPPLY + ":SetToggleOutput") == 0
    note("board silent: interlock_open INVALID after %.1f s" % invalid)


def test_expansion_lost_leaves_the_input_valid(ctl):
    """The input is on the Opta itself: the expansion's state plays no part."""
    seen = [Recorder(n) for n in (GOOD, PERMIT)]
    ctl.force("e1", 0)
    wait_for(V1 + ":get", lambda v, s: s == INVALID)
    time.sleep(2 * POLL + 0.2)
    assert good(), (read(GOOD), read(PERMIT))
    ctl.release("e1")
    wait_for("VACOPTA:expansion:get", lambda v, s: (v, s) == (1, NO_ALARM))
    for r in seen:
        events = r.stop()
        assert all(s == NO_ALARM for _, s in events), events


def openings(ctl, length, count, rec):
    """Open the contact `count` times for `length` seconds, each at another phase against the poll;
    how many the IOC saw (interlock_open posted 1)."""
    seen = 0
    for _ in range(count):
        time.sleep(random.uniform(0, POLL))
        before = len(rec.seen)
        ctl.set(INPUT, 0)
        t0 = time.monotonic()
        while time.monotonic() - t0 < length:
            time.sleep(0.005)
        ctl.release(INPUT)
        time.sleep(POLL + 0.3)                       # the next poll reads it closed again
        if any(v == 1 for v, _ in rec.seen[before:]):
            seen += 1
            wait_for(PERMIT, lambda v, s: v == 0)
    return seen


def test_openings_of_more_than_one_poll_one_poll_and_less(ctl):
    """No hold time (E7): an opening longer than a poll is always seen; one of a poll or less can
    go unseen. The poll's period is measured from the array's time stamps meanwhile."""
    stamps = []
    data = epics.PV("VACOPTA:data", form="time", auto_monitor=True,
                    callback=lambda timestamp=None, **kw: stamps.append(timestamp))
    assert data.wait_for_connection(2.0)
    rec = Recorder(PERMIT)
    random.seed(37)
    try:
        results = {LONGER: (openings(ctl, LONGER, 20, rec), 20)}
        for length in SHORT:
            results[length] = (openings(ctl, length, 20, rec), 20)
    finally:
        rec.stop()
        data.clear_callbacks()
        data.disconnect()
    periods = [b - a for a, b in zip(stamps, stamps[1:])]
    longest = max(periods)
    lines = ["openings (length: seen by the IOC / made):"]
    lines += ["  %.2f s: %d / %d" % (length, s, n) for length, (s, n) in results.items()]
    lines.append("poll periods of VACOPTA:data meanwhile: %d, %.3f to %.3f s (mean %.3f s)" % (
        len(periods), min(periods), longest, sum(periods) / len(periods)))
    lines.append("margin of the %.2f s opening over the longest period: %.3f s" % (LONGER, LONGER - longest))
    note("\n".join(lines))
    assert results[LONGER][0] == results[LONGER][1], results
    assert longest < LONGER, periods
    assert results[0.1][0] < results[0.1][1], "every 0.1 s opening seen: %s" % results


@pytest.fixture
def board_back(ctl):
    """Whatever the test did: the board answers again before the next test (asyn tries a refused
    connect every 20 s)."""
    yield
    ctl.clear()
    wait_for("VACOPTA:data", lambda v, s: s == NO_ALARM, timeout=RETRY + 3 * POLL + 1.0)


def test_ioc_started_without_the_board(ctl, supply, board_back):
    """The IOC starts while the board refuses a connect, with the supply on: the permit is INVALID
    and the supply goes off at its first contact's end. The board comes with the contact closed:
    interlock_open 0 without alarm, nothing sent to the board, the supply not switched on by it."""
    ctl.fault("down")
    ctl.stats(reset=True)
    t0 = time.time()
    restart_ioc()
    time.sleep(3.0)
    wait_for("DEVTEST:heartbeat", lambda v, s: v >= 1, timeout=60.0)
    for n in (GOOD, PERMIT):                          # reconnected (Channel Access) and INVALID
        wait_for(n, lambda v, s: s == INVALID, timeout=10.0)
    output_off_within(GRACE_LIMIT)                    # the gate, after the first contact and GRACE
    off = time.time() - t0
    wait_for(SUPPLY + ":SetToggleOutput", lambda v, s: v == 0)
    assert read(PERMIT)[1] == INVALID
    request = Recorder(SUPPLY + ":SetToggleOutput")
    ctl.stats(reset=True)
    ctl.clear()
    t1 = time.time()
    wait_for(PERMIT, lambda v, s: (v, s) == (0, NO_ALARM), timeout=RETRY + 3 * POLL + 1.0)
    back = time.time() - t1
    assert read(GOOD) == (1, NO_ALARM) and words(GOOD) == GOOD_WORD
    time.sleep(4.0)                                   # the gate scans every 1 s
    assert output() == 0.0
    assert all(v == 0 for v, _ in request.stop())
    assert sets(ctl) == 0, "a set reached the board that no client wrote: %s" % ctl.stats()["heads"]
    note("IOC started without the board: the supply's output off %.1f s after the IOC's restart; "
         "interlock_open 0 without alarm %.1f s after the board came" % (off, back))
    wait_for(V1 + ":position:get", lambda v, s: s == NO_ALARM, timeout=5.0)
