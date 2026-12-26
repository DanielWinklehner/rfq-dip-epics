"""The vacuum Opta (T34): one Arduino Opta Lite with the relay expansion D1608E, 37 libcom1
channels, on the rack IOC's own lines (ioc.cmd = st.cmd) and the emulation's simulators
(sim_from_rack.py = config/rack.yaml).

The valves (VALVE:*) and the turbopumps (TURBO1:*, TURBO2:*) through their PVs, the foreline
valve's position switches in each of their four states, the disagreement after the travel time and
not before, the expansion lost (e1 0), a refused set, the board silent, the board restarted (relays
released: the requests show it, nothing is sent by itself), the IOC restarted (nothing sent), and
the line's load with one poll and with two."""
import os
import re
import time

import epics
import pytest

from mist2sim.control import ControlClient

SIM = os.environ["SIM_HOST"]
BUILD = os.environ["DEVTEST_BUILD"]
OPTA, NT20 = 6036, {1: 6032, 2: 6033}          # control ports (config/rack.yaml + 1000)
NO_ALARM, MINOR, MAJOR, INVALID = 0, 1, 2, 3
CLOSED, OPEN, MOVING, FAULT = range(4)          # VALVE:s1:position:get
AGREES, TRAVELLING, DISAGREES = range(3)        # VALVE:s1:agree:get
STOPPED, ACCELERATING, NORMAL = range(3)        # TURBO<n>:state:get
MAP = (["s%d" % n for n in range(1, 9)] + ["r%d" % n for n in range(1, 5)] +
       ["i%d" % n for n in range(1, 9)] + ["x%d" % n for n in range(1, 9)] +
       ["y%d" % n for n in range(1, 9)] + ["e1"])
VALVES = ["VALVE:s%d" % n for n in range(1, 9)]
V1 = "VALVE:s1"
SWITCH_PVS = [V1 + ":closed:get", V1 + ":open:get", V1 + ":position:get", V1 + ":agree:get"]
POLL_LIMIT = 3.0       # s: the array is polled every 0.5 s, a reply times out after 1 s

ERROR = re.compile(r"error|can't open|not found|undefined|no such|illegal|invalid|failed|unknown"
                   r"|syntax|bad ", re.I)


# --- helpers ---------------------------------------------------------------------------------------

def read(name):
    pv = epics.get_pv(name, form="time")
    value = pv.get(use_monitor=False, timeout=2.0)
    assert value is not None, "%s did not answer" % name
    return value, pv.severity


def value(name):
    return read(name)[0]


def sevr(name):
    return read(name)[1]


def wait_for(name, test, timeout=POLL_LIMIT):
    end = time.time() + timeout
    v, s = None, None
    while True:
        try:
            v, s = read(name)
            if test(v, s):
                return v, s
        except AssertionError:            # not connected (an IOC that restarts)
            pass
        if time.time() > end:
            pytest.fail("%s: no luck within %g s, last %r severity %r" % (name, timeout, v, s))
        time.sleep(0.1)


def put(name, v):
    assert epics.caput(name, v, wait=True, timeout=5.0) == 1
    return sevr(name)


class Recorder:
    """Every (value, severity) a PV posts."""

    def __init__(self, name):
        self.seen = []
        self.pv = epics.PV(name, form="time",
                           callback=lambda value=None, severity=None, **kw: self.seen.append((value, severity)))
        assert self.pv.wait_for_connection(2.0)
        time.sleep(0.2)

    def stop(self):
        self.pv.clear_callbacks()
        self.pv.disconnect()
        return self.seen


def sets(ctl):
    """Acknowledged and plain sets the board has received since the last reset."""
    heads = ctl.stats()["heads"]
    return heads.get("S", 0) + heads.get("s", 0)


def restart_ioc():
    path = os.path.join(BUILD, "ioc-restart")
    with open(path) as f:
        n = len(f.read())
    with open(path, "w") as f:
        f.write("x" * (n + 1))


def log_lines():
    with open(os.path.join(BUILD, "ioc.log")) as handle:
        return [l.rstrip() for l in handle if not l.lstrip().startswith("#")]


