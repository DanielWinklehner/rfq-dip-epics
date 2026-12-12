"""Across the two IOCs: an open interlock (since T37 the contact of IBA's interlock system on the
vacuum Opta's input I8, forced to 0 on the simulator's control port; before, a door of the old
interlock box) forces off the outputs of every supply gated by the permit, the AU supplies on the
rack IOC and the filament discharge supply on the platform IOC (through a Channel Access link),
and clears their requests. The permit latches (owner's decision, 2026-11-21): a request made while
the interlock is open is cleared at once, and when it is good again nothing switches on by itself;
the operator switches on again, and that works. While the interlock is open the output is kept
off as a state (P45): a client that writes a supply's switching record ToggleOutput directly (P28)
switches it on for a moment, and _permit:enforce switches it off again and counts it. "All HV
off" switches all AU supplies off and clears their requests. The times from an opening to the
permit and to the outputs off are measured (T37, E6)."""
import time

import pytest

import system as S
from system import reg

ILK = reg.interlock()
PERMIT = reg.role(ILK, "open")
INTERLOCK_SIM, INPUT = reg.interlock_input()   # the board and its input (T37: the vacuum Opta, i8)
SWITCH_LIMIT = 3.0     # permit -> output: OutputIntlk follows the permit by a CP link (and scans
                       # every 1 s); the switching protocol is sent at once (PRIO HIGH)
SETTLED = 2            # processings of each gate record after the interlock is good again, before the
                       # outputs are checked to have stayed off (it scans every 1 s)
ENFORCE_LIMIT = 4.0    # a direct write of ToggleOutput while the permit is lost -> output off
                       # again: the read-back of SW? (its forward link), two evaluations of
                       # _permit:enforce (scans every 1 s), the off sequence (PRIO HIGH)


def gated():
    """Devices whose output the permit gates: an output request and a gate record."""
    return [d for d in reg.devices if reg.has_role(d, "out_cmd") and reg.gate_record(d)]


GATED = gated()
ALLOFF_DEV = next(d for d, dev in reg.devices.items() if dev["class"] == "command")
ALLOFF = reg.role(ALLOFF_DEV, "cmd")
ALLOFF_SUPPLIES = [d for d in reg.devices if d != ALLOFF_DEV and any(
    s.split(":")[0] in reg.devices[ALLOFF_DEV]["simulators"] and ":" in s
    for s in reg.devices[d]["simulators"])]


def direct(device, record):
    """A record of a gated supply beside its gate (ToggleOutput, _permit:enforce): internal, no
    role; named from the gate record's prefix and found in the registry."""
    name = reg.gate_record(device).rsplit(":", 1)[0] + ":" + record
    assert name in reg.devices[device]["pvs"], name
    return name


def output_on(device):
    """The supply's real output: simulator signal <unit>.output."""
    sim, unit = reg.devices[device]["simulators"][0].split(":")
    return S.sim_value(sim, "%s.output" % unit) == 1.0


def outputs(devices):
    return {d: output_on(d) for d in devices}


def requests(devices):
    return {d: S.get(reg.role(d, "out_cmd")) for d in devices}


def switch_all_on(devices):
    for d in devices:
        S.put(reg.role(d, "out_cmd"), 1)
    S.wait_for(lambda: all(outputs(devices).values()), SWITCH_LIMIT,
               lambda: "outputs on: %s" % outputs(devices))


def gates_processed(since, times):
    """Every gate record processed `times` times after `since` (wall clock): its time stamp
    is at least times-1 scan periods (1 s) past since."""
    return all(S.read(reg.gate_record(d))["timestamp"] > since + times - 1 for d in GATED)


@pytest.fixture
def everything_off():
    yield
    if (INTERLOCK_SIM, INPUT) in S.forced:
        S.sim_release(INTERLOCK_SIM, INPUT)
    S.wait_for(lambda: S.get(PERMIT) == 0, SWITCH_LIMIT, lambda: S.describe([PERMIT]))
    for d in GATED:
        S.put(reg.role(d, "out_cmd"), 0)
    S.wait_for(lambda: not any(outputs(GATED).values()), SWITCH_LIMIT,
               lambda: "outputs off after the test: %s" % outputs(GATED))


def test_registry_has_the_gated_supplies():
    assert len(GATED) == 5, GATED              # four AU supplies, the REK
    assert {reg.devices[d]["ioc"] for d in GATED} == set(reg.iocs)   # both IOCs
    assert len(ALLOFF_SUPPLIES) == 4, ALLOFF_SUPPLIES


