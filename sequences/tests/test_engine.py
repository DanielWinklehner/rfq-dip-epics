"""The sequence (mist2seq.engine) against a fake Channel Access side and a fake clock (fake.py),
with the repository's vacuum start: every kind of step, a time limit, a kept condition lost for
longer and for shorter than the grace time, a request not accepted (the IOC's refusal), an INVALID
and a disconnected PV, abort, the operator's "done", a start refused by each precondition, the
service's restart in the middle, SIGTERM. No EPICS."""
import os
import unittest

from mist2seq import config as C
from mist2seq import engine as E

from .fake import Plant, make_engine

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_FILE = os.path.join(HERE, "..", "config", "mist2.yaml")

ONOFF = ["stop", "run"]
TIC_BACKING = ["Off", "Off Going On", "On Going Off Shutdown", "On Going Off Normal", "On"]
REQUESTS = {"TIC:backing:start:set": "backing", "VALVE:s1:set": "valve", "TIC:turbo:start:set": "turbo",
            "TIC:gauge2:on:set": "aim"}


def vacuum_plant():
    """The cart, the valves and the gauges at rest at atmosphere, as the IOC shows them; writes
    act as the IOC's records do (read-backs follow after a short time)."""
    p = Plant()
    p.add("TIC:backing:start:set", 0, ["stop", "run"])
    p.add("TIC:backing:start:get", 0, ONOFF)
    p.add("TIC:backing:state:get", 0, TIC_BACKING)
    p.add("TIC:backing:start:reason", 0, ["No request since start", "Acknowledged"])
    p.add("TIC:turbo:start:set", 0, ["stop", "run"])
    p.add("TIC:turbo:start:get", 0, ONOFF)
    p.add("TIC:turbo:atspeed:get", 0, ["no", "at speed"])
    p.add("TIC:turbo:start:reason", 0, ["Acknowledged", "Refused: backing not on"])
    p.add("TIC:gauge2:on:set", 0, ["off", "on"])
    p.add("TIC:gauge2:on:get", 0, ["off", "on"])
    p.add("TIC:gauge2:on:reason", 0, ["Acknowledged", "Refused: APG > 1e-2 torr"])
    p.add("TIC:gauge1:getpressure", 750.0)
    p.add("PRESSURE:foreline:getpressure", 769.0)
    p.add("VALVE:s1:set", 0, ["closed", "open"])
    p.add("VALVE:s1:position:get", 0, ["closed", "open", "moving", "fault"])
    p.add("VALVE:s1:agree:get", 0, ["agrees", "travelling", "disagrees"])
    p.add("VALVE:s3:set", 0, ["closed", "open"])
    p.add("VACOPTA:expansion:get", 1, ["not found", "found"])

    def backing(plant, v):
        plant.set("TIC:backing:start:set", v)
        plant.set("TIC:backing:start:reason", 1)
        plant.at(1.0, lambda pl: (pl.set("TIC:backing:start:get", v), pl.set("TIC:backing:state:get", 4 if v else 0)))

    def valve(plant, v):
        plant.set("VALVE:s1:set", v)
        plant.at(0.4, lambda pl: pl.set("VALVE:s1:position:get", v))

    def turbo(plant, v):
        plant.set("TIC:turbo:start:set", v)
        plant.at(1.0, lambda pl: pl.set("TIC:turbo:start:get", v))
        plant.at(5.0, lambda pl: pl.set("TIC:turbo:atspeed:get", v))

    def aim(plant, v):
        plant.set("TIC:gauge2:on:set", v)
        plant.at(1.0, lambda pl: pl.set("TIC:gauge2:on:get", v))

    p.on_write.update({"TIC:backing:start:set": backing, "VALVE:s1:set": valve,
                       "TIC:turbo:start:set": turbo, "TIC:gauge2:on:set": aim})
    return p


def refuse(name, reason_pv, word):
    """The IOC's refusal: the request ends INVALID, falls back at once, its reason says why."""
    def act(plant, v):
        plant.set(name, v, severity=3)
        plant.set(reason_pv, word)
        plant.at(0.05, lambda pl: pl.set(name, 0, severity=0))
    return act


