"""The start of the vacuum system as one sequence (T39) in the full emulation: the service seq
(sequences/mist2seq) with the repository's configuration, the rack IOC's records (sequence.db),
the TIC, the INFICON and the vacuum Opta simulated. The plant model does not know the cart's
pumps, so the gauges' pressures are forced on their simulators' control ports, step by step.

Proves: the whole start, each request reaching its simulator when its condition holds and not
before; the prompt for the big turbopump and the operator's done; a stop by a real time limit
(the shortest, 10 s, step 1: the backing pump's state held Off on the simulator); a stop by a
refusal of the IOC with the IOC's words in the reason (the cart's turbopump refused while the
backing pump is not On); an abort; nothing written after a stop or an abort (the simulators'
counters); a stop put away by the operator's clear (idle, no alarm, nothing written); a start
refused while a pump runs. The station is left as the suite found it.

The sequence's PVs come from the registry (the device of class sequence); the PVs of its steps
from its configuration file (sequences/config/mist2.yaml), read with the service's own reader."""
import sys
import time

import pytest

import system as S
from system import reg

sys.path.insert(0, str(S.REPO / "sequences"))
from mist2seq.config import load  # noqa: E402

SEQ_DEV = next(d for d, dev in reg.devices.items() if dev["class"] == "sequence")
R = reg.devices[SEQ_DEV]["roles"]
CONFIG = load(str(S.REPO / "sequences" / "config" / "mist2.yaml"))
SEQ = next(s for s in CONFIG.sequences if R["state"].startswith(s.prefix + ":"))
PUTS = [s.put.pv for s in SEQ.steps if s.put]
BACKING_REQ, VALVE_REQ, TURBO_REQ, AIM_REQ = PUTS
TIC = reg.sim_of(BACKING_REQ)[0]
OPTA = reg.sim_of(VALVE_REQ)[0]
VGC = reg.sim_of(SEQ.steps[1].until[0].pv)[0]
TIC_DEV = next(d for d in reg.devices_behind(TIC) if reg.devices[d]["channels"].get("turbo"))
CH = {c: ch["roles"] for c, ch in reg.devices[TIC_DEV]["channels"].items()}
APG = CH["gauge1"]["p"]
FORELINE = next(reg.role(d, "p") for d in reg.devices_behind(VGC) if reg.has_role(d, "p"))
TURBO_STATE, TURBO_RUN, ATSPEED = CH["turbo"]["state"], CH["turbo"]["run_state"], CH["turbo"]["atspeed"]
BACKING_STATE, BACKING_RUN = CH["backing"]["state"], CH["backing"]["run_state"]
AIM_ON = CH["gauge2"]["enable_state"]
TURBO_HOLD = TURBO_REQ.replace("start:set", "_started")     # tic_control.db: the start's hold
VALVE_CH = next(ch["roles"] for ch in reg.devices[reg.pvs[VALVE_REQ]["device"]]["channels"].values()
                if ch["roles"].get("cmd") == VALVE_REQ)
ECHO = 6.0           # s: the TIC's pumps read every 2 s, its gauges and the INFICON every 1 s
STEP = 4.0           # s: a condition read by the IOC (<= 2 s) and the service's cycle (0.2 s)
QUIET = 5.0          # s: watched for writes that must not come


def state():
    return S.get(R["state"], as_string=True)


def step():
    return int(S.get(R["step"]))


def _long(name):
    import epics
    value = epics.caget(name + ".VAL$", as_string=True, use_monitor=False, timeout=3.0)
    assert value is not None, name
    return value


def tic_commands():
    return S.sim_value(TIC, "commands")


def relay(channel="s1"):
    return S.sim_value(OPTA, channel)


def force(sim, signal, value):
    S.sim_set(sim, signal, value)