def at_rest():
    """Valves and pumps off, the foreline valve closed and agreeing."""
    for v in VALVES:
        put(v + ":set", 0)
    for p in (1, 2):
        put("TURBO%d:start:set" % p, 0)
    wait_for(V1 + ":position:get", lambda v, s: v == CLOSED and s == NO_ALARM, timeout=5.0)
    wait_for(V1 + ":agree:get", lambda v, s: v == AGREES and s == NO_ALARM, timeout=8.0)


@pytest.fixture
def ctl():
    """The board's control port. Every signal the test forces is released, every fault cleared."""
    with ControlClient(SIM, OPTA) as c:
        forced = []
        c.force = lambda signal, v: (forced.append(signal), c.set(signal, v))
        yield c
        c.clear()
        for signal in set(forced):
            c.release(signal)
    at_rest()


@pytest.fixture(scope="module")
def travel():
    """The IOC's travel time (macro TRAVEL, the bo's HIGH) and the simulator's (rack.yaml)."""
    with ControlClient(SIM, OPTA) as c:
        channels = c.info()["options"]["channels"]
    sim = next(ch["travel"] for ch in channels if ch["id"] == "x1")
    return float(epics.caget(V1 + ":_travel.HIGH", timeout=2.0)), float(sim)


# --- the case itself -------------------------------------------------------------------------------

def test_startup_log_is_clean():
    lines = log_lines()
    assert any("iocRun: All initialization complete" in l for l in lines)
    assert [l for l in lines if ERROR.search(l) and not l.startswith("on error ")] == []


def test_the_loads_are_those_of_the_rack_ioc():
    def loads(path):
        with open(path) as f:
            return [re.sub(r"\s+", " ", l.strip()) for l in f
                    if l.startswith("dbLoadRecords(") and "CASE_DIR" not in l]
    rack = loads("/repo/EPICS/ioc/iocBoot/iocRack/st.cmd")
    case = loads("/case/ioc.cmd")
    assert case and all(l in rack for l in case), [l for l in case if l not in rack]
    on_board = re.compile(r"VACOPTA|P=VALVE|DEVICE=VALVE|P=TURBO")
    board = [l for l in rack if on_board.search(l)]
    assert sorted(board) == sorted(l for l in case if on_board.search(l))


def test_the_37_channels(ctl):
    assert value("VALVE:id") == "VacuumOpta"
    assert epics.caget("VALVE:channels.VAL$", as_string=True, timeout=2.0) == ",".join(MAP)
    assert read("VACOPTA:channels:check") == (1, NO_ALARM)
    assert epics.caget("VACOPTA:channels:check", as_string=True, timeout=2.0) == "as expected"
    assert sevr("VALVE:firmware") == NO_ALARM
    # spaces inside FW= (the sketch's __DATE__): read whole, and the channel list after it parses
    assert value("VALVE:firmware") == "Dec  8 2026 tcp"
    data = wait_for("VACOPTA:data", lambda v, s: s == NO_ALARM)[0]
    assert len(data) == 37
    # a pattern on the free inputs and relays, each at its place in the array
    pattern = {"i7": 1, "x5": 1, "y8": 1, "y1": 1}
    for ch, v in pattern.items():
        ctl.force(ch, v)
    put("VALVE:s6:set", 1)
    assert epics.caput("VACOPTA:data.PROC", 1, wait=True)
    want = {ch: 0.0 for ch in MAP if ch[0] in "sxy" or ch in ("i7", "r3", "r4")}
    want.update(pattern, s6=1, e1=1, x1=1, i8=1)            # i8: the interlock contact closed (T37)
    data = list(wait_for("VACOPTA:data", lambda v, s: all(v[MAP.index(c)] == w for c, w in want.items()))[0])
    assert data[:8] == list(value("VALVE:data")[:8]) == [0, 0, 0, 0, 0, 1, 0, 0]


def test_valves_through_their_pvs(ctl):
    for n, v in enumerate(VALVES, 1):
        assert put(v + ":set", 1) == NO_ALARM
        assert ctl.get("s%d" % n)["value"] == 1
        wait_for(v + ":get", lambda x, s: x == 1 and s == NO_ALARM)
        assert value("VALVE:data")[n - 1] == 1
        assert put(v + ":set", 0) == NO_ALARM
        assert ctl.get("s%d" % n)["value"] == 0
        wait_for(v + ":get", lambda x, s: x == 0 and s == NO_ALARM)


