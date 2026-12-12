"""The vacuum Opta (T34) in the full emulation: the relay expansion lost and back (e1), and the
foreline valve's position switches (valve_position.db) with the valve's request: at its end, in
travel, both pressed (fault), stuck (a disagreement after the travel time, not before). The
interlock's input on the Opta itself (T37) stays valid while the expansion is lost. The
valves' and turbopumps' writes and read-backs are tested with every other request in test_03 and
test_04, the board's restart in test_05 (trip), the first contact in test_11.

The device and its PVs come from the registry: the device with the role `expansion`, its channel
with the role `position`. The simulator's switches are forced over its control port and released
by the suite's clean-up."""
import time

import pytest

import system as S
from system import reg

DEVICE = next(d for d in reg.devices if reg.has_role(d, "expansion"))
EXPANSION = reg.role(DEVICE, "expansion")
CHECK = reg.role(DEVICE, "channels_check")
CHANNEL, ROLES = next((c, ch["roles"]) for c, ch in reg.devices[DEVICE]["channels"].items()
                      if "position" in ch["roles"])
SIM = reg.sim_of(ROLES["cmd"])[0]
SWITCHES = [ROLES[r] for r in ("closed_end", "open_end", "position", "agree")]
READBACKS = [ch["roles"]["state"] for ch in reg.devices[DEVICE]["channels"].values() if "state" in ch["roles"]]
PUMP_RB = next(reg.role(d, "run_state") for d in reg.devices_behind(SIM) if reg.has_role(d, "run_state"))
CLOSED, OPEN, MOVING, FAULT = range(4)
AGREES, TRAVELLING, DISAGREES = range(3)
ILK = reg.interlock()
PERMIT = [reg.role(ILK, "open")] + [ch["roles"]["state"] for ch in reg.devices[ILK]["channels"].values()]
LIMIT = 4.0            # s: the array every 0.5 s, the simulator's travel 1 s (rack.yaml, ASSUMED)


def travel():
    """The IOC's travel time: the HIGH field of the request's timer (valve_position.db)."""
    return float(S.field(ROLES["agree"].replace("agree:get", "_travel"), "HIGH"))


def at(position, agree=AGREES):
    S.wait_for(lambda: S.get(ROLES["position"]) == position and S.get(ROLES["agree"]) == agree and
               S.sevr(ROLES["position"]) != S.INVALID and S.sevr(ROLES["agree"]) != S.INVALID,
               LIMIT, lambda: S.describe(SWITCHES))


@pytest.fixture
def valve():
    """The foreline valve closed and at rest before and after, every forced signal released."""
    S.put(ROLES["cmd"], 0)
    at(CLOSED)
    yield
    for signal in ("e1", "x1", "x2"):
        S.sim_release(SIM, signal)
    S.put(ROLES["cmd"], 0)
    at(CLOSED)


def test_the_board_at_rest(valve):
    assert (S.get(EXPANSION), S.sevr(EXPANSION)) == (1, S.NO_ALARM), S.describe([EXPANSION])
    assert (S.get(CHECK), S.sevr(CHECK)) == (1, S.NO_ALARM), S.describe([CHECK])     # 1: as expected
    assert [S.get(n) for n in SWITCHES] == [1, 0, CLOSED, AGREES], S.describe(SWITCHES)
    assert all(S.sevr(n) == S.NO_ALARM for n in SWITCHES), S.describe(SWITCHES)


def test_the_valve_moves_and_its_switches_follow(valve):
    S.put(ROLES["cmd"], 1)
    at(OPEN)
    assert (S.get(ROLES["closed_end"]), S.get(ROLES["open_end"])) == (0, 1)
    S.sim_set(SIM, "x1", 1)                                   # both pressed
    S.wait_for(lambda: S.get(ROLES["position"]) == FAULT and S.sevr(ROLES["position"]) == S.MAJOR,
               LIMIT, lambda: S.describe(SWITCHES))
    S.sim_release(SIM, "x1")
    at(OPEN)


def test_a_stuck_valve_disagrees_after_the_travel_time_and_not_before(valve):
    S.sim_set(SIM, "x1", 1)                                   # stuck at its closed end
    S.sim_set(SIM, "x2", 0)
    t0 = time.monotonic()
    S.put(ROLES["cmd"], 1)
    while time.monotonic() - t0 < travel() - 0.5:
        assert (S.get(ROLES["agree"]), S.sevr(ROLES["agree"])) == (TRAVELLING, S.NO_ALARM), S.describe(SWITCHES)
        time.sleep(0.2)
    S.wait_for(lambda: S.get(ROLES["agree"]) == DISAGREES and S.sevr(ROLES["agree"]) == S.MAJOR,
               2.0, lambda: S.describe(SWITCHES))
    S.sim_release(SIM, "x1")
    S.sim_release(SIM, "x2")
    at(OPEN)


def test_the_expansion_lost_and_back(valve):
    S.put(ROLES["cmd"], 1)
    at(OPEN)
    S.sim_set(SIM, "e1", 0)
    S.wait_for(lambda: S.get(EXPANSION) == 0 and S.sevr(EXPANSION) == S.MAJOR, LIMIT,
               lambda: S.describe([EXPANSION]))
    S.wait_for(lambda: S.all_invalid(READBACKS + SWITCHES), LIMIT,
               lambda: "INVALID while the expansion is lost: %s" % S.bad(READBACKS + SWITCHES, lambda s: s == S.INVALID))
    assert S.sevr(PUMP_RB) == S.NO_ALARM, S.describe([PUMP_RB])        # on the Opta itself
    # the interlock's input is on the Opta itself as well (T37): the permit stays valid and good
    assert [(S.get(n), S.sevr(n)) for n in PERMIT] == [(0, S.NO_ALARM), (1, S.NO_ALARM)], S.describe(PERMIT)
    S.put(ROLES["cmd"], 0)
    assert S.sevr(ROLES["cmd"]) != S.NO_ALARM, "a set while the expansion is lost: %s" % S.describe([ROLES["cmd"]])
    S.sim_release(SIM, "e1")
    # The switches and read-backs are valid again; the comparison with the request is INVALID as
    # long as the request is (its refused set): it takes the request's severity (MS).
    seen = [n for n in SWITCHES if n != ROLES["agree"]]
    S.wait_for(lambda: S.not_invalid(READBACKS + seen) and S.sevr(EXPANSION) == S.NO_ALARM, LIMIT,
               lambda: S.describe([EXPANSION] + READBACKS + SWITCHES))
    assert S.get(ROLES["state"]) == 0                         # released while it was lost
    assert S.sevr(ROLES["cmd"]) == S.INVALID, S.describe([ROLES["cmd"]])
    assert S.sevr(ROLES["agree"]) == S.INVALID, S.describe([ROLES["agree"], ROLES["cmd"]])
    S.put(ROLES["cmd"], 0)                                    # written again: answered
    at(CLOSED)
