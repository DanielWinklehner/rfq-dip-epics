"""Two NT 20 turbopumps: the Opta (relays and contacts) and the listen-only monitor ports.

The monitor port (T38): the record as seen on hardware, 11 lines and 20 numbers under the unit's
names, taken whole or not at all (E2); speed:get follows f_STATOR only while TMP_ZU is 3, 4 or 5
and is INVALID otherwise, current:get has no source (E4); load:get shows Izwk in every state
as (Izwk - 7) / (193 - 7) * 100 % (the owner's decisions, 2026-12-09). Test-only loads of nt20_monitor.db
(ioc.cmd): TURBO3 without a source, TURBO4 with SPEED_REST=0 and a current source, both on pump
1's port (TURBO3 with SPEED_REST=0 too, so that its INVALID while running comes from
the missing field; TURBO3 has no load field either); TURBO5 on a simulator that prints another name in a field's place."""
import os
import re
import subprocess
import time

import epics
import pytest

from mist2sim.control import ControlClient
from mist2sim.devices.nt20_monitor import AT_REST, FIELDS, format_record

SIM = os.environ["SIM_HOST"]
BUILD = os.environ["DEVTEST_BUILD"]
MAJOR, INVALID = 2, 3
UDF_ALARM, DISABLE_ALARM = 17, 18
OPTA, NT20 = 6000, {1: 6001, 2: 6002, 5: 6003}       # control ports
STOPPED, ACCELERATING, NORMAL, FAILURE, INCONSISTENT = range(5)
RELAY_PVS = ["start:get", "atspeed:get", "accel:get", "failure:get", "state:get"]
NUMBERS = ["nt20:%s:get" % n for n in FIELDS] + ["nt20:version:get"]
VALID_AT_REST = ["raw:get", "age:get", "load:get"] + NUMBERS   # speed:get, current:get INVALID
MONITOR_PVS = VALID_AT_REST + ["speed:get", "current:get"]
RATED = 600.0
RECORD = 12.0       # s: one record every 8 s, ended by 1 s of silence, and some margin

ERROR = re.compile(r"error|can't open|not found|undefined|no such|illegal|invalid|failed|unknown"
                   r"|syntax|bad ", re.I)
COMMUNICATION = re.compile(r": No reply within \d+ ms|: Input \".*\" mismatch|: device \S+ \d+ disconnected")


def read(name):
    pv = epics.get_pv(name, form="time")
    value = pv.get(use_monitor=False, timeout=2.0)
    assert value is not None, "%s did not answer" % name
    return value, pv.severity


def status(name):
    return epics.get_pv(name + ".STAT").get(use_monitor=False, timeout=2.0)


def raw(p):
    """TURBO<p>:raw:get as bytes (its VAL$), and its severity."""
    pv = epics.get_pv("TURBO%d:raw:get.VAL$" % p)
    pv.wait_for_connection(2.0)
    value = pv.get(use_monitor=False, as_string=False, count=pv.nelm, timeout=2.0)
    assert value is not None
    return bytes(int(c) & 0xFF for c in value).split(b"\0")[0], read("TURBO%d:raw:get" % p)[1]


def wait_for(name, test, timeout=6.0):
    end = time.time() + timeout
    while True:
        value, sevr = read(name)
        if test(value, sevr):
            return value, sevr
        if time.time() > end:
            pytest.fail("%s: no luck within %g s, last %r severity %d" % (name, timeout, value, sevr))
        time.sleep(0.2)


def wait_raw(p, test, timeout=RECORD):
    end = time.time() + timeout
    while True:
        value, sevr = raw(p)
        if test(value):
            return value
        if time.time() > end:
            pytest.fail("TURBO%d:raw:get: no luck within %g s, last %r" % (p, timeout, value))
        time.sleep(0.1)


def put(name, value):
    assert epics.caput(name, value, wait=True, timeout=5.0) == 1
    return read(name)[1]


class Recorder:
    """Every (value, severity) a PV posts, to show that no transient state appears."""

    def __init__(self, name):
        self.values = []
        self.pv = epics.PV(name, form="time",
                           callback=lambda value=None, severity=None, **kw: self.values.append((value, severity)))
        self.pv.wait_for_connection(2.0)

    def stop(self):
        self.pv.clear_callbacks()
        self.pv.disconnect()
        return self.values