def test_turbopumps_through_their_pvs(ctl):
    for p, relay, contacts in ((1, "r1", (12, 13, 14)), (2, "r2", (15, 16, 17))):
        P = "TURBO%d" % p
        assert put(P + ":start:set", 1) == NO_ALARM
        assert ctl.get(relay)["value"] == 1
        wait_for(P + ":start:get", lambda v, s: v == 1 and s == NO_ALARM)
        wait_for(P + ":state:get", lambda v, s: v == ACCELERATING and s == NO_ALARM)
        assert value("VACOPTA:data")[contacts[1]] == 1                     # ACCEL on its input
        wait_for(P + ":state:get", lambda v, s: v == NORMAL and s == NO_ALARM, timeout=10.0)
        assert value("VACOPTA:data")[contacts[0]] == 1                     # NORMAL
        # FAILURE: the pump fails, its contact on its input, MAJOR; STOP resets it
        with ControlClient(SIM, NT20[p]) as pump:
            pump.fault("trip")
            wait_for(P + ":failure:get", lambda v, s: v == 1 and s == MAJOR)
            assert value("VACOPTA:data")[contacts[2]] == 1
            assert put(P + ":start:set", 0) == NO_ALARM
            assert ctl.get(relay)["value"] == 0
            wait_for(P + ":failure:get", lambda v, s: v == 0 and s == NO_ALARM)
            pump.clear()
        wait_for(P + ":state:get", lambda v, s: v == STOPPED and s == NO_ALARM, timeout=6.0)


def test_switches_in_each_of_their_four_states(ctl, travel):
    assert [value(n) for n in SWITCH_PVS] == [1, 0, CLOSED, AGREES]
    assert all(sevr(n) == NO_ALARM for n in SWITCH_PVS)
    position = Recorder(V1 + ":position:get")
    put(V1 + ":set", 1)
    wait_for(V1 + ":position:get", lambda v, s: v == OPEN and s == NO_ALARM, timeout=travel[1] + 2)
    assert (value(V1 + ":closed:get"), value(V1 + ":open:get")) == (0, 1)
    seen = [v for v, s in position.stop()]
    assert MOVING in seen and seen[-1] == OPEN, seen            # neither switch while it travels
    ctl.force("x1", 1)                                           # both: fault, MAJOR
    wait_for(V1 + ":position:get", lambda v, s: v == FAULT and s == MAJOR)
    ctl.force("x1", 0)
    ctl.force("x2", 0)                                           # neither: moving, no alarm
    wait_for(V1 + ":position:get", lambda v, s: v == MOVING and s == NO_ALARM)
    ctl.release("x1")
    ctl.release("x2")
    wait_for(V1 + ":position:get", lambda v, s: v == OPEN and s == NO_ALARM)


def test_a_switch_turned_round(ctl):
    """CLOSED_ACTIVE (the calc's field D): 0 reads the contact that opens when pressed."""
    assert value(V1 + ":position:get") == CLOSED
    try:
        assert epics.caput(V1 + ":_closed.D", 0, wait=True)
        wait_for(V1 + ":closed:get", lambda v, s: v == 0)
        assert value(V1 + ":position:get") == MOVING
        ctl.force("x1", 0)                                       # an opening contact, pressed
        wait_for(V1 + ":position:get", lambda v, s: v == CLOSED and s == NO_ALARM)
    finally:
        epics.caput(V1 + ":_closed.D", 1, wait=True)