def pressures(foreline=None, apg=None):
    if foreline is not None:
        force(VGC, "pressure", foreline)
    if apg is not None:
        force(TIC, "g1.pressure", apg)
    S.wait_for(lambda: (foreline is None or abs(S.get(FORELINE) - foreline) <= 0.02 * foreline)
               and (apg is None or abs(S.get(APG) - apg) <= 0.05 * apg + 1e-9), ECHO,
               lambda: S.describe([FORELINE, APG]))


def at_step(n, timeout=STEP):
    S.wait_for(lambda: step() == n and state() in ("running", "waiting for the operator"), timeout,
               lambda: "step %d: %s; %s" % (n, S.describe([R["state"], R["step"]]), _long(R["reason"])))


def press(role):
    S.put(R[role], 1)
    S.wait_for(lambda: S.get(R[role]) == 0, 2.0, "%s cleared by the service" % R[role])


def cut_short(speed, words):
    S.sim_set(TIC, "turbo.speed", speed)
    S.sim_release(TIC, "turbo.speed")
    S.wait_for(lambda: S.get(TURBO_STATE, as_string=True) == words, ECHO,
               lambda: S.describe([TURBO_STATE]))


def quiet(what, before):
    """Nothing more is written for QUIET seconds: the TIC's command counter and the valve relay."""
    time.sleep(QUIET)
    assert (tic_commands(), relay()) == before, "written after %s: %s -> %s" % (what, before, (tic_commands(), relay()))


def to_rest():
    """Both cart pumps off, the AIM off, the foreline valve closed, the gauges at atmosphere
    (forced), nothing of the TIC held but the pressures. A sequence still running (a test that
    failed in the middle) is aborted first."""
    if state() in ("running", "waiting for the operator"):
        press("abort_cmd")
        S.wait_for(lambda: state() == "aborted", 2.0, state)
    for sig in ("backing.state", "turbo.speed"):
        if (TIC, sig) in S.forced:
            S.sim_release(TIC, sig)
    if S.get(AIM_REQ) != 0 or S.get(AIM_ON) != 0:
        S.put(AIM_REQ, 0)
    if S.get(VALVE_REQ) != 0:
        S.put(VALVE_REQ, 0)
    if S.get(TURBO_REQ) != 0 or S.get(TURBO_RUN) != 0:
        S.put(TURBO_REQ, 0)
    if S.get(TURBO_STATE, as_string=True) != "Stopped":
        cut_short(0.0, "Stopped")
    if S.get(BACKING_REQ) != 0 or S.get(BACKING_RUN) != 0:
        # the IOC holds an acknowledged turbopump start for HOLD_S (10 s) against a backing stop
        S.wait_for(lambda: S.get(TURBO_HOLD) == 0, 12.0, "the turbopump start's hold over")
        S.put(BACKING_REQ, 0)
    pressures(foreline=769.0, apg=750.0)
    S.wait_for(lambda: all(S.get(pv) == 0 for pv in (BACKING_RUN, TURBO_RUN, AIM_ON))
               and S.get(VALVE_CH["position"], as_string=True) == "closed"
               and S.get(VALVE_CH["agree"], as_string=True) == "agrees", ECHO,
               lambda: S.describe([BACKING_RUN, TURBO_RUN, AIM_ON,
                                   VALVE_CH["position"], VALVE_CH["agree"]]))
    assert state() not in ("running", "waiting for the operator")