class Base(unittest.TestCase):
    def setUp(self):
        self.cfg = C.load(REPO_FILE)
        self.seq = self.cfg.sequences[0]
        self.seq.prefix = "SEQ-T"
        self.p = vacuum_plant()
        self.e = make_engine(self.seq, self.cfg.settings, self.p)
        self.p.run(self.e, 1.0)

    def rec(self, suffix):
        return self.p.rec(suffix)

    def state(self):
        return E.STATES[self.rec("_state")]

    def start(self):
        self.p.own["SEQ-T:start:set"] = 1
        self.p.run(self.e, 0.6)

    def press(self, what):
        self.p.own["SEQ-T:%s:set" % what] = 1
        self.p.run(self.e, 0.6)

    def slot(self, n):
        return E.SLOT_STATES[self.rec("s%d:_state" % n)]

    def to_step(self, n):
        """Run the whole start up to the beginning of step n (pressures forced as needed)."""
        p = self.p
        targets = [None,
                   lambda: None,
                   lambda: p.set("PRESSURE:foreline:getpressure", 0.05),
                   lambda: None,
                   lambda: (p.set("PRESSURE:foreline:getpressure", 1.0), p.set("TIC:gauge1:getpressure", 3.0)),
                   lambda: None,
                   lambda: p.set("TIC:gauge1:getpressure", 5e-3),
                   lambda: self.press("confirm"),
                   lambda: p.set("TIC:gauge1:getpressure", 7.5e-5)]
        self.start()
        for _ in range(1000):
            if self.rec("step:get") >= n:
                break
            step = self.rec("step:get")
            targets[step]()
            while self.rec("step:get") == step and self.state() in ("running", "waiting for the operator"):
                p.run(self.e, 0.2)
            self.assertIn(self.state(), ("running", "waiting for the operator"), self.rec("reason:get.VAL$"))


class Records(Base):
    def test_at_the_connection_the_slots_and_switches(self):
        self.assertEqual(self.state(), "idle")
        self.assertEqual(self.rec("steps:get"), 9)
        self.assertEqual(self.rec("s1:name"), "Backing pump on")
        self.assertEqual(self.rec("s9:name"), "AIM on")
        self.assertEqual(self.rec("s10:name"), "")
        self.assertEqual(self.slot(10), "not used")
        self.assertEqual(self.slot(1), "pending")
        self.assertIn("TIC:turbo:start:set := 1", self.rec("switches:get.VAL$"))
        self.assertGreater(self.rec("_count"), 3)
        self.assertEqual(self.p.writes, [])
        # the long strings never empty (an empty one reaches the GUI as no value at all)
        self.assertEqual(self.rec("wait:get.VAL$"), "nothing")
        self.assertEqual(self.rec("reason:get.VAL$"), "none")

    def test_the_long_strings_are_never_written_empty(self):
        written = []
        put = self.p.put
        self.p.put = lambda name, value: (written.append((name, value)), put(name, value))
        self.to_step(9)
        self.p.set("TIC:gauge1:getpressure", 7.5e-5)
        self.p.run(self.e, 5.0)
        self.assertEqual(self.state(), "done")
        empty = [n for n, v in written if n.endswith(".VAL$") and v == ""]
        self.assertEqual(empty, [])