def test_open_interlock_switches_off_and_latches(everything_off):
    switch_all_on(GATED)
    S.sim_set(INTERLOCK_SIM, INPUT, 0)                     # the interlock open
    S.wait_for(lambda: S.get(PERMIT) == 1, SWITCH_LIMIT, lambda: S.describe([PERMIT]))
    S.wait_for(lambda: not any(outputs(GATED).values()), SWITCH_LIMIT,
               lambda: "outputs forced off by the open interlock: %s" % outputs(GATED))
    S.wait_for(lambda: not any(requests(GATED).values()), SWITCH_LIMIT,
               lambda: "requests cleared by the open interlock: %s" % requests(GATED))
    for d in GATED:
        st = reg.role(d, "status")
        S.wait_for(lambda: S.get(st) == 0, SWITCH_LIMIT, lambda: S.describe([st]))
    # a request while the interlock is open is cleared at once and switches nothing
    for d in GATED:
        S.put(reg.role(d, "out_cmd"), 1)
    S.wait_for(lambda: not any(requests(GATED).values()), SWITCH_LIMIT,
               lambda: "requests made while the interlock is open, cleared: %s" % requests(GATED))
    assert not any(outputs(GATED).values()), outputs(GATED)
    # a direct write of the switching record while the interlock is open (P28): on for a moment, off
    # again by _permit:enforce, which counts it (P45)
    counts = {d: S.get(direct(d, "_permit:enforce")) for d in GATED}
    t0 = time.monotonic()
    for d in GATED:
        S.put(direct(d, "ToggleOutput"), 1)
    S.wait_for(lambda: all(outputs(GATED).values()), 1.0,
               lambda: "outputs on by a direct write: %s" % outputs(GATED))
    S.wait_for(lambda: not any(outputs(GATED).values()), ENFORCE_LIMIT - (time.monotonic() - t0),
               lambda: "outputs off again while the interlock is open: %s" % outputs(GATED))
    after = {d: S.get(direct(d, "_permit:enforce")) for d in GATED}
    assert after == {d: n + 1 for d, n in counts.items()}, (counts, after)
    assert not any(requests(GATED).values()), requests(GATED)
    S.sim_set(INTERLOCK_SIM, INPUT, 1)                     # the interlock good again
    S.sim_release(INTERLOCK_SIM, INPUT)
    S.wait_for(lambda: S.get(PERMIT) == 0, SWITCH_LIMIT, lambda: S.describe([PERMIT]))
    closed = time.time()
    S.wait_for(lambda: gates_processed(closed, SETTLED), SWITCH_LIMIT + SETTLED,
               lambda: "gate records processed after the interlock is good again: %s" % S.describe(
                   [reg.gate_record(d) for d in GATED]))
    assert not any(outputs(GATED).values()), "an output came back by itself: %s" % outputs(GATED)
    assert not any(requests(GATED).values()), requests(GATED)
    switch_all_on(GATED)                                  # the operator switches on again


def test_all_hv_off_switches_all_off_and_clears_the_requests(everything_off):
    switch_all_on(ALLOFF_SUPPLIES)
    S.put(ALLOFF, 1)
    S.wait_for(lambda: not any(outputs(ALLOFF_SUPPLIES).values()), SWITCH_LIMIT,
               lambda: "every AU output off: %s" % outputs(ALLOFF_SUPPLIES))
    for d in ALLOFF_SUPPLIES:
        assert S.get(reg.role(d, "out_cmd")) == 0, "%s: request cleared" % d
    S.wait_for(lambda: S.get(ALLOFF) == 0, SWITCH_LIMIT, lambda: "%s back to 0: %s" % (
        ALLOFF, S.describe([ALLOFF])))
    assert S.sevr(ALLOFF) == S.NO_ALARM


# --- the times of an opening (T37, E6) -----------------------------------------------------------

OPENINGS = 8           # openings measured, each at another phase against the board's poll
PERMIT_LIMIT = 1.2     # s from the input's change to interlock_open 1: one poll of the board
                       # (VACOPTA:data, 0.5 s) and its reply; interlock_open is worked out after
                       # each poll (interlock_input.db)
OFF_LIMIT = 3.0        # s to the output off: the permit, then the supply's gate by its CP links and
                       # the switching protocol (PRIO HIGH); the REK through a Channel Access link


