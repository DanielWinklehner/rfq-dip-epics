"""sequence.db with the service mist2seq, run as on the rack server (python -m mist2seq --config
config/mist2.yaml), against soft records in place of the devices (standin.db). What the records
say without the service (the watchdog, the state never "running", a start request cleared), the
service's records over real Channel Access (long strings, the put with completion), a kill and a
restart of the service in the middle of a run, SIGTERM.

    emulation/devtest/run.sh emulation/devtest/sequence

The tests run in this order and share the IOC (its records are not reset between them).
"""
import os
import signal
import subprocess
import sys
import time

import epics
import pytest

P = "SEQ-VACSTART"
WATCHDOG = 3.0           # sequence.db's default
SERVICE_DIR = "/repo/sequences"
LOG = os.path.join(os.environ.get("DEVTEST_BUILD", "/tmp"), "mist2seq.log")


def get(name, as_string=False):
    value = epics.caget(name, as_string=as_string, timeout=3, use_monitor=False)
    assert value is not None, "no answer from %s" % name
    return value


def sevr(name):
    return epics.caget(name + ".SEVR", timeout=3, use_monitor=False)


def text(suffix):
    return get("%s:%s.VAL$" % (P, suffix), as_string=True)


def put(name, value):
    assert epics.caput(name, value, wait=True, timeout=3) == 1


def wait_for(cond, timeout, what):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return time.monotonic()
        time.sleep(0.05)
    raise AssertionError("not within %g s: %s" % (timeout, what() if callable(what) else what))


def state():
    return get(P + ":state:get", as_string=True)


class Service:
    def __init__(self):
        self.log = open(LOG, "a")
        self.proc = subprocess.Popen([sys.executable, "-m", "mist2seq", "--config", "config/mist2.yaml"],
                                     cwd=SERVICE_DIR, stdout=self.log, stderr=subprocess.STDOUT)
        wait_for(lambda: get(P + ":service:get") == 1, 15, "service:get 1 after the service's start")

    def end(self, sig):
        self.proc.send_signal(sig)
        self.proc.wait(10)
        self.log.close()
        # the next service is seen alive only by its own count: wait for the watchdog first
        wait_for(lambda: get(P + ":service:get") == 0, WATCHDOG + 1.0, "service:get 0 after the end")
        return self.proc.returncode


@pytest.fixture(scope="module", autouse=True)
def rest():
    yield
    for name in ("TIC:backing:start:set", "VALVE:s1:set"):
        epics.caput(name, 0, wait=True, timeout=3)


def test_without_the_service_not_alive_and_a_start_is_cleared():
    assert get(P + ":service:get") == 0 and sevr(P + ":service:get") == 2       # MAJOR
    assert state() == "idle"
    for request in ("start", "abort", "confirm", "clear"):
        put("%s:%s:set" % (P, request), 1)
        t0 = time.monotonic()
        t = wait_for(lambda: get("%s:%s:set" % (P, request)) == 0, 1.0, "%s:set cleared without the service" % request)
        print("%s:set cleared %.2f s after the write" % (request, t - t0))
    assert get("TIC:backing:start:set") == 0
    assert get(P + ":s1:state:get", as_string=True) == "not used"
    # the long strings start with words, never empty (an empty one reaches the GUI as no value)
    assert (text("wait:get"), text("reason:get")) == ("nothing", "none")
    assert text("switches:get") == "not known: the service has not written it"


def test_the_service_writes_its_records():
    service = Service()
    try:
        wait_for(lambda: get(P + ":steps:get") == 9, 5, "steps:get 9")
        assert get(P + ":s1:name", as_string=True) == "Backing pump on"
        assert get(P + ":s7:name", as_string=True) == "Start big turbopump at its controller"
        assert get(P + ":s10:name", as_string=True) == ""
        assert get(P + ":s9:state:get", as_string=True) == "pending"
        assert get(P + ":s10:state:get", as_string=True) == "not used"
        switches = text("switches:get")
        assert len(switches) > 40 and switches.count("\n") == 3, switches
        assert "3 Foreline valve open: VALVE:s1:set := 1" in switches
        assert state() == "idle" and sevr(P + ":state:get") == 0
    finally:
        assert service.end(signal.SIGTERM) == 0