@pytest.fixture(scope="module")
def station():
    """The station as the suite found it (both pumps running, the AIM on, the valve as found),
    and put back afterwards."""
    S.wait_for(lambda: S.get(R["service"]) == 1, 30.0, "the sequence service alive")
    found = {pv: S.get(pv) for pv in (BACKING_REQ, TURBO_REQ, AIM_REQ, VALVE_REQ)}
    yield
    if state() in ("running", "waiting for the operator"):
        press("abort_cmd")
    S.clear_everything()
    pressures(apg=5e-3)
    S.sim_release(TIC, "g1.pressure")
    S.sim_release(VGC, "pressure")
    if found[BACKING_REQ] and S.get(BACKING_RUN) != 1:
        S.put(BACKING_REQ, 1)
        S.wait_for(lambda: S.get(BACKING_STATE, as_string=True) == "On", ECHO, "backing On")
    if found[TURBO_REQ] and S.get(TURBO_RUN) != 1:
        S.put(TURBO_REQ, 1)
    if found[TURBO_REQ] and S.get(ATSPEED) != 1:
        cut_short(100.0, "Running")
    S.wait_for(lambda: S.get(APG) <= 1e-2, ECHO, lambda: S.describe([APG]))
    if found[AIM_REQ] and S.get(AIM_ON) != 1:
        S.put(AIM_REQ, 1)
    if S.get(VALVE_REQ) != found[VALVE_REQ]:
        S.put(VALVE_REQ, found[VALVE_REQ])
    for pv, value in found.items():
        S.wait_for(lambda: S.get(pv) == value and S.sevr(pv) == S.NO_ALARM, ECHO, lambda: S.describe([pv]))


def test_whole_start(station):
    to_rest()
    sent = tic_commands()
    press("start_cmd")
    # 1: the backing pump's request reaches the TIC
    S.wait_for(lambda: S.sim_value(TIC, "backing.state") == 4, ECHO, "the TIC's backing pump on")
    assert tic_commands() == sent + 1
    at_step(2, ECHO)
    S.wait_for(lambda: FORELINE + " < 0.1" in _long(R["wait"]), 2.0, lambda: _long(R["wait"]))
    # 2, 3: the valve not before the foreline is below 0.1 torr
    pressures(foreline=0.2)
    time.sleep(STEP)
    assert relay() == 0, "the foreline valve opened above 0.1 torr"
    pressures(foreline=0.05)
    S.wait_for(lambda: relay() == 1, STEP, "the foreline valve's relay on")
    at_step(4, ECHO)
    # 4, 5: the turbopump not before both gauges are below 5 torr
    pressures(foreline=1.0)
    time.sleep(STEP)
    assert S.sim_value(TIC, "turbo.state") == 0 and tic_commands() == sent + 1, "turbopump started with the APG at 750 torr"
    pressures(apg=3.0)
    S.wait_for(lambda: tic_commands() == sent + 2, STEP, "the turbopump's start sent")
    at_step(5, ECHO)
    S.wait_for(lambda: S.get(TURBO_RUN) == 1, ECHO, "the turbopump runs")
    cut_short(100.0, "Running")
    at_step(6, ECHO)
    # 6, 7: the prompt; only the operator's done ends it
    pressures(apg=5e-3)
    at_step(7, STEP)
    S.wait_for(lambda: state() == "waiting for the operator", 2.0, state)
    assert S.get(R["step_name"], as_string=True) == "Start big turbopump at its controller"
    time.sleep(QUIET)
    assert step() == 7 and state() == "waiting for the operator"
    press("confirm_cmd")
    at_step(8, 2.0)
    assert state() == "running"
    # 8, 9: the AIM not before the APG is below 1e-4 torr
    pressures(apg=2e-4)
    time.sleep(STEP)
    assert tic_commands() == sent + 2 and S.get(AIM_ON) == 0, "the AIM on above 1e-4 torr"
    pressures(apg=7.5e-5)
    S.wait_for(lambda: state() == "done", 2 * ECHO, lambda: "%s; %s" % (state(), _long(R["reason"])))
    assert tic_commands() == sent + 3
    assert S.get(AIM_ON) == 1
    slots = [ch["roles"]["state"] for c, ch in sorted(reg.devices[SEQ_DEV]["channels"].items(), key=lambda kv: int(kv[0][1:]))]
    words = [S.get(pv, as_string=True) for pv in slots]
    assert words == ["done"] * len(SEQ.steps) + ["not used"] * (len(slots) - len(SEQ.steps)), words
    assert S.sevr(R["state"]) == S.NO_ALARM