class WholeStart(Base):
    def test_every_request_when_its_condition_holds_and_not_before(self):
        p = self.p
        self.start()
        self.assertEqual(p.written(), [("TIC:backing:start:set", 1)])
        p.run(self.e, 5.0)
        self.assertEqual(self.rec("step:get"), 2)
        self.assertIn("PRESSURE:foreline:getpressure < 0.1", self.rec("wait:get.VAL$"))
        p.set("PRESSURE:foreline:getpressure", 0.11)
        p.run(self.e, 30.0)
        self.assertEqual(len(p.writes), 1, "the valve opened above 0.1 torr")
        p.set("PRESSURE:foreline:getpressure", 0.09)
        p.run(self.e, 0.4)
        self.assertEqual(p.written()[-1], ("VALVE:s1:set", 1))
        p.run(self.e, 2.0)
        self.assertEqual(self.rec("step:get"), 4)
        p.set("PRESSURE:foreline:getpressure", 4.0)
        p.run(self.e, 10.0)                       # the APG still at 750 torr
        self.assertEqual(len(p.writes), 2)
        p.set("TIC:gauge1:getpressure", 4.9)
        p.run(self.e, 0.4)
        self.assertEqual(p.written()[-1], ("TIC:turbo:start:set", 1))
        self.assertEqual(self.rec("step:get"), 5)
        self.assertIn("TIC:turbo:atspeed:get == at speed", self.rec("wait:get.VAL$"))
        p.run(self.e, 6.0)
        self.assertEqual(self.rec("step:get"), 6)
        p.set("TIC:gauge1:getpressure", 5.9e-3)
        p.run(self.e, 0.4)
        self.assertEqual(self.rec("step:get"), 7)
        self.assertEqual(self.state(), "waiting for the operator")
        self.assertEqual(self.rec("step:name"), "Start big turbopump at its controller")
        p.run(self.e, 60.0)                       # nothing ends it but the operator
        self.assertEqual(self.state(), "waiting for the operator")
        self.press("confirm")
        self.assertEqual(self.rec("step:get"), 8)
        self.assertEqual(self.state(), "running")
        p.set("TIC:gauge1:getpressure", 2e-4)
        p.run(self.e, 10.0)
        self.assertEqual(len(p.writes), 3, "the AIM on above 1e-4 torr")
        p.set("TIC:gauge1:getpressure", 7.5e-5)
        p.run(self.e, 3.0)
        self.assertEqual(p.written(), [("TIC:backing:start:set", 1), ("VALVE:s1:set", 1),
                                       ("TIC:turbo:start:set", 1), ("TIC:gauge2:on:set", 1)])
        self.assertEqual(self.state(), "done")
        self.assertEqual([self.slot(n) for n in range(1, 10)], ["done"] * 9)
        self.assertEqual(self.rec("reason:get.VAL$"), "none")

    def test_after_done_nothing_is_watched(self):
        self.to_step(9)
        self.p.run(self.e, 3.0)
        self.assertEqual(self.state(), "done")
        self.p.set("TIC:turbo:start:get", 0)            # a kept condition of step 5 fails now
        self.p.set("VALVE:s1:position:get", 0)
        self.p.run(self.e, 30.0)
        self.assertEqual(self.state(), "done")

    def test_done_is_taken_only_while_waiting(self):
        self.start()
        self.press("confirm")
        self.assertEqual(self.rec("step:get"), 2)
        self.assertEqual(self.rec("confirm:set"), 0)    # cleared, not taken
        self.p.run(self.e, 3.0)
        self.assertEqual(self.rec("step:get"), 2)