def test_disagreement_after_the_travel_time_and_not_before(ctl, travel):
    ioc_travel, sim_travel = travel
    assert ioc_travel == 5.0 and sim_travel < ioc_travel
    # a valve that moves within its time never disagrees
    agree = Recorder(V1 + ":agree:get")
    put(V1 + ":set", 1)
    wait_for(V1 + ":position:get", lambda v, s: v == OPEN, timeout=sim_travel + 2)
    time.sleep(0.5)
    seen = agree.stop()
    assert (TRAVELLING, NO_ALARM) in seen and seen[-1] == (AGREES, NO_ALARM), seen
    assert all(v != DISAGREES and s == NO_ALARM for v, s in seen), seen
    # a valve stuck at its open end: closing is requested
    ctl.force("x2", 1)
    ctl.force("x1", 0)
    agree = Recorder(V1 + ":agree:get")
    t0 = time.time()
    put(V1 + ":set", 0)
    v, s = wait_for(V1 + ":agree:get", lambda v, s: v == DISAGREES, timeout=ioc_travel + 3)
    dt = time.time() - t0
    seen = agree.stop()
    assert s == MAJOR
    assert ioc_travel - 0.3 <= dt <= ioc_travel + 1.5, dt
    assert [x for x in seen[:-1] if x != (TRAVELLING, NO_ALARM)] == [(AGREES, NO_ALARM)], seen
    # it gets there: agrees again, no alarm
    ctl.release("x2")
    ctl.release("x1")
    wait_for(V1 + ":agree:get", lambda v, s: v == AGREES and s == NO_ALARM, timeout=sim_travel + 2)


def test_expansion_lost(ctl, travel):
    put(V1 + ":set", 1)
    put("VALVE:s3:set", 1)
    put("TURBO1:start:set", 1)
    wait_for(V1 + ":agree:get", lambda v, s: v == AGREES and value(V1 + ":position:get") == OPEN,
             timeout=travel[1] + 2)
    assert read("VACOPTA:expansion:get") == (1, NO_ALARM)
    ctl.force("e1", 0)
    wait_for("VACOPTA:expansion:get", lambda v, s: v == 0 and s == MAJOR)
    time.sleep(1.0)
    invalid = ["VALVE:data"] + [v + ":get" for v in VALVES] + SWITCH_PVS
    assert {n: sevr(n) for n in invalid} == {n: INVALID for n in invalid}
    assert value(V1 + ":closed:get") == 0 or sevr(V1 + ":closed:get") == INVALID    # never a valid closed
    assert read("TURBO1:start:get") == (1, NO_ALARM)            # the Opta's own channels stay valid
    assert sevr("TURBO1:state:get") != INVALID and sevr("VACOPTA:data") == NO_ALARM
    # a set of a valve is refused: the request ends in an alarm, the relay stays off
    assert put("VALVE:s2:set", 1) != NO_ALARM
    assert ctl.get("s2")["value"] == 0
    # the expansion is back: its relays released, the requests unchanged, the read-backs valid
    ctl.release("e1")
    wait_for("VACOPTA:expansion:get", lambda v, s: v == 1 and s == NO_ALARM)
    wait_for(V1 + ":get", lambda v, s: v == 0 and s == NO_ALARM)
    assert read("VALVE:s3:get") == (0, NO_ALARM) and value(V1 + ":set") == 1
    wait_for(V1 + ":agree:get", lambda v, s: v == DISAGREES and s == MAJOR)
    wait_for(V1 + ":position:get", lambda v, s: v == CLOSED and s == NO_ALARM, timeout=travel[1] + 2)


def test_board_silent(ctl):
    put("TURBO1:start:set", 1)
    ctl.fault("silent")
    names = ["VACOPTA:data", "VACOPTA:expansion:get", "VALVE:data", "VALVE:s1:get", "VALVE:s8:get",
             "TURBO1:start:get", "TURBO1:state:get"] + SWITCH_PVS
    for n in names:
        wait_for(n, lambda v, s: s == INVALID, timeout=4.0)
    ctl.clear("silent")
    for n in names:
        wait_for(n, lambda v, s: s != INVALID, timeout=4.0)
    assert read("TURBO1:start:get") == (1, NO_ALARM)