@pytest.fixture
def opta():
    with ControlClient(SIM, OPTA) as c:
        yield c
        c.clear()


@pytest.fixture
def pumps():
    with ControlClient(SIM, NT20[1]) as one, ControlClient(SIM, NT20[2]) as two:
        yield {1: one, 2: two}
        for p in (1, 2):
            put("TURBO%d:start:set" % p, 0)
        for c in (one, two):
            c.clear()
            for name in list(FIELDS) + ["cut"]:
                c.release(name)


def stopped(p):
    put("TURBO%d:start:set" % p, 0)
    wait_for("TURBO%d:state:get" % p, lambda v, s: v == STOPPED and s == 0)


def at_rest(p):
    """The pump stands, its record shows TMP_ZU 0, and the numbers are valid."""
    stopped(p)
    wait_for("TURBO%d:nt20:TMP_ZU:get" % p, lambda v, s: v == 0 and s == 0, timeout=40.0)
    time.sleep(2.1)                                   # and a record framed after this moment
    wait_for("TURBO%d:age:get" % p, lambda v, s: v <= 1, timeout=RECORD)


def just_after_a_record(p):
    """A record has just been framed (age 0 or 1): the next comes some 7 s later, so what the
    test sets now goes into the next record, whole."""
    wait_for("TURBO%d:age:get" % p, lambda v, s: v <= 1, timeout=RECORD)


def log_lines():
    with open(os.path.join(BUILD, "ioc.log")) as handle:
        return [l.rstrip() for l in handle if not l.lstrip().startswith("#")]


def test_startup_log_is_clean():
    lines = log_lines()
    assert any("iocRun: All initialization complete" in l for l in lines)
    assert [l for l in lines if ERROR.search(l) and not l.startswith("on error ")] == []