class Stops(Base):
    def test_time_limit(self):
        self.start()
        self.p.run(self.e, 720.0 + 2.0)
        self.assertEqual(self.state(), "stopped")
        self.assertIn("step 2 Foreline below 0.1 torr: time limit 720 s passed (PRESSURE:foreline:getpressure < 0.1 (reads 769))", self.rec("reason:get.VAL$"))
        self.assertEqual(self.slot(2), "failed")
        self.assertEqual(self.slot(3), "pending")
        self.assertEqual(len(self.p.writes), 1)
        self.p.set("PRESSURE:foreline:getpressure", 0.01)
        self.p.run(self.e, 30.0)
        self.assertEqual(len(self.p.writes), 1, "a write after the stop")

    def test_limit_not_reached_early(self):
        self.start()
        while self.rec("step:get") < 2:
            self.p.run(self.e, 0.2)
        self.p.run(self.e, 719.5)
        self.assertEqual(self.state(), "running")
        self.p.run(self.e, 0.8)
        self.assertEqual(self.state(), "stopped")

    def test_a_kept_condition_lost_longer_than_the_grace(self):
        self.to_step(4)
        self.p.set("VALVE:s1:position:get", "moving")
        self.p.run(self.e, 5.0)
        self.assertEqual(self.state(), "running")
        self.p.run(self.e, 1.0)
        self.assertEqual(self.state(), "stopped")
        self.assertIn("condition of step 3 no longer holds for 5 s: VALVE:s1:position:get == open (reads moving)",
                      self.rec("reason:get.VAL$"))
        self.assertEqual(self.slot(4), "failed")
        self.assertEqual(len(self.p.writes), 2)

    def test_a_kept_condition_lost_shorter_than_the_grace(self):
        self.to_step(4)
        self.p.set("TIC:backing:state:get", 0, severity=3)       # one INVALID stretch of 4 s
        self.p.run(self.e, 4.0)
        self.p.set("TIC:backing:state:get", 4, severity=0)
        self.p.run(self.e, 20.0)
        self.assertEqual(self.state(), "running")

    def test_request_not_accepted_with_the_iocs_words(self):
        self.to_step(4)
        self.p.on_write["TIC:turbo:start:set"] = refuse("TIC:turbo:start:set", "TIC:turbo:start:reason", 1)
        self.p.set("PRESSURE:foreline:getpressure", 1.0)
        self.p.set("TIC:gauge1:getpressure", 1.0)
        self.p.run(self.e, 2.0)
        self.assertEqual(self.state(), "running", "stopped before the accept time")
        self.p.run(self.e, 1.0)
        self.assertEqual(self.state(), "stopped")
        reason = self.rec("reason:get.VAL$")
        self.assertIn("step 5 Cart turbopump on: request not accepted: TIC:turbo:start:set := 1 (reads stop", reason)
        self.assertIn("TIC:turbo:start:reason: Refused: backing not on", reason)
        self.assertEqual(self.p.written().count(("TIC:turbo:start:set", 1)), 1, "written a second time")
        self.assertEqual(len(self.p.writes), 3, "a write at or after the stop")
        self.p.run(self.e, 30.0)
        self.assertEqual(len(self.p.writes), 3, "a write after the stop")

    def test_a_request_read_with_an_alarm_is_not_accepted(self):
        self.p.on_write["TIC:backing:start:set"] = lambda plant, v: plant.set("TIC:backing:start:set", v, severity=2)
        self.start()
        self.p.run(self.e, 3.0)
        self.assertEqual(self.state(), "stopped")
        self.assertIn("request not accepted: TIC:backing:start:set := 1 (reads run, severity 2)",
                      self.rec("reason:get.VAL$"))

    def test_a_request_not_sent(self):
        """io.write returns False (the put did not complete): stopped in that cycle, nothing more."""
        write = self.p.write
        self.p.write = lambda name, value: False if name == "VALVE:s1:set" else write(name, value)
        self.to_step(2)
        self.p.set("PRESSURE:foreline:getpressure", 0.05)
        while self.rec("step:get") < 3 and self.state() == "running":
            self.p.run(self.e, 0.2)
        self.p.run(self.e, 0.2)                  # the cycle that publishes it
        self.assertEqual(self.state(), "stopped")
        self.assertIn("step 3 Foreline valve open: request not sent: VALVE:s1:set := 1", self.rec("reason:get.VAL$"))
        self.assertEqual(self.slot(3), "failed")
        writes = list(self.p.writes)
        self.assertEqual([w[1] for w in writes], ["TIC:backing:start:set"])
        self.p.set("PRESSURE:foreline:getpressure", 1.0)
        self.p.set("TIC:gauge1:getpressure", 1.0)
        self.p.run(self.e, 30.0)
        self.assertEqual(self.p.writes, writes, "a write after the stop")

    def test_a_request_that_never_takes_the_value(self):
        self.p.on_write["TIC:backing:start:set"] = lambda plant, v: None    # never takes the value
        self.start()
        self.p.run(self.e, 3.0)
        self.assertEqual(self.state(), "stopped")
        self.assertIn("request not accepted: TIC:backing:start:set := 1 (reads stop, severity 0)",
                      self.rec("reason:get.VAL$"))

    def test_an_invalid_pv_does_not_fulfil(self):
        self.start()
        self.p.run(self.e, 3.0)
        self.p.set("PRESSURE:foreline:getpressure", 0.01, severity=3)
        self.p.run(self.e, 10.0)
        self.assertEqual(self.rec("step:get"), 2)
        self.assertIn("getpressure < 0.1 (INVALID)", self.rec("wait:get.VAL$"))
        self.p.set("PRESSURE:foreline:getpressure", severity=0)
        self.p.run(self.e, 0.4)
        self.assertEqual(self.rec("step:get"), 3)

    def test_a_disconnected_pv_does_not_fulfil(self):
        self.start()
        self.p.run(self.e, 3.0)
        self.p.set("PRESSURE:foreline:getpressure", 0.01, connected=False)
        self.p.run(self.e, 10.0)
        self.assertEqual(self.rec("step:get"), 2)
        self.assertIn("getpressure < 0.1 (not connected)", self.rec("wait:get.VAL$"))

    def test_abort_switches_nothing(self):
        self.to_step(5)
        writes = len(self.p.writes)
        self.press("abort")
        self.assertEqual(self.state(), "aborted")
        self.assertIn("aborted by the operator at step 5", self.rec("reason:get.VAL$"))
        self.assertEqual(self.slot(5), "pending")
        self.p.run(self.e, 60.0)
        self.assertEqual(len(self.p.writes), writes)

    def test_abort_while_idle_does_nothing(self):
        self.press("abort")
        self.assertEqual(self.state(), "idle")
        self.assertEqual(self.rec("abort:set"), 0)


