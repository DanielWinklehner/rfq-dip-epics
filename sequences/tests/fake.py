"""A fake Channel Access side and a fake clock for the engine's tests. No EPICS.

Plant holds the PVs (value, severity, state strings), the sequence's own records as plain values,
and a clock that moves only when a test runs the service's cycles. A write of a step's request
goes through `on_write` (default: the request takes the value, as the IOC's record does); actions
scheduled at a time or on a condition change PVs as a device would.
"""
from mist2seq.engine import Engine, Reading

PERIOD = 0.2


class PV:
    def __init__(self, value, severity=0, states=None, connected=True):
        self.value, self.severity, self.states, self.connected = value, severity, states, connected


class Plant:
    def __init__(self):
        self.t = 1000.0
        self.pvs = {}
        self.writes = []          # (time, name, value): the requests of the steps
        self.own = {}             # the sequence's own records: name -> value
        self.own_connected = True
        self.on_write = {}        # name -> function(plant, value): what the IOC does
        self.actions = []         # (time or test, function)
        self.watched = set()

    # --- set-up ----------------------------------------------------------------------------

    def add(self, name, value, states=None, severity=0):
        self.pvs[name] = PV(value, severity, states)

    def set(self, name, value=None, severity=None, connected=None):
        pv = self.pvs[name]
        if value is not None:
            pv.value = value if not (pv.states and isinstance(value, str)) else pv.states.index(value)
        if severity is not None:
            pv.severity = severity
        if connected is not None:
            pv.connected = connected

    def at(self, seconds, fn):
        self.actions.append((self.t + seconds, fn))

    def when(self, test, fn):
        self.actions.append((test, fn))

    # --- the io of the engine ----------------------------------------------------------------

    def watch(self, names):
        self.watched |= set(names)

    def is_own(self, name):
        return name.startswith("SEQ")

    def reading(self, name):
        if self.is_own(name):
            if not self.own_connected:
                return None
            return Reading(self.own.get(name, 0))
        pv = self.pvs.get(name)
        if pv is None or not pv.connected:
            return None
        text = pv.states[int(pv.value)] if pv.states else None
        return Reading(pv.value, pv.severity, text)

    def write(self, name, value):
        assert not self.is_own(name)
        pv = self.pvs[name]
        if not pv.connected:
            return False
        self.writes.append((self.t, name, value))
        (self.on_write.get(name) or (lambda plant, v: plant.set(name, v)))(self, value)
        return True

    def put(self, name, value):
        assert self.is_own(name), "the sequence wrote %s outside its records" % name
        if self.own_connected:
            self.own[name] = value

    # --- time ----------------------------------------------------------------------------------

    def clock(self):
        return self.t

    def run(self, engine, seconds):
        end = self.t + seconds
        while self.t < end - 1e-9:
            for item in list(self.actions):
                cond, fn = item
                if (callable(cond) and cond(self)) or (not callable(cond) and self.t >= cond):
                    self.actions.remove(item)
                    fn(self)
            engine.cycle()
            self.t += PERIOD

    # --- for the assertions -------------------------------------------------------------------

    def rec(self, suffix):
        return self.own.get("SEQ-T:" + suffix)

    def written(self):
        return [(name, value) for _, name, value in self.writes]


def make_engine(seq, settings, plant):
    return Engine(seq, settings, plant, clock=plant.clock)