def test_time_from_an_opening_to_the_permit_and_to_the_outputs_off(everything_off, capsys):
    """Seconds from the input's change at the board (forced on the simulator's control port) to
    interlock_open 1 (its time stamp in the IOC) and to the output off at the simulator (read
    every 20 ms), for one AU supply on the rack IOC and the REK on the platform IOC. Written to
    emulation/build/interlock-times.md."""
    rack = reg.devices[ILK]["ioc"]
    chosen = [next(d for d in GATED if reg.devices[d]["ioc"] == rack),
              next(d for d in GATED if reg.devices[d]["ioc"] != rack)]
    rows = []
    for i in range(OPENINGS):
        switch_all_on(chosen)
        time.sleep(0.5 * i / OPENINGS)           # another phase against the poll each time
        t0 = time.time()
        S.sim_set(INTERLOCK_SIM, INPUT, 0)
        off = {}
        while len(off) < len(chosen) and time.time() - t0 < OFF_LIMIT + 1:
            for d in chosen:
                if d not in off and not output_on(d):
                    off[d] = time.time() - t0
            time.sleep(0.02)
        S.wait_for(lambda: S.get(PERMIT) == 1, PERMIT_LIMIT, lambda: S.describe([PERMIT]))
        permit = S.read(PERMIT)["timestamp"] - t0
        rows.append((permit, [off.get(d) for d in chosen]))
        S.sim_release(INTERLOCK_SIM, INPUT)
        S.wait_for(lambda: S.get(PERMIT) == 0, SWITCH_LIMIT, lambda: S.describe([PERMIT]))
    lines = ["| opening | interlock_open 1 | %s |" % " | ".join("%s off" % d for d in chosen),
             "|---|---|" + "---|" * len(chosen)]
    lines += ["| %d | %.2f s | %s |" % (n, p, " | ".join("-" if o is None else "%.2f s" % o for o in offs))
              for n, (p, offs) in enumerate(rows, 1)]
    cols = [[r[0] for r in rows]] + [[r[1][k] for r in rows if r[1][k] is not None] for k in range(len(chosen))]
    lines.append("| min / max | %s |" % " | ".join("%.2f / %.2f s" % (min(c), max(c)) for c in cols))
    text = "Input %s of %s forced to 0, %d openings:\n\n%s\n" % (INPUT, INTERLOCK_SIM, OPENINGS, "\n".join(lines))
    (S.BUILD / "interlock-times.md").write_text(text)
    S.report(text, capsys)
    assert all(None not in offs for _, offs in rows), rows
    assert max(cols[0]) <= PERMIT_LIMIT, rows
    assert max(max(c) for c in cols[1:]) <= OFF_LIMIT, rows


# --- the board that holds the input not read (T37, E6) -------------------------------------------

LOST_LIMIT = 4.0       # s from the fault to interlock_open INVALID: the next poll (0.5 s) runs into
                       # the reply timeout (1 s) or finds the connection gone
BACK_LIMIT = 30.0      # s from the clear to interlock_open valid again: a board gone (a connect
                       # refused) is tried again by asyn every 20 s (T36), then a poll
MODES = ["silent", "close", "down", "restart"]


@pytest.mark.parametrize("mode", MODES)
def test_board_not_read_switches_off_and_latches(everything_off, mode, capsys):
    """While the board that holds the input is not read (silent, its connection closed, gone from
    the network, restarted: gone, its relays released, back) interlock_open is INVALID and every
    gated output goes off, its request cleared: the safe direction. When the board answers again
    with the contact closed, interlock_open is 0 without alarm and nothing switches on by itself.
    Times reported and written to emulation/build/interlock-lost.md."""
    switch_all_on(GATED)
    c = S.control(INTERLOCK_SIM)
    t0 = time.monotonic()
    c.fault("down" if mode == "restart" else mode)
    try:
        S.wait_for(lambda: S.sevr(PERMIT) == S.INVALID, LOST_LIMIT, lambda: S.describe([PERMIT]))
        invalid = time.monotonic() - t0
        S.wait_for(lambda: not any(outputs(GATED).values()), LOST_LIMIT + SWITCH_LIMIT,
                   lambda: "outputs off while the board is not read: %s" % outputs(GATED))
        off = time.monotonic() - t0
        S.wait_for(lambda: not any(requests(GATED).values()), SWITCH_LIMIT,
                   lambda: "requests cleared: %s" % requests(GATED))
        if mode == "restart":
            time.sleep(2.0)
            c.fault("trip")                       # it starts again: every relay released
    finally:
        c.clear()
    t1 = time.monotonic()
    S.wait_for(lambda: S.sevr(PERMIT) == S.NO_ALARM and S.get(PERMIT) == 0, BACK_LIMIT,
               lambda: "the permit back: %s" % S.describe([PERMIT]))
    back = time.monotonic() - t1
    valid = time.time()
    S.wait_for(lambda: gates_processed(valid, SETTLED), SWITCH_LIMIT + SETTLED,
               lambda: "gate records processed after the permit came back: %s" % S.describe(
                   [reg.gate_record(d) for d in GATED]))
    assert not any(outputs(GATED).values()), "an output came back by itself: %s" % outputs(GATED)
    assert not any(requests(GATED).values()), requests(GATED)
    line = "| %s | %.1f s | %.1f s | %.1f s |" % (mode, invalid, off, back)
    path = S.BUILD / "interlock-lost.md"
    head = ("Board %s not read: seconds from the fault to interlock_open INVALID, to every gated "
            "output off, and from the clear to interlock_open 0 without alarm\n\n"
            "| fault | INVALID | outputs off | back |\n|---|---|---|---|\n" % INTERLOCK_SIM)
    text = (path.read_text() if mode != MODES[0] and path.exists() else head) + line + "\n"
    path.write_text(text)
    S.report(line, capsys)
