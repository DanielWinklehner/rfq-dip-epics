"""One sequence: its start, its steps, what stops it. No EPICS import.

The sequence knows its records (EPICS/Db/sequence.db) by their prefix and the PVs of its steps by
name. `io` is the Channel Access side (service.py, or a fake in the tests):

    io.watch(names)          keep these PVs current (monitors)
    io.reading(name)         Reading(value, severity, text) or None (not connected, no value yet)
    io.write(name, value)    a request of a step: written once, with completion; False: not sent
    io.put(name, value)      one of the sequence's own records, without waiting

`cycle()` is called once per period. What it decides and every write goes to the log with the
step, the PV, the value and the outcome. The sequence writes the `put` of its steps, its own
records and nothing else: it never writes a request a second time, never tries again, and when
it stops or is aborted it switches nothing.
"""
import logging
import math
import time

from .config import SLOTS

INVALID = 3

STATES = ["idle", "running", "waiting for the operator", "done", "stopped", "aborted"]
IDLE, RUNNING, WAITING, DONE, STOPPED, ABORTED = range(len(STATES))
SLOT_STATES = ["not used", "pending", "running", "done", "failed"]
UNUSED, PENDING, SLOT_RUNNING, SLOT_DONE, FAILED = range(len(SLOT_STATES))

REQUESTS = ("start:set", "abort:set", "confirm:set", "clear:set")
OWN_READS = REQUESTS + ("_state", "_count", "step:get")
# The long strings are never written empty: an empty char array reaches the GUI as no value at
# all ("no connection"). sequence.db starts them with these words, too.
NO_REASON = "none"
NO_WAIT = "nothing"

# Phases of a step: the request written and not yet read back, then the wait.
ACCEPT, WAIT = "accept", "wait"


class Reading:
    def __init__(self, value, severity=0, text=None):
        self.value, self.severity = value, severity
        self.text = str(value) if text is None else text


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return math.nan


def evaluate(cond, reading):
    """(holds, what was seen in words). A PV not connected or INVALID does not hold."""
    if reading is None:
        return False, "not connected"
    if reading.severity is None or reading.severity >= INVALID:
        return False, "INVALID"
    if isinstance(cond.value, str):
        seen = reading.text
        holds = (seen == cond.value) == (cond.op == "==")
        return holds, seen
    x = _num(reading.value)
    holds = {"<": x < cond.value, "<=": x <= cond.value, ">": x > cond.value, ">=": x >= cond.value,
             "==": x == cond.value, "!=": x != cond.value}[cond.op]
    return holds, "%.3g" % x


def fmt(value):
    return "%g" % value if isinstance(value, float) else str(value)