def test_a_start_refused_with_its_reason_over_channel_access():
    service = Service()
    try:
        put("VALVE:s3:set", 1)
        put(P + ":start:set", 1)
        wait_for(lambda: get(P + ":start:set") == 0, 2, "the refused start cleared")
        wait_for(lambda: "vent valve request not closed" in text("reason:get"), 2, lambda: text("reason:get"))
        assert state() == "idle"
        assert get("TIC:backing:start:set") == 0
    finally:
        put("VALVE:s3:set", 0)
        assert service.end(signal.SIGTERM) == 0


def test_the_service_killed_in_a_run_and_started_again():
    service = Service()
    put(P + ":start:set", 1)
    wait_for(lambda: get("TIC:backing:start:set") == 1, 3, "the backing pump's request written")
    put("TIC:backing:state:get", 4)                           # the TIC's state On, as the device
    wait_for(lambda: get(P + ":step:get") == 2, 3, "step 2")
    assert state() == "running" and get(P + ":s2:state:get", as_string=True) == "running"
    wait_for(lambda: "PRESSURE:foreline:getpressure < 0.1" in text("wait:get"), 2, lambda: text("wait:get"))
    t0 = time.monotonic()
    service.end(signal.SIGKILL)
    t = wait_for(lambda: state() == "no service", WATCHDOG + 1.0, "state no service")
    print("state 'no service' %.2f s after the kill (watchdog %g s)" % (t - t0, WATCHDOG))
    assert sevr(P + ":state:get") == 2
    assert get(P + ":s2:state:get", as_string=True) == "failed"
    assert get(P + ":s1:state:get", as_string=True) == "done"
    put(P + ":start:set", 1)
    wait_for(lambda: get(P + ":start:set") == 0, 1.0, "start cleared without the service")
    again = Service()
    try:
        wait_for(lambda: state() == "stopped", 3, state)
        assert "service restarted while step 2 ran" in text("reason:get")
        assert get(P + ":s2:state:get", as_string=True) == "failed"
        put("PRESSURE:foreline:getpressure", 0.01)
        time.sleep(2)
        assert get("VALVE:s1:set") == 0, "the restarted service went on"
        # the operator puts the stop away: idle without alarm, the steps pending, nothing written
        writes = [get(pv) for pv in ("TIC:backing:start:set", "VALVE:s1:set", "TIC:turbo:start:set", "TIC:gauge2:on:set")]
        put(P + ":clear:set", 1)
        wait_for(lambda: get(P + ":clear:set") == 0, 2, "clear:set cleared by the service")
        wait_for(lambda: state() == "idle", 2, state)
        assert sevr(P + ":state:get") == 0
        assert get(P + ":step:get") == 0 and get(P + ":step:name", as_string=True) == ""
        assert [get(P + ":s%d:state:get" % n, as_string=True) for n in (1, 2, 9)] == ["pending"] * 3
        assert (text("reason:get"), text("wait:get")) == ("none", "nothing")
        assert get(P + ":elapsed:get") == 0 and get(P + ":limit:get") == 0
        assert [get(pv) for pv in ("TIC:backing:start:set", "VALVE:s1:set", "TIC:turbo:start:set", "TIC:gauge2:on:set")] == writes
    finally:
        assert again.end(signal.SIGTERM) == 0


def test_sigterm_in_a_run_ends_as_an_abort():
    put("TIC:backing:start:set", 0)
    put("TIC:backing:start:get", 0)
    put("TIC:backing:state:get", 0)
    put("PRESSURE:foreline:getpressure", 769)
    service = Service()
    put(P + ":start:set", 1)
    wait_for(lambda: get("TIC:backing:start:set") == 1, 3, "the backing pump's request written")
    assert service.end(signal.SIGTERM) == 0
    assert state() == "aborted"
    assert "service stopped at step 1" in text("reason:get")
    assert sevr(P + ":state:get") == 0