class StartRefused(Base):
    CASES = [("TIC:backing:start:get", 1, "backing pump not off"),
             ("TIC:turbo:start:get", 1, "cart turbopump not off"),
             ("TIC:gauge2:on:get", 1, "AIM not off"),
             ("VALVE:s1:position:get", 2, "foreline valve not closed"),
             ("VALVE:s1:agree:get", 1, "foreline valve does not agree with its request"),
             ("VALVE:s3:set", 1, "vent valve request not closed"),
             ("VACOPTA:expansion:get", 0, "relay expansion not found")]

    def test_each_precondition(self):
        for pv, value, words in self.CASES:
            with self.subTest(pv=pv):
                before = self.p.pvs[pv].value
                self.p.set(pv, value)
                self.start()
                self.assertEqual(self.state(), "idle")
                self.assertEqual(self.rec("start:set"), 0)
                self.assertIn("start refused: %s" % words, self.rec("reason:get.VAL$"))
                self.p.set(pv, before)
        self.assertEqual(self.p.writes, [])

    def test_an_invalid_or_missing_pv(self):
        self.p.set("TIC:gauge2:on:reason", severity=3)
        self.start()
        self.assertEqual(self.rec("reason:get.VAL$"), "start refused: TIC:gauge2:on:reason INVALID")
        self.p.set("TIC:gauge2:on:reason", severity=0)
        self.p.set("TIC:gauge1:getpressure", connected=False)
        self.start()
        self.assertEqual(self.rec("reason:get.VAL$"), "start refused: TIC:gauge1:getpressure not connected")
        self.assertEqual(self.p.writes, [])

    def test_start_while_running_is_refused_and_does_not_restart(self):
        self.to_step(3)
        self.start()
        self.assertEqual(self.rec("step:get"), 4)
        self.assertEqual(self.rec("start:set"), 0)
        self.assertIn("start refused: already running", self.rec("reason:get.VAL$"))
        self.assertEqual(len(self.p.writes), 2)

    def test_a_start_after_a_stop_begins_at_step_1(self):
        self.to_step(3)
        self.press("abort")
        self.start()                       # the backing pump runs: refused, no resume, no skip
        self.assertEqual(self.state(), "aborted")
        self.assertIn("start refused: backing pump not off", self.rec("reason:get.VAL$"))
        # back at rest by hand (the plant's state as before the first start): step 1 again
        for pv, value in (("TIC:backing:start:get", 0), ("TIC:backing:start:set", 0), ("TIC:backing:state:get", 0),
                          ("VALVE:s1:set", 0), ("VALVE:s1:position:get", "closed"),
                          ("PRESSURE:foreline:getpressure", 769.0)):
            self.p.set(pv, value)
        writes = len(self.p.writes)
        self.start()
        self.assertEqual(self.rec("step:get"), 1, self.rec("reason:get.VAL$"))
        self.assertEqual(self.p.writes[writes][1:], ("TIC:backing:start:set", 1))