class Engine:
    def __init__(self, seq, settings, io, clock=time.monotonic):
        self.seq, self.settings, self.io, self.clock = seq, settings, io, clock
        self.log = logging.getLogger("mist2seq.%s" % seq.prefix)
        self.pvs = seq.pvs()
        self.own = ["%s:%s" % (seq.prefix, s) for s in OWN_READS]
        io.watch(self.pvs + self.own)
        self.connected = False
        self.started = False       # first contact with the records done
        self.shown = {}            # own record -> value written last (written on change only)
        self.clearing = set()      # requests cleared by us, until they read 0 again
        self.count = 0
        self.state = IDLE
        self.reason = ""
        self.index = None          # the step that runs (0-based), or ran last
        self.slots = [PENDING] * len(seq.steps)
        self.phase = None
        self.step_t0 = None
        self.put_t0 = None
        self.keeps = []            # [(step number, condition)] that must hold until the end
        self.lost_since = {}       # keep condition -> when it was first seen not to hold
        self.wait_words = ""
        self.failing = None

    # --- own records -------------------------------------------------------------------------

    def rec(self, suffix):
        return "%s:%s" % (self.seq.prefix, suffix)

    def show(self, suffix, value, force=False):
        if force or self.shown.get(suffix) != value:
            self.io.put(self.rec(suffix), value)
            self.shown[suffix] = value

    def own_value(self, suffix):
        r = self.io.reading(self.rec(suffix))
        return None if r is None else _num(r.value)

    def request(self, suffix):
        """True once per operator's request (start, abort, confirm): it is cleared at once."""
        value = self.own_value(suffix)
        if suffix in self.clearing:
            if value is not None and value < 0.5:
                self.clearing.discard(suffix)
            return False
        if value is not None and value > 0.5:
            self.io.put(self.rec(suffix), 0)
            self.clearing.add(suffix)
            return True
        return False

    # --- the cycle -----------------------------------------------------------------------------

    def cycle(self):
        now = self.clock()
        if not all(self.io.reading(n) is not None for n in self.own):
            if self.connected:
                self.log.warning("its records are not connected")
                if self.state in (RUNNING, WAITING):
                    self.stop("the connection to its records was lost", now)
            self.connected = False
            return
        if not self.connected:
            self.connected = True
            self.shown = {}
            self.clearing = set()
            self.count = int(self.own_value("_count") or 0)
            found = int(self.own_value("_state") or 0)
            self.log.info("records connected (state found: %s)", STATES[found] if 0 <= found < len(STATES) else found)
            if not self.started:
                self.started = True
                if found in (RUNNING, WAITING):
                    step = int(self.own_value("step:get") or 0)
                    self.index = step - 1 if 1 <= step <= len(self.seq.steps) else None
                    self.slots = [SLOT_DONE] * (self.index or 0) + [PENDING] * (len(self.seq.steps) - (self.index or 0))
                    self.state = STOPPED
                    self.reason = "service restarted while step %d ran: stopped, nothing switched" % step
                    if self.index is not None:
                        self.slots[self.index] = FAILED
                    self.log.warning("STOPPED: %s", self.reason)
                elif found in (DONE, STOPPED, ABORTED):
                    # the steps' states and the reason of that end are not known to this service
                    self.reason = "service restarted (the last run had ended: %s)" % STATES[found]
                    self.log.info("%s", self.reason)
            for suffix in REQUESTS:             # a request from before the start is not taken
                if (self.own_value(suffix) or 0) > 0.5:
                    self.io.put(self.rec(suffix), 0)
                    self.clearing.add(suffix)
                    self.log.info("%s found set at the connection: cleared, not taken", suffix)

        if self.request("abort:set"):
            if self.state in (RUNNING, WAITING):
                self.abort("aborted by the operator", now)
            else:
                self.log.info("abort request while %s: nothing to abort", STATES[self.state])
        if self.request("confirm:set"):
            if self.state == WAITING:
                self.log.info("step %d %s: done by the operator", self.index + 1, self.step().name)
                self.complete(now)
            else:
                self.log.info("done request while %s: not taken", STATES[self.state])
        if self.request("clear:set"):
            self.clear()
        if self.request("start:set"):
            self.try_start(now)

        if self.state in (RUNNING, WAITING):
            self.advance(now)
        self.publish(now)
        self.count = (self.count + 1) % 2 ** 31
        self.io.put(self.rec("_count"), self.count)

    def safe_cycle(self):
        try:
            self.cycle()
        except Exception as exc:          # noqa: BLE001 - one bad cycle must not end the service
            text = "%s: %s" % (type(exc).__name__, exc)
            if text != self.failing:
                self.log.exception("cycle failed (logged once while it repeats)")
                self.failing = text
            return
        if self.failing is not None:
            self.log.info("cycles complete again")
            self.failing = None

    # --- start ---------------------------------------------------------------------------------

    def try_start(self, now):
        if self.state in (RUNNING, WAITING):
            self.refuse("already %s" % STATES[self.state])
            return
        for name in self.pvs:
            r = self.io.reading(name)
            if r is None:
                self.refuse("%s not connected" % name)
                return
            if r.severity is None or r.severity >= INVALID:
                self.refuse("%s INVALID" % name)
                return
        for cond in self.seq.preconditions:
            holds, seen = evaluate(cond, self.io.reading(cond.pv))
            if not holds:
                self.refuse("%s (%s reads %s)" % (cond.text, cond.pv, seen))
                return
        self.reason = ""
        self.keeps, self.lost_since = [], {}
        self.slots = [PENDING] * len(self.seq.steps)
        self.state = RUNNING
        self.log.info("START: every PV connected and valid, every precondition holds")
        self.begin(0, now)

    def clear(self):
        """The operator puts an ended sequence away (done, stopped, aborted): idle, no alarm.
        Switches nothing and writes to no device."""
        if self.state not in (DONE, STOPPED, ABORTED):
            self.log.info("clear request while %s: not taken, nothing changed", STATES[self.state])
            return
        self.log.info("cleared by the operator (was %s: %s)", STATES[self.state], self.reason or NO_REASON)
        self.state = IDLE
        self.reason = ""
        self.index = None
        self.slots = [PENDING] * len(self.seq.steps)
        self.phase = None
        self.keeps, self.lost_since = [], {}
        self.wait_words = ""
        self.show("elapsed:get", 0.0)

    def refuse(self, why):
        self.reason = "start refused: %s" % why
        self.log.info("START REFUSED: %s", why)

    # --- steps ---------------------------------------------------------------------------------

    def step(self):
        return self.seq.steps[self.index]

    def begin(self, index, now):
        self.index = index
        self.slots[index] = SLOT_RUNNING
        self.step_t0 = now
        step = self.step()
        self.log.info("step %d %s: begins", index + 1, step.name)
        if step.put:
            p = step.put
            ok = self.io.write(p.pv, p.value)
            self.log.info("step %d %s: wrote %s := %s, %s", index + 1, step.name, p.pv, fmt(p.value),
                          "completed" if ok else "NOT SENT")
            if not ok:
                self.stop("request not sent: %s := %s" % (p.pv, fmt(p.value)), now)
                return
            self.put_t0 = self.clock()
            self.phase = ACCEPT
            self.wait_words = "%s to read %s without alarm" % (p.pv, fmt(p.value))
        else:
            self.phase = WAIT
            self.wait_words = "; ".join(c.words() for c in step.until)
            if step.confirm:
                self.wait_words = "the operator's done" + (" or " + self.wait_words if self.wait_words else "")
        self.state = WAITING if (step.confirm and self.phase == WAIT) else RUNNING

    def accepted(self):
        r = self.io.reading(self.step().put.pv)
        return r is not None and r.severity == 0 and _num(r.value) == self.step().put.value

    def advance(self, now):
        step = self.step()
        n = self.index + 1
        # the kept conditions of earlier steps
        for owner, cond in self.keeps:
            holds, seen = evaluate(cond, self.io.reading(cond.pv))
            key = (owner, id(cond))
            if holds:
                if key in self.lost_since:
                    self.log.info("step %d: kept condition %s holds again (%s)", owner, cond.words(), seen)
                self.lost_since.pop(key, None)
                continue
            if key not in self.lost_since:
                self.lost_since[key] = now
                self.log.info("step %d: kept condition %s does not hold (%s)", owner, cond.words(), seen)
            elif now - self.lost_since[key] > self.settings.keep_grace_s:
                self.stop("condition of step %d no longer holds for %g s: %s (reads %s)"
                          % (owner, self.settings.keep_grace_s, cond.words(), seen), now)
                return
        if step.limit is not None and now - self.step_t0 > step.limit:
            self.stop("time limit %g s passed (%s)" % (step.limit, self.seen_words(step)), now)
            return
        if self.phase == ACCEPT:
            p = step.put
            if self.accepted():
                self.log.info("step %d %s: %s reads %s without alarm: accepted", n, step.name, p.pv, fmt(p.value))
                self.phase = WAIT
                if step.confirm:
                    self.state = WAITING
            elif now - self.put_t0 > self.settings.accept_s:
                r = self.io.reading(p.pv)
                seen = "not connected" if r is None else "%s, severity %s" % (r.text, r.severity)
                why = "request not accepted: %s := %s (reads %s)" % (p.pv, fmt(p.value), seen)
                if step.reason:
                    rr = self.io.reading(step.reason)
                    why += "; %s: %s" % (step.reason, "not connected" if rr is None else rr.text)
                self.stop(why, now)
                return
            else:
                self.wait_words = "%s to read %s without alarm" % (p.pv, fmt(p.value))
                return
        missing = []
        for cond in step.until:
            holds, seen = evaluate(cond, self.io.reading(cond.pv))
            if not holds:
                # no value in the words: wait:get changes only when what it waits for changes
                # (the logger keeps every change as an event; the values are on the page)
                missing.append(cond.words() + (" (%s)" % seen if seen in ("INVALID", "not connected") else ""))
        if step.until and not missing:
            self.log.info("step %d %s: %s", n, step.name, "; ".join(
                "%s (%s)" % (c.words(), evaluate(c, self.io.reading(c.pv))[1]) for c in step.until))
            self.complete(now)
            return
        words = "; ".join(missing)
        if step.confirm:
            words = "the operator's done" + (" or " + words if words else "")
        self.wait_words = words

    def seen_words(self, step):
        """What the step waited for, with the values seen now (for the reason of a stop)."""
        if self.phase == ACCEPT:
            return self.wait_words
        words = ["%s (reads %s)" % (c.words(), evaluate(c, self.io.reading(c.pv))[1])
                 for c in step.until if not evaluate(c, self.io.reading(c.pv))[0]]
        if step.confirm:
            words.insert(0, "the operator's done")
        return "; ".join(words) or "waiting"

    def complete(self, now):
        step = self.step()
        self.slots[self.index] = SLOT_DONE
        self.keeps += [(self.index + 1, c) for c in step.keep]
        self.log.info("step %d %s: done after %.1f s", self.index + 1, step.name, now - self.step_t0)
        self.wait_words = ""
        if self.index + 1 < len(self.seq.steps):
            self.state = RUNNING
            self.begin(self.index + 1, now)
        else:
            self.state = DONE
            self.keeps, self.lost_since = [], {}
            self.phase = None
            self.log.info("DONE: every step done; nothing is watched from now on")

    # --- ends ------------------------------------------------------------------------------------

    def stop(self, why, now):
        step = self.step()
        self.reason = "step %d %s: %s" % (self.index + 1, step.name, why)
        self.slots[self.index] = FAILED
        self.state = STOPPED
        self.phase = None
        self.keeps, self.lost_since = [], {}
        self.log.warning("STOPPED: %s; nothing switched, what runs keeps running", self.reason)

    def abort(self, why, now):
        step = self.step()
        self.reason = "%s at step %d %s" % (why, self.index + 1, step.name)
        self.slots[self.index] = PENDING
        self.state = ABORTED
        self.phase = None
        self.keeps, self.lost_since = [], {}
        self.log.warning("ABORTED: %s; nothing switched, what runs keeps running", self.reason)

    def terminate(self):
        """SIGTERM: a running sequence ends as by an abort; the records say so."""
        self.log.info("service stopping while %s", STATES[self.state])
        if self.state in (RUNNING, WAITING):
            self.abort("service stopped", self.clock())
            if self.connected:
                self.publish(self.clock())

    # --- what the records show -----------------------------------------------------------------

    def publish(self, now):
        steps = self.seq.steps
        self.show("steps:get", len(steps))
        self.show("switches:get.VAL$", "\n".join(self.seq.switches()) or NO_WAIT)
        for k in range(SLOTS):
            self.show("s%d:name" % (k + 1), steps[k].name if k < len(steps) else "")
            self.show("s%d:_state" % (k + 1), self.slots[k] if k < len(steps) else UNUSED)
        self.show("step:get", 0 if self.index is None else self.index + 1)
        self.show("step:name", "" if self.index is None else steps[self.index].name)
        active = self.state in (RUNNING, WAITING)
        step = steps[self.index] if self.index is not None else None
        self.show("wait:get.VAL$", (self.wait_words or NO_WAIT) if active else NO_WAIT)
        self.show("limit:get", (step.limit or 0) if step else 0)
        if active:
            self.show("elapsed:get", float(int(now - self.step_t0)))
        self.show("reason:get.VAL$", self.reason or NO_REASON)
        self.show("_state", self.state)