def test_database_and_protocol_are_those_the_generator_writes():
    done = subprocess.run(["python3", "/repo/EPICS/Db/nt20_monitor_gen.py", "--check"],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr


def test_the_monitor_loads_are_those_of_the_rack_ioc():
    def loads(path):
        with open(path) as f:
            return [re.sub(r"\s+", " ", l.strip()) for l in f
                    if l.startswith("dbLoadRecords(") and "nt20_monitor.db" in l]
    rack = loads("/repo/EPICS/ioc/iocBoot/iocRack/st.cmd")
    case = [l for l in loads("/case/ioc.cmd") if re.search(r"P=TURBO[12],", l)]
    assert len(rack) == 2 and case == rack


LOAD_ZERO, LOAD_FULL = 7, 193      # the rack's load line: percent, 7 taken off (st.cmd)


def percent(izwk):
    return (izwk - LOAD_ZERO) * 100.0 / (LOAD_FULL - LOAD_ZERO)


def load_follows_izwk(p, timeout=RECORD):
    """TURBO<p>:load:get is the record's Izwk in percent, valid (read until both come from one
    record)."""
    return wait_for("TURBO%d:load:get" % p, lambda v, s: s == 0 and v == pytest.approx(
        percent(read("TURBO%d:nt20:Izwk:get" % p)[0]), abs=1e-6), timeout=timeout)[0]


def test_every_pv_is_valid():
    """At rest every PV is valid but speed:get and current:get: TMP_ZU 0, f_STATOR 597 (as seen
    with the pump standing), the speed INVALID, not 597 and not 0; the current has no source."""
    for p in (1, 2):
        put("TURBO%d:start:set" % p, 0)               # a set record is UDF until written
        for rec in RELAY_PVS + VALID_AT_REST + ["start:set"]:
            wait_for("TURBO%d:%s" % (p, rec), lambda v, s: s == 0, timeout=RECORD)
        assert read("TURBO%d:state:get" % p)[0] == STOPPED
        assert raw(p)[0].startswith(b"CRC      =18591    ;     V2.6\r\n")
        assert read("TURBO%d:nt20:TMP_ZU:get" % p) == (0, 0)
        assert read("TURBO%d:nt20:f_STATOR:get" % p) == (597, 0)
        for rec in ("speed:get", "current:get"):
            assert read("TURBO%d:%s" % (p, rec))[1] == INVALID
        assert read("TURBO%d:load:get" % p) == (0, 0)   # Izwk 7 at rest: 0 %
        assert epics.caget("TURBO%d:load:get.EGU" % p) == "%"
    assert read("TURBO3:load:get")[1] == INVALID        # no LOAD_FIELD
    for rec in ("data", "id", "firmware", "channels"):
        assert read("TURBO:" + rec)[1] == 0
    assert read("TURBO:id")[0] == "TurboOpta"
    assert read("TURBO:channels")[0] == "r1,r2,r3,r4,n1,a1,f1,n2,a2,f2"


# --- E2: the record whole or not at all -----------------------------------------------------------

def test_the_whole_record_as_seen(pumps):
    """raw:get is the record as it came (436 bytes, CR LF kept); each of the 20 numbers and the
    version under the unit's name; the record is the one seen with the pump off."""
    at_rest(1)
    text = wait_raw(1, lambda v: len(v) == 436)
    assert text == format_record(AT_REST).encode()
    for name in FIELDS:
        assert read("TURBO1:nt20:%s:get" % name) == (AT_REST[name], 0), name
    assert read("TURBO1:nt20:version:get") == ("V2.6", 0)
    assert read("TURBO1:age:get")[0] <= 10


def changed_after_bad_record(pumps, cut, forced, check_raw):
    """Force fields to new values and cut the next record: raw shows the cut input, the numbers
    keep the values they had (also those inside the part that came) and stay valid; the next whole
    record gives the new values, all at once."""
    p = 1
    at_rest(p)
    wait_raw(p, lambda v: len(v) == 436)
    before = {n: read("TURBO1:nt20:%s:get" % n)[0] for n in FIELDS}
    watch = Recorder("TURBO1:nt20:%s:get" % next(iter(forced)))
    just_after_a_record(p)
    for name, value in forced.items():
        pumps[p].set(name, value)
    pumps[p].set("cut", cut)
    bad = wait_raw(p, check_raw)
    time.sleep(1.5)                                    # the parser had its chance
    for name in FIELDS:
        assert read("TURBO1:nt20:%s:get" % name) == (before[name], 0), name
    assert read("TURBO1:age:get")[0] <= 2              # the input came
    wait_raw(p, lambda v: len(v) >= 436)
    time.sleep(0.5)
    for name in FIELDS:
        assert read("TURBO1:nt20:%s:get" % name) == (forced.get(name, before[name]), 0), name
    posted = [v for v, s in watch.stop()]
    assert posted[-1] == forced[next(iter(forced))] and before[next(iter(forced))] in posted
    return bad


def test_a_record_cut_in_the_middle_gives_no_values(pumps):
    """Cut after 200 bytes: Uzwk (bytes 157 to 171) came, the record did not: Uzwk keeps 4."""
    bad = changed_after_bad_record(pumps, 200, {"Uzwk": 77, "PTCK1": 5}, lambda v: len(v) == 200)
    assert b"Uzwk     =   77" in bad


def test_an_ioc_that_starts_in_the_middle_takes_the_first_whole_record(pumps):
    """What an IOC sees when it starts in the middle of a record: its last 300 bytes, with
    f_STATOR and TMP_ZU in them. Not taken; the next whole record is."""
    bad = changed_after_bad_record(pumps, -300, {"f_STATOR": 123, "TMP_ZU": 9}, lambda v: len(v) == 300)
    assert b"f_STATOR =  123" in bad


def test_a_record_of_ten_lines_gives_no_values(pumps):
    """The record without its line 11 (409 bytes, every line whole)."""
    bad = changed_after_bad_record(pumps, 409, {"PTCT": 3}, lambda v: len(v) == 409)
    assert bad.count(b"\r\n") == 10


def test_another_name_in_a_fields_place_gives_no_values():
    """TURBO5's simulator prints Izwx for Izwk: raw shows it, no number is ever taken."""
    text = wait_raw(5, lambda v: len(v) == 436)
    assert b"Izwx     =    7" in text
    assert read("TURBO5:raw:get")[1] == 0 and read("TURBO5:age:get")[0] <= 10
    for rec in NUMBERS + ["speed:get", "current:get"]:
        assert read("TURBO5:" + rec)[1] == INVALID, rec
    for rec in NUMBERS[:-1]:                             # never written: 0 (UDF, then DISABLE)
        assert read("TURBO5:" + rec)[0] == 0, rec
    assert status("TURBO5:nt20:CRC:get") in (UDF_ALARM, DISABLE_ALARM)


def test_a_wider_and_a_negative_number_are_read_whole(pumps):
    """Uzwk 123456 (6 digits, the line one byte longer) and Izwk -12: both taken as they are,
    not as another number; the record is then 437 bytes."""
    at_rest(1)
    just_after_a_record(1)
    pumps[1].set("Uzwk", 123456)
    pumps[1].set("Izwk", -12)
    wait_raw(1, lambda v: len(v) == 437)
    wait_for("TURBO1:nt20:Uzwk:get", lambda v, s: v == 123456 and s == 0, timeout=3.0)
    assert read("TURBO1:nt20:Izwk:get") == (-12, 0)
    assert read("TURBO1:nt20:CRC:get") == (18591, 0)


# --- E4: speed and current ------------------------------------------------------------------------

def test_speed_at_rest_and_its_configuration(pumps):
    """TMP_ZU 0 and f_STATOR 597: TURBO1 INVALID; with SPEED_REST=0 (TURBO4, same port) 0;
    TURBO3 (no speed field, SPEED_REST=0) 0. Current: none on TURBO1, Izwk * 0.5 on TURBO4."""
    at_rest(1)
    assert read("TURBO1:nt20:f_STATOR:get") == (597, 0)
    wait_for("TURBO1:speed:get", lambda v, s: s == INVALID, timeout=RECORD)
    assert read("TURBO4:speed:get") == (0, 0)
    assert read("TURBO3:speed:get") == (0, 0)           # its SPEED_REST=0 at rest
    assert read("TURBO1:current:get")[1] == INVALID
    assert read("TURBO4:current:get") == (3.5, 0)
    assert read("TURBO4:load:get") == (-1.0, 0)         # (Izwk 7 - 9) * 100/200: below the offset
                                                        # negative, not clipped; unit, precision
    assert epics.caget("TURBO4:load:get.EGU") == "%" and epics.caget("TURBO4:load:get.PREC") == 1
    assert read("TURBO1:load:get") == (0, 0) and epics.caget("TURBO1:load:get.PREC") == 0


def test_start_accelerate_normal_stop(pumps):
    """While running, speed:get is f_STATOR and TMP_ZU 3, 4, 5 (as seen); after the stop TMP_ZU
    is 0 (the simulator's ASSUMED run-down), f_STATOR keeps 600 and the speed is INVALID: no
    valid value is posted once the record says 0. TURBO3 (no speed field) is INVALID while it runs."""
    at_rest(1)
    state = Recorder("TURBO1:state:get")
    assert put("TURBO1:start:set", 1) == 0
    wait_for("TURBO1:start:get", lambda v, s: v == 1 and s == 0, timeout=2.0)
    wait_for("TURBO1:state:get", lambda v, s: v == ACCELERATING and s == 0, timeout=3.0)
    assert read("TURBO1:accel:get")[0] == 1
    wait_for("TURBO1:speed:get", lambda v, s: 0 < v < RATED and s == 0, timeout=RECORD)
    assert read("TURBO1:nt20:TMP_ZU:get")[0] in (3, 4)
    assert read("TURBO1:speed:get")[0] == read("TURBO1:nt20:f_STATOR:get")[0]
    assert load_follows_izwk(1) > 60                     # high in the run-up
    assert read("TURBO3:speed:get")[1] == INVALID        # gate open, but no speed field
    wait_for("TURBO1:state:get", lambda v, s: v == NORMAL and s == 0, timeout=20.0)
    assert read("TURBO1:atspeed:get")[0] == 1 and read("TURBO1:accel:get")[0] == 0
    wait_for("TURBO1:speed:get", lambda v, s: v == pytest.approx(RATED, abs=1) and s == 0, timeout=RECORD)
    assert read("TURBO1:nt20:TMP_ZU:get") == (5, 0)
    load_follows_izwk(1)
    assert read("TURBO1:current:get")[1] == INVALID
    assert read("TURBO1:age:get")[0] <= 10
    assert read("TURBO2:state:get")[0] == STOPPED     # pump 2 did not move
    speed = Recorder("TURBO1:speed:get")
    stopped(1)
    wait_for("TURBO1:nt20:TMP_ZU:get", lambda v, s: v == 0 and s == 0, timeout=RECORD)
    assert read("TURBO1:nt20:f_STATOR:get") == (600, 0)
    assert load_follows_izwk(1) == 0                     # Izwk 7 with the next record after STOP (seen)
    time.sleep(1.0)
    assert read("TURBO1:speed:get")[1] == INVALID
    posted = speed.stop()
    assert posted[-1][1] == INVALID and all(s == INVALID for v, s in posted[1:]), posted
    values = state.stop()
    assert INCONSISTENT not in values and FAILURE not in values, values


def test_the_gate_closed_while_running_turns_the_speed_invalid(pumps):
    """The pump runs and the record says TMP_ZU 0, f_STATOR 597 (forced): INVALID, not 597."""
    assert put("TURBO1:start:set", 1) == 0
    wait_for("TURBO1:speed:get", lambda v, s: v > 0 and s == 0, timeout=RECORD + 5)
    pumps[1].set("TMP_ZU", 0)
    pumps[1].set("f_STATOR", 597)
    wait_for("TURBO1:nt20:TMP_ZU:get", lambda v, s: v == 0, timeout=RECORD)
    assert read("TURBO1:speed:get")[1] == INVALID
    assert read("TURBO4:speed:get") == (0, 0)           # SPEED_REST=0
    # the load has no gate: any state. The values the owner's scale gives for the run seen
    # (72 % on reaching speed, 7 % at speed, 0 % off), and outside the scale, not clipped
    for izwk, want in ((141, 72.04), (20, 6.99), (19, 6.45), (7, 0.0), (193, 100.0), (250, 130.65), (3, -2.15)):
        pumps[1].set("Izwk", izwk)
        wait_for("TURBO1:load:get", lambda v, s: v == pytest.approx(want, abs=0.01) and s == 0, timeout=RECORD)
    assert read("TURBO1:nt20:TMP_ZU:get")[0] == 0
    pumps[1].release("Izwk")
    pumps[1].release("TMP_ZU")
    pumps[1].release("f_STATOR")
    wait_for("TURBO1:speed:get", lambda v, s: v > 0 and s == 0, timeout=RECORD)
    assert read("TURBO1:speed:get")[0] == read("TURBO1:nt20:f_STATOR:get")[0]
    stopped(1)
    wait_for("TURBO1:atspeed:get", lambda v, s: v == 0, timeout=10.0)   # below 80 % again


# --- the Opta's relays and contacts -----------------------------------------------------------------

def test_trip_gives_failure_and_stop_resets_it(pumps):
    assert put("TURBO1:start:set", 1) == 0
    wait_for("TURBO1:state:get", lambda v, s: v == ACCELERATING, timeout=3.0)
    pumps[1].fault("trip")
    wait_for("TURBO1:failure:get", lambda v, s: v == 1 and s == MAJOR, timeout=2.0)
    wait_for("TURBO1:state:get", lambda v, s: v == FAILURE and s == MAJOR, timeout=2.0)
    time.sleep(2.0)
    assert read("TURBO1:failure:get")[0] == 1         # latched while run is still on
    stopped(1)                                         # STOP resets the failure
    assert read("TURBO1:failure:get") == (0, 0)
    assert pumps[1].info() and pumps[1].get()["faults"] == []


def test_pump_2_is_independent(pumps):
    stopped(1)
    assert put("TURBO2:start:set", 1) == 0
    wait_for("TURBO2:state:get", lambda v, s: v == ACCELERATING, timeout=3.0)
    pumps[2].fault("trip")
    wait_for("TURBO2:state:get", lambda v, s: v == FAILURE, timeout=2.0)
    for rec in RELAY_PVS:
        assert read("TURBO1:" + rec)[1] == 0
    assert read("TURBO1:state:get")[0] == STOPPED
    stopped(2)


def test_unacknowledged_start_and_silent_opta(opta, pumps):
    stopped(1)
    opta.fault("silent")
    assert put("TURBO1:start:set", 1) == INVALID      # not confirmed
    for p in (1, 2):
        for rec in RELAY_PVS:
            wait_for("TURBO%d:%s" % (p, rec), lambda v, s: s == INVALID, timeout=5.0)
    for p in (1, 2):                                   # the monitor ports do not care
        for rec in VALID_AT_REST:
            assert read("TURBO%d:%s" % (p, rec))[1] == 0
    assert opta.get("r1")["value"] == 0                # a silent Opta executes nothing
    opta.clear()
    for rec in RELAY_PVS:
        wait_for("TURBO1:" + rec, lambda v, s: s == 0, timeout=5.0)
    assert read("TURBO1:state:get")[0] == STOPPED


def test_closed_opta_recovers(opta, pumps):
    opta.fault("close")
    for rec in RELAY_PVS:
        wait_for("TURBO1:" + rec, lambda v, s: s == INVALID, timeout=5.0)
    opta.clear()
    for rec in RELAY_PVS:
        wait_for("TURBO1:" + rec, lambda v, s: s == 0, timeout=30.0)
    wait_for("TURBO:id", lambda v, s: s == 0, timeout=15.0)


# --- the monitor port's faults ----------------------------------------------------------------------

def test_monitor_silent_and_closed(pumps):
    """Pump 1's monitor goes silent, pump 2's closes its port, at the same time: every monitor
    PV INVALID when the last record is older than 20 s (the numbers disabled: status DISABLE)."""
    for p in (1, 2):
        wait_for("TURBO%d:nt20:CRC:get" % p, lambda v, s: s == 0, timeout=RECORD + 3)
        wait_raw(p, lambda v: v.startswith(b"CRC      ="))
    last = {p: read("TURBO%d:nt20:f_STATOR:get" % p)[0] for p in (1, 2)}
    pumps[1].fault("silent")
    pumps[2].fault("close")
    t0 = time.time()
    for p in (1, 2):
        wait_for("TURBO%d:age:get" % p, lambda v, s: v > 20 and s == MAJOR, timeout=30.0)
        for rec in MONITOR_PVS:
            if rec != "age:get":
                wait_for("TURBO%d:%s" % (p, rec), lambda v, s: s == INVALID, timeout=3.0)
        assert status("TURBO%d:nt20:f_STATOR:get" % p) == DISABLE_ALARM
        assert read("TURBO%d:nt20:f_STATOR:get" % p)[0] == last[p]  # the last value, INVALID
        # raw keeps the last input that brought bytes: a closed port's empty reads count not
        # as input (they reset the age before, seen in this case, T38)
        assert raw(p)[0].startswith(b"CRC      =") and raw(p)[0].endswith(b"\r\n")
        for rec in RELAY_PVS:                          # the Opta still works
            assert read("TURBO%d:%s" % (p, rec))[1] == 0
    print("monitor PVs INVALID after %.0f s" % (time.time() - t0))
    assert put("TURBO1:start:set", 1) == 0             # and the pump still runs
    wait_for("TURBO1:state:get", lambda v, s: v == ACCELERATING, timeout=3.0)
    stopped(1)
    pumps[1].clear()
    pumps[2].clear()
    for p in (1, 2):
        wait_for("TURBO%d:age:get" % p, lambda v, s: v < 10 and s == 0, timeout=40.0)
        for rec in VALID_AT_REST:
            wait_for("TURBO%d:%s" % (p, rec), lambda v, s: s == 0, timeout=3.0)


def test_record_that_does_not_parse(pumps):
    """Garbled records arrive: raw shows them, age stays low; the numbers keep their values and
    stay valid until the last whole record is older than 20 s, then they turn INVALID."""
    at_rest(1)
    pumps[1].fault("garbage")
    text = wait_raw(1, lambda v: v and not v.startswith(b"CRC"))
    t0 = time.time()
    assert read("TURBO1:nt20:CRC:get") == (18591, 0)
    for rec in NUMBERS + ["load:get"]:
        wait_for("TURBO1:" + rec, lambda v, s: s == INVALID, timeout=25.0)
    took = time.time() - t0
    print("numbers INVALID %.1f s after the first garbled record %r" % (took, text[:20]))
    assert took > 5
    assert read("TURBO1:raw:get")[1] == 0
    assert read("TURBO1:age:get")[1] == 0 and read("TURBO1:age:get")[0] < 10
    for rec in VALID_AT_REST:                                          # pump 2 is not affected
        assert read("TURBO2:" + rec)[1] == 0
    pumps[1].clear()
    wait_raw(1, lambda v: v.startswith(b"CRC"))
    for rec in VALID_AT_REST:
        wait_for("TURBO1:" + rec, lambda v, s: s == 0, timeout=2.0)


def test_log_has_only_communication_messages():
    bad = [l for l in log_lines()
           if ERROR.search(l) and not l.startswith("on error ") and not COMMUNICATION.search(l)]
    assert bad == []