class Clear(Base):
    """The operator's clear puts an ended sequence away: idle, no alarm, nothing switched."""

    def cleared(self, was):
        writes = list(self.p.writes)
        self.press("clear")
        self.assertEqual(self.rec("clear:set"), 0)
        self.assertEqual(self.state(), "idle", "clear from %s" % was)
        self.assertEqual(self.rec("step:get"), 0)
        self.assertEqual(self.rec("step:name"), "")
        self.assertEqual([self.slot(n) for n in range(1, 10)], ["pending"] * 9)
        self.assertEqual(self.slot(10), "not used")
        self.assertEqual(self.rec("wait:get.VAL$"), "nothing")
        self.assertEqual(self.rec("elapsed:get"), 0)
        self.assertEqual(self.rec("limit:get"), 0)
        self.assertEqual(self.rec("reason:get.VAL$"), "none")
        self.p.run(self.e, 30.0)
        self.assertEqual(self.p.writes, writes, "a write to a device by a clear")

    def test_clear_after_done(self):
        self.to_step(9)
        self.p.set("TIC:gauge1:getpressure", 7.5e-5)
        self.p.run(self.e, 5.0)
        self.assertEqual(self.state(), "done")
        self.cleared("done")

    def test_clear_after_a_stop(self):
        self.start()
        self.p.run(self.e, 722.0)
        self.assertEqual(self.state(), "stopped")
        self.cleared("stopped")

    def test_clear_after_an_abort(self):
        self.to_step(4)
        self.press("abort")
        self.assertEqual(self.state(), "aborted")
        self.cleared("aborted")

    def test_clear_after_the_service_restarted_in_a_run(self):
        self.to_step(5)
        self.e = make_engine(self.seq, self.cfg.settings, self.p)
        self.p.run(self.e, 1.0)
        self.assertEqual(self.state(), "stopped")
        self.cleared("stopped by the restart")

    def test_clear_not_taken_while_running_or_waiting(self):
        for step, state in ((2, "running"), (7, "waiting for the operator")):
            with self.subTest(state=state):
                self.to_step(step) if step == 2 else self.to_step_from_here(step)
                self.p.run(self.e, 0.4)
                before = ({k: v for k, v in self.p.own.items() if not k.endswith(("_count", "elapsed:get", "clear:set"))},
                          list(self.p.writes))
                self.press("clear")
                self.assertEqual(self.rec("clear:set"), 0)
                self.assertEqual(self.state(), state)
                after = ({k: v for k, v in self.p.own.items() if not k.endswith(("_count", "elapsed:get", "clear:set"))},
                         list(self.p.writes))
                self.assertEqual(after, before)

    def to_step_from_here(self, n):
        """Go on from where the sequence is to the beginning of step n (as to_step, no start)."""
        start, self.start = self.start, lambda: None
        try:
            self.to_step(n)
        finally:
            self.start = start

    def test_a_start_after_a_clear_begins_at_step_1(self):
        self.start()
        self.p.run(self.e, 722.0)                # stopped at step 2, the backing pump runs
        self.press("clear")
        for pv, value in (("TIC:backing:start:get", 0), ("TIC:backing:start:set", 0),
                          ("TIC:backing:state:get", 0)):
            self.p.set(pv, value)
        writes = len(self.p.writes)
        self.start()
        self.assertEqual(self.state(), "running", self.rec("reason:get.VAL$"))
        self.assertEqual(self.rec("step:get"), 1)
        self.assertEqual(self.p.writes[writes][1:], ("TIC:backing:start:set", 1))


class Restart(Base):
    def test_the_service_restarted_in_the_middle(self):
        self.to_step(5)
        writes = len(self.p.writes)
        fresh = make_engine(self.seq, self.cfg.settings, self.p)     # a new process, same records
        self.p.run(fresh, 1.0)
        self.assertEqual(self.state(), "stopped")
        self.assertIn("service restarted while step 5 ran", self.rec("reason:get.VAL$"))
        self.assertEqual(self.slot(5), "failed")
        self.assertEqual(self.slot(4), "done")
        self.p.run(fresh, 60.0)
        self.assertEqual(len(self.p.writes), writes)

    def test_a_request_set_before_the_service_is_not_taken(self):
        self.p.own["SEQ-T:start:set"] = 1
        fresh = make_engine(self.seq, self.cfg.settings, self.p)
        self.p.run(fresh, 1.0)
        self.assertEqual(self.rec("start:set"), 0)
        self.assertEqual(self.state(), "idle")
        self.assertEqual(self.p.writes, [])

    def test_its_records_lost_stop_the_sequence(self):
        self.to_step(2)
        self.p.own_connected = False
        self.p.run(self.e, 2.0)
        self.p.own_connected = True
        self.p.run(self.e, 1.0)
        self.assertEqual(self.state(), "stopped")
        self.assertIn("connection to its records was lost", self.rec("reason:get.VAL$"))

    def test_sigterm_ends_it_as_an_abort(self):
        self.to_step(2)
        self.e.terminate()
        self.assertEqual(self.state(), "aborted")
        self.assertIn("service stopped at step 2", self.rec("reason:get.VAL$"))


if __name__ == "__main__":
    unittest.main()
