"""Acknowledgement: a set the registry marks as acknowledged ends in an alarm on the set record
when its simulator is silent, and once the fault is cleared the device has NOT executed it. The
Matsusada sets carry no acknowledgement (the CO series does not answer a set); for them the test
proves what the design promises instead: the set-point echo turns INVALID."""
import time

import pytest

import system as S
from system import reg
from conftest import baseline_ok, write_target
from test_03_write import (ECHO_LIMIT, MEASURED, RECOVER_LIMIT, WRITES, OutputOn, device_pvs, is_switch,
                           tolerance)

RETRY_LIMIT = 8.0    # a limit not yet applied is sent again every SCAN_GET (5 s), then echoed
# acknowledged by a device: a soft setting of the loop IOC is accepted by the IOC itself
ACKED = [n for n in WRITES if reg.pvs[n]["ack"] and reg.sim_of(n)[0]]
ECHOED = [n for n in WRITES if not reg.pvs[n]["ack"] and reg.sim_of(n)[0]]  # Matsusada: echo instead of answer
# A silent device: the set waits for its reply timeout (StreamDevice ReplyTimeout: 150 ms to 1 s
# in the protocol files), then the record is INVALID. The echo of a Matsusada set is read by a
# forward link right after the set: INVALID within ECHO_LIMIT.


def new_value(name):
    """A value inside the test range that differs from what the device has now."""
    spec = reg.pvs[name]
    lo, hi = spec["test"]
    rb = spec.get("readback")
    now = S.get(rb) if rb else S.get(name)
    if is_switch(name):
        return 1 - int(round(now))
    for f in (0.53, 0.29, 0.81):
        v = lo + f * (hi - lo)
        if abs(v - now) > 3 * tolerance(name):
            return v
    raise AssertionError("no test value away from %r" % now)


def unacknowledged(name, acked):
    spec = reg.pvs[name]
    device = spec["device"]
    rb = spec.get("readback")
    sim, unit = reg.sim_of(name)
    assert sim, "%s names no simulator (sim)" % name
    others = [n for n in device_pvs(device) if n not in (name, rb)]
    S.wait_for(lambda: baseline_ok(device_pvs(device)), RECOVER_LIMIT,
               lambda: "%s before the test: INVALID now: %s" % (
                   device, S.describe_invalid(device_pvs(device))))
    try:
        with OutputOn(name):
            before = S.get(rb) if rb else None
            value = new_value(name)
            with S.fault(sim, "silent", unit):
                S.put(name, value)
                if acked:
                    assert S.sevr(name) == S.INVALID, (
                        "a set to a silent device ends without alarm: %s" % S.describe([name]))
                else:
                    S.wait_for(lambda: S.sevr(rb) == S.INVALID, ECHO_LIMIT,
                               lambda: "echo INVALID after a set to a silent supply: %s"
                               % S.describe([rb, name]))
            # cleared. The device has answered again only when one of its polls came back valid
            # after the clear (T42, P97): on the vacuum Opta's port (disconnectOnReadTimeout) the
            # reply timeout of the set above closes the connection, and asyn connects again 10 ms
            # later (its reconnect timer); a write in those 10 ms is refused by asyn ("port
            # VACOPTA not connected"), is not sent, and ends INVALID/COMM. The restoring write in
            # `finally` came 2 to 3 ms after the clear (measured) and hit it. The other PVs need
            # not show it: the board's poll waits in asyn's queue through the reconnect and never
            # turns INVALID. An operator's write in that window ends the same way (T42 report).
            t_clear = time.time()
            polled = answering(scanned(others), sim, unit)
            if not polled:          # a turbopump's relay: the board's poll is the valves' device
                polled = answering(scanned([n for d in reg.devices_behind(sim, unit)
                                            for n in device_pvs(d)]), sim, unit)
            assert polled, "no polled PV of %s fails with %s" % (device, sim)
            S.wait_for(lambda: any(fresh_valid(n, t_clear) for n in polled), RECOVER_LIMIT,
                       lambda: "%s answers a poll after the fault: %s" % (device, S.describe(polled)))
            # read the read-back fresh (it may be passive)
            S.wait_for(lambda: baseline_ok(scanned(others)), RECOVER_LIMIT,
                       lambda: "%s recovers: %s" % (device, S.describe(scanned(others))))
            if rb and spec.get("role") == "ilimit":
                # the current limit is sent again every SCAN_GET while it is not applied
                # (matsusada_au20p7.db): after the fault it arrives
                S.wait_fresh(rb, time.time(), lambda v: abs(v - value) <= tolerance(name),
                             RETRY_LIMIT, "the limit %r applied by the retry after the fault"
                             % value)
            elif rb:
                S.put_field(rb, "PROC", 1)
                S.wait_for(lambda: S.sevr(rb) != S.INVALID, ECHO_LIMIT,
                           lambda: "read-back valid again: %s" % S.describe([rb]))
                assert abs(S.get(rb) - before) <= tolerance(name), (
                    "the silent device executed the set: %s was %r, set %r" % (
                        S.describe([rb]), before, value))
            # without a read-back the other PVs of the device show it (AIM:enable := 0 would
            # switch the gauge off and turn the pressure INVALID): baseline_ok above
    finally:
        t_restore = time.time()
        S.put(name, write_target(name))
    if rb and reg.pvs[rb].get("role") not in MEASURED:
        S.wait_fresh(rb, t_restore, lambda v: abs(v - write_target(name)) <= tolerance(name),
                     ECHO_LIMIT, "read-back of the restored %s" % name)
    if S.sevr(name) != S.NO_ALARM:
        # A set record is passive: it keeps the alarm of its last write until the next one, and
        # every later case that waits for this device to settle would fail on it without a fault
        # of its own (P97: one case made 44 fail). Written once more, so that the next cases find
        # the device as it is; this case fails all the same.
        found = S.describe([name])
        S.put(name, write_target(name))
        pytest.fail("after the fault: %s (written once more: %s)" % (found, S.describe([name])))
    # the restoring write is followed by its echo and switching records (forward links that run
    # after the caput has returned): the whole device is back before the next test faults it
    S.wait_for(lambda: baseline_ok(device_pvs(device)), RECOVER_LIMIT,
               lambda: "%s after the test: %s" % (device, S.describe(device_pvs(device))))


_scan = {}


def answering(names, sim, unit):
    """The PVs of a list that the simulator's silence fails (the registry's fault list): a valid
    value of one of them, processed after a moment, is a reply of the device after that moment."""
    refs = {sim, "%s:%s" % (sim, unit)} if unit is not None else {sim}
    return [n for n in names if refs & set(reg.pvs[n].get("fails_with", []))]


def fresh_valid(name, since):
    d = S.read(name)
    return d["timestamp"] > since and d["severity"] != S.INVALID


def scanned(names):
    """The PVs of a list that are processed periodically. A passive record (ToggleOutput, an echo
    of a supply that is not polled) keeps the alarm of the failed write until the next write."""
    for n in names:
        if n not in _scan:
            _scan[n] = S.field(n, "SCAN")
    return [n for n in names if _scan[n] != "Passive"]


@pytest.mark.parametrize("name", ACKED)
def test_acknowledged_set_to_silent_device_alarms_and_is_not_executed(name):
    unacknowledged(name, True)


@pytest.mark.parametrize("name", ECHOED)
def test_unanswered_set_turns_its_echo_invalid_and_is_not_executed(name):
    unacknowledged(name, False)