def test_stop_by_the_time_limit_of_step_1(station):
    to_rest()
    limit = SEQ.steps[0].limit
    force(TIC, "backing.state", 0)          # the backing pump does not come on
    t0 = time.monotonic()
    press("start_cmd")
    S.wait_for(lambda: state() == "stopped", limit + 3.0, state)
    took = time.monotonic() - t0
    assert limit <= took <= limit + 2.0, took
    reason = _long(R["reason"])
    assert reason.startswith("step 1 Backing pump on: time limit %g s passed" % limit), reason
    assert S.sevr(R["state"]) == S.MAJOR
    assert S.get(reg.devices[SEQ_DEV]["channels"]["s1"]["roles"]["state"], as_string=True) == "failed"
    before = (tic_commands(), relay())
    S.sim_release(TIC, "backing.state")     # the pump comes on now: nothing more is sent
    pressures(foreline=0.05)
    quiet("the stop", before)
    # the operator puts the stop away: idle, no alarm, the steps pending, nothing written
    press("clear_cmd")
    S.wait_for(lambda: state() == "idle", 2.0, state)
    assert S.sevr(R["state"]) == S.NO_ALARM
    assert step() == 0 and _long(R["reason"]) == "none"
    assert S.get(reg.devices[SEQ_DEV]["channels"]["s1"]["roles"]["state"], as_string=True) == "pending"
    quiet("the clear", before)
    S.report("stop by the time limit: %.1f s after the start (limit %g s); reason: %s" % (took, limit, reason))


def test_stop_by_a_refusal_of_the_ioc(station):
    to_rest()
    press("start_cmd")
    at_step(2, ECHO)
    pressures(foreline=0.05)
    at_step(4, ECHO)
    pressures(foreline=1.0)
    force(TIC, "backing.state", 2)          # the backing pump going off: not On for the IOC
    S.wait_for(lambda: S.get(BACKING_STATE, as_string=True) != "On", ECHO, "backing not On")
    sent = tic_commands()
    pressures(apg=3.0)                      # step 4 holds: step 5 writes the turbopump's start
    S.wait_for(lambda: state() == "stopped", 4.0, lambda: "%s; %s" % (state(), _long(R["reason"])))
    reason = _long(R["reason"])
    assert reason.startswith("step 5 Cart turbopump on: request not accepted: TIC:turbo:start:set := 1"), reason
    assert CH["turbo"]["result"] + ": Refused: backing not on" in reason, reason
    assert tic_commands() == sent, "the refused start reached the TIC"
    assert S.sim_value(TIC, "turbo.state") == 0
    before = (tic_commands(), relay())
    S.sim_release(TIC, "backing.state")
    quiet("the stop", before)
    S.report("stop by a refusal: %s" % reason)


def test_start_refused_while_a_pump_runs(station):
    to_rest()
    S.put(BACKING_REQ, 1)
    S.wait_for(lambda: S.get(BACKING_RUN) == 1, ECHO, "the backing pump runs")
    sent = tic_commands()
    press("start_cmd")
    S.wait_for(lambda: _long(R["reason"]).startswith("start refused: backing pump not off"), 2.0,
               lambda: _long(R["reason"]))
    assert state() not in ("running", "waiting for the operator")
    time.sleep(2.0)
    assert tic_commands() == sent


def test_abort(station):
    """Last: it leaves the sequence aborted, without alarm."""
    to_rest()
    press("start_cmd")
    at_step(2, ECHO)
    press("abort_cmd")
    S.wait_for(lambda: state() == "aborted", 1.0, state)
    assert "aborted by the operator at step 2" in _long(R["reason"])
    before = (tic_commands(), relay())
    pressures(foreline=0.05)
    quiet("the abort", before)
    assert S.sevr(R["state"]) == S.NO_ALARM
