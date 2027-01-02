"""The Channel Access side of the sequence service (pyepics): monitors, the writes, the cycle.

Every PV a sequence names and its own records are subscribed once with a monitor (form "ctrl",
so that an enum's state strings come with it) and read from the cache; nothing is polled. A
request of a step is written once with completion (put with wait); the sequence's own records
without waiting.
"""
import logging
import threading
import time

import epics

from .engine import Engine, Reading

log = logging.getLogger("mist2seq")


class Channels:
    """The io of engine.Engine over pyepics."""

    def __init__(self, put_timeout):
        self.put_timeout = put_timeout
        self.pvs = {}
        self.writers = {}

    def watch(self, names):
        for name in names:
            if name not in self.pvs:
                self.pvs[name] = epics.PV(name, form="ctrl", auto_monitor=True)

    def reading(self, name):
        pv = self.pvs.get(name)
        if pv is None or not pv.connected:
            return None
        value, severity = pv.value, pv.severity
        if value is None:
            return None
        text = None
        strs = pv.enum_strs
        if strs and isinstance(value, int) and 0 <= value < len(strs):
            text = strs[value]
            text = text.decode(errors="replace") if isinstance(text, bytes) else text
        return Reading(value, 3 if severity is None else severity, text)

    def write(self, name, value):
        """Once, with completion. False when it could not be sent (not connected, an error, no
        completion within the time)."""
        pv = self.pvs[name]
        if not pv.connected:
            return False
        try:
            done = pv.put(value, wait=True, timeout=self.put_timeout)
        except Exception as exc:              # noqa: BLE001 - reported as not sent
            log.warning("write %s := %r failed: %s", name, value, exc)
            return False
        return done is not None and done > 0

    def put(self, name, value):
        pv = self.writers.get(name)
        if pv is None:
            pv = self.writers[name] = epics.PV(name, auto_monitor=False)
            pv.wait_for_connection(1.0)
        if pv.connected:
            pv.put(value, wait=False)


class Service:
    def __init__(self, config):
        self.period = config.settings.period_s
        self.engines = [Engine(seq, config.settings, Channels(config.settings.accept_s))
                        for seq in config.sequences]
        self.stopping = threading.Event()

    def run(self):
        log.info("started: %s, period %g s", ", ".join(e.seq.prefix for e in self.engines), self.period)
        next_run = time.monotonic()
        while not self.stopping.is_set():
            for engine in self.engines:
                engine.safe_cycle()
            epics.ca.flush_io()
            next_run += self.period
            delay = next_run - time.monotonic()
            if delay < 0:                        # late: no catching up with a burst
                next_run = time.monotonic()
                delay = 0
            self.stopping.wait(delay)
        for engine in self.engines:
            engine.terminate()
        epics.ca.flush_io()
        time.sleep(0.2)
        log.info("stopped")