def test_board_restarted(ctl, travel):
    """A restart releases every relay: the read-backs and the position show it, the requests keep
    what was asked, the disagreement alarms, and the IOC sends nothing by itself."""
    put(V1 + ":set", 1)
    put("VALVE:s4:set", 1)
    put("TURBO1:start:set", 1)
    wait_for(V1 + ":position:get", lambda v, s: v == OPEN, timeout=travel[1] + 2)
    wait_for("TURBO1:start:get", lambda v, s: v == 1)
    ctl.stats(reset=True)
    ctl.fault("trip")
    ctl.clear("trip")
    wait_for(V1 + ":get", lambda v, s: v == 0 and s == NO_ALARM)
    wait_for("TURBO1:start:get", lambda v, s: v == 0 and s == NO_ALARM)
    assert read("VALVE:s4:get") == (0, NO_ALARM)
    wait_for(V1 + ":agree:get", lambda v, s: v == DISAGREES and s == MAJOR)
    wait_for(V1 + ":position:get", lambda v, s: v == CLOSED, timeout=travel[1] + 2)
    time.sleep(2.0)
    assert [value(n) for n in (V1 + ":set", "VALVE:s4:set", "TURBO1:start:set")] == [1, 1, 1]
    assert [ctl.get(c)["value"] for c in ("s1", "s4", "r1")] == [0, 0, 0]
    assert sets(ctl) == 0, "the IOC sent a set by itself after the board's restart"


def test_ioc_restarted_sends_nothing(ctl, travel):
    put(V1 + ":set", 1)
    put("VALVE:s4:set", 1)
    put("TURBO1:start:set", 1)
    wait_for(V1 + ":agree:get", lambda v, s: v == AGREES and value(V1 + ":position:get") == OPEN,
             timeout=travel[1] + 2)
    before = {c: ctl.get(c)["value"] for c in MAP if c[0] in "sr"}
    ctl.stats(reset=True)
    restart_ioc()
    time.sleep(3.0)
    wait_for("DEVTEST:heartbeat", lambda v, s: v >= 1, timeout=60.0)
    for req in (V1 + ":set", "VALVE:s4:set", "TURBO1:start:set"):
        wait_for(req, lambda v, s: v == 1 and s == NO_ALARM, timeout=5.0)     # taken over
        assert epics.caget(req + ".SIMM", as_string=True, timeout=2.0) == "NO"
    for req in ("VALVE:s2:set", "TURBO2:start:set"):
        wait_for(req, lambda v, s: v == 0 and s == NO_ALARM, timeout=5.0)
    wait_for(V1 + ":agree:get", lambda v, s: v == AGREES and s == NO_ALARM)
    time.sleep(2.0)
    assert sets(ctl) == 0, "the IOC's start sent a set"
    assert {c: ctl.get(c)["value"] for c in before} == before
    assert read(V1 + ":agree:get") == (AGREES, NO_ALARM)


def test_line_load(ctl):
    """The board's line with the one poll of this design, and with a second poll of eight values
    (what solenoidbox.db with its own poll would add). Written to build/load.txt."""
    window = 10.0
    results = {}
    for name, scan in (("one poll", None), ("two polls", ".5 second")):
        if scan:
            assert epics.caput("DEVTEST:second:data.SCAN", scan, wait=True)
        try:
            time.sleep(1.0)
            ctl.stats(reset=True)
            time.sleep(window)
            st = ctl.stats()
        finally:
            if scan:
                epics.caput("DEVTEST:second:data.SCAN", "Passive", wait=True)
        rate = {k: v / st["elapsed_s"] for k, v in st["heads"].items()}
        results[name] = dict(requests_per_s=st["requests"] / st["elapsed_s"],
                             bytes_in_per_s=st["bytes_in"] / st["elapsed_s"],
                             bytes_out_per_s=st["bytes_out"] / st["elapsed_s"],
                             line_busy=st["busy_s"] / st["elapsed_s"], heads=rate)
    with open(os.path.join(BUILD, "load.txt"), "w") as f:
        for name, r in results.items():
            f.write("%s: %.2f requests/s (%s), %.0f bytes/s to the board, %.0f bytes/s from it, "
                    "line busy %.2f %% at 115200 baud 8N1\n" % (
                        name, r["requests_per_s"], ", ".join("%s %.2f/s" % kv for kv in sorted(r["heads"].items())),
                        r["bytes_in_per_s"], r["bytes_out_per_s"], 100 * r["line_busy"]))
    one, two = results["one poll"], results["two polls"]
    assert one["heads"]["A"] == pytest.approx(2.0, abs=0.25)          # one query-all per 0.5 s
    assert two["heads"]["A"] == pytest.approx(4.0, abs=0.35)
    assert one["heads"].get("I", 0) <= 0.9                             # identity and check, every 10 s
    assert one["line_busy"] < 0.05 and two["line_busy"] < 0.1
