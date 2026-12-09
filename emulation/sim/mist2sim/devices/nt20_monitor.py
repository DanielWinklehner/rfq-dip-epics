"""Leybold TURBOTRONIK NT 20 frequency converter: the pump model and its RS-232 data output.

From the operating instructions GA 05.208/8 (01/97), see docs/emulation/DESIGN.md section 4:
  * started and stopped through the remote inputs (here: one Opta relay, closed = run),
  * three status relays: NORMAL (speed above 80 % of the target speed), ACCEL, FAILURE,
  * a failure is reset with the STOP command,
  * the RS-232 port only talks: "all main internal parameters" every 8 s at 9600 baud (seen:
    every 8 to 10 s, mostly 9; 487 records of 2026-12-09: 8 s 99 times, 9 s 385, 10 s twice).

THE RECORD'S LAYOUT IS SEEN ON HARDWARE (lab session, 2026-12-09, docs/emulation/STATUS.md,
"Seen on hardware, lab session"): one record is 436 bytes of printable ASCII in 11 lines, each
ended by CR LF, nothing between two records. A field is the unit's name left-aligned in 9
characters, "=", and a number right-aligned in 5; two fields per line, 4 spaces, ";" and 5 spaces
between them. Line 1 has the text "V2.6" in the second field's place (no "="), line 11 has one
field and ends with the 4 spaces, ";" and 5 spaces. 20 numbers and the text in all. The record
with the pump off, the morning's before the day's first start (the fixture of
tests/test_nt20_monitor.py and AT_REST below):

    CRC      =18591    ;     V2.6
    PTCK1    =    9    ;     PTCT     =    9
    NKORR    =  129    ;     EVZRG    =    0
    PSTEU    =  127    ;     PTCK2    =    7
    Uzwk     =    4    ;     Izwk     =    7
    GATE_TIME=10500    ;     UOFFSET  =    0
    PT_TEMP  =    0    ;     U24V     =  153
    U12V     =  147    ;     USER     =  147
    TMP_TYPE =    9    ;     f_STATOR =  597
    TMP_ZU   =    0    ;     FAILURE  =    0
    OVLD     =    0    ;

Seen over the day (487 whole records, the run-up and the run-down): TMP_ZU is a state and
took 0, 3, 4, 5, 0 and no other value: 0 at standstill, 3 from the pump's start, 4 from f_STATOR
482, 5 from f_STATOR 595 and at full speed, and 0 AT ONCE from the first record after STOP, while
the rotor still coasted for many minutes (no state for braking or coasting). f_STATOR follows the
pump while TMP_ZU is not 0 (68 rising evenly to 597) and read 597 in all 123 records after the
STOP from full speed: a coasting rotor and a standing one give the same record. FAILURE and OVLD
were 0 throughout. Three records at rest are seen: the morning's, read by hand (the fixture:
UOFFSET 0, PSTEU 127), the one before the day's first start in the owner's recording (UOFFSET
0, PSTEU 128) and one after a run (UOFFSET 17, PSTEU 128, Uzwk falling 6, 5, 4); Izwk 7 in all. NOT KNOWN: what the
names mean, every unit (f_STATOR in Hz is the lead's assumption A65), what f_STATOR shows after a
STOP during the run-up, what the unit sends after a failure, what CRC is computed over. Uzwk,
GATE_TIME, UOFFSET, PSTEU, U12V and PTCT change between run and rest; this model does not drive
them (their meaning is not known): they keep the morning's values unless a test sets them.
Izwk is "the load" since the owner's decision of 2026-12-09 (no unit; the front's LED chain runs
as it does): seen 7 standing, 176 to 193 and then 136 to 144 in the run-up, 141 falling to 20
within 106 s of reaching speed, 19 to 20 at speed.

Every field is a signal of the same name (CRC, PTCK1, ..., f_STATOR, TMP_ZU, ...), so that the
control port can set it. The pump model drives three of them:
  TMP_ZU    0 while the pump stands, state_start (3) from its start, state_mid (4) from
            mid_hz (482), state_speed (5) from speed_hz (595). After a stop or a failure:
            rundown_state (0, as seen after a STOP from full speed) with the next record,
            while the model's rotor still runs down.
  f_STATOR  the model's speed in Hz, rounded, while TMP_ZU is not 0; at TMP_ZU 0 it keeps the
            value it had (seen after a STOP from full speed; ASSUMED after a STOP during the
            run-up or a failure). f_stator_start (597) at the simulator's start, as seen.
  Izwk      load_rest (7) while not driven, from the next record after a stop on (seen);
            load_start (185) while TMP_ZU is 3, load_accel (140) while 4, and in 5 a straight
            line down to load_speed (20) over load_settle_s (106 s). The values are seen, which
            value goes with which state and the straight line are the emulation's choice.
Signal "cut": a number of bytes, set on the control port, cuts the next record once: N > 0 sends
only its first N bytes, N < 0 only its last -N bytes (what an IOC that starts in the middle of a
record sees). Then it goes back to 0. The core's faults (silent, garbage, close, down) act on the
whole record as one transmission.

ASSUMED (no document): rated speed, ramp and run-down times, motor currents, the braking after
a failure, and that NORMAL follows the speed also while the pump runs down after a stop. The
model's times are the emulation's choice, shorter than the real run-up (5 min 51 s seen from the
first running record to 595).

Coupling to the Opta (a `libcom1` simulator): with options opta_port (its CONTROL port) set,
the simulator reads the run relay (`run_signal`) and writes the three contacts (`normal_signal`,
`accel_signal`, `failure_signal`) through the Opta's control interface, every `couple_s`.
Without it, `run` is a signal like any other (set it on the control port).

Other signals: run (0/1, input), speed (Hz), current (A, the model's motor current: not in the
record), normal, accel, failure (0/1 contacts). Option names (for tests): another name printed in
a field's place.
Fault "trip": FAILURE closes and the pump brakes; it stays failed until run goes to 0 (STOP),
which also ends the fault. ASSUMED: the reset acts on the level, not on an edge, so a trip while
the pump is stopped is reset at once. "clear" on the control port does not reset a failure.
"""

import asyncio
import json

from ..core import ConfigError, Simulator, register

# The record's lines as seen: (first field, second field); None in the second place of line 1 is
# the version text, in line 11 nothing.
LAYOUT = (
    ("CRC", None),
    ("PTCK1", "PTCT"),
    ("NKORR", "EVZRG"),
    ("PSTEU", "PTCK2"),
    ("Uzwk", "Izwk"),
    ("GATE_TIME", "UOFFSET"),
    ("PT_TEMP", "U24V"),
    ("U12V", "USER"),
    ("TMP_TYPE", "f_STATOR"),
    ("TMP_ZU", "FAILURE"),
    ("OVLD", None),
)
FIELDS = tuple(name for line in LAYOUT for name in line if name)
SEP = "    ;     "           # 4 spaces, ";", 5 spaces
EOL = "\r\n"

# The record seen with the pump off (2026-12-09, the first of seven identical records)
AT_REST = {
    "CRC": 18591, "PTCK1": 9, "PTCT": 9, "NKORR": 129, "EVZRG": 0, "PSTEU": 127, "PTCK2": 7,
    "Uzwk": 4, "Izwk": 7, "GATE_TIME": 10500, "UOFFSET": 0, "PT_TEMP": 0, "U24V": 153,
    "U12V": 147, "USER": 147, "TMP_TYPE": 9, "f_STATOR": 597, "TMP_ZU": 0, "FAILURE": 0, "OVLD": 0,
}
VERSION = "V2.6"


def field(name, value):
    """Name left-aligned in 9 characters, "=", the number right-aligned in 5. A number wider
    than 5 characters is printed whole (what the unit does then is not known)."""
    return "%-9s=%5d" % (name, round(value))


def format_record(values, version=VERSION, names=None):
    """The whole record as the unit sends it, line ends included: 436 bytes for numbers of at
    most 5 characters. values: {field name: number} for every name of FIELDS. names: {field name:
    the name to print in its place} (a test's record with another name; empty: as seen)."""
    names = names or {}

    def f(name):
        return field(names.get(name, name), values[name])
    lines = []
    for first, second in LAYOUT:
        if first == LAYOUT[0][0]:
            lines.append(f(first) + SEP + version)
        elif second is None:
            lines.append(f(first) + SEP)
        else:
            lines.append(f(first) + SEP + f(second))
    return "".join(line + EOL for line in lines)


@register("nt20_monitor")
class Nt20Monitor(Simulator):
    """One NT 20 controller: the pump model and the listen-only RS-232 port."""

    DEFAULTS = {"baud": 9600, "out_terminator": ""}   # the record carries its own line ends
    OPTIONS = {
        "period_s": 8.0,            # GA 05.208/8: every 8 s; seen: 8 to 10 s, mostly 9
        "rated_speed_hz": 1200.0,   # ASSUMED (72000 rpm), depends on the pump
        "normal_fraction": 0.8,     # NORMAL above 80 % of the target speed (GA 05.208/8)
        "ramp_up_s": 120.0,         # ASSUMED time from 0 to the rated speed
        "run_down_s": 300.0,        # ASSUMED time from the rated speed to 0 after a stop
        "brake_s": 60.0,            # ASSUMED time from the rated speed to 0 after a failure
        "accel_current_a": 2.5,     # ASSUMED motor current while accelerating
        "normal_current_a": 0.6,    # ASSUMED motor current at speed
        "current_noise_a": 0.02,
        "version": VERSION,         # seen: the text of line 1
        "names": {},                # for tests: {field: another name printed in its place}
        "state_start": 3,           # seen: TMP_ZU from the pump's start
        "state_mid": 4,             # seen: TMP_ZU from f_STATOR mid_hz
        "mid_hz": 482.0,            # seen: the first record with 4 had f_STATOR 482
        "state_speed": 5,           # seen: TMP_ZU from f_STATOR speed_hz and at full speed
        "speed_hz": 595.0,          # seen: the first record with 5 had f_STATOR 595
        "rundown_state": 0,         # TMP_ZU while the rotor turns after a stop or a failure:
                                    # seen 0 after a STOP from full speed (2026-12-09), the
                                    # value of a failure ASSUMED; f_STATOR keeps its value
        "f_stator_start": 597,      # seen: f_STATOR with the pump standing, before any run
        # Izwk, "the load" (the owner, 2026-12-09), shaped after the one run seen; the numbers
        # are seen, the shape between them is the emulation's choice:
        "load_rest": 7,             # seen: with the pump standing, and with the next record after STOP
        "load_start": 185,          # seen 176 to 193 early in the run-up; here: while TMP_ZU is 3
        "load_accel": 140,          # seen 136 to 144 later in the run-up; here: while TMP_ZU is 4
        "load_speed": 20,           # seen 19 to 20 at speed
        "load_settle_s": 106.0,     # seen: from 141 to 20 within 106 s of reaching speed;
                                    # here a straight line from load_accel to load_speed
        "opta_host": "127.0.0.1",   # where the Opta simulator's control port is
        "opta_port": 0,             # its control port, 0 = no coupling
        "run_signal": "r1",         # Opta relay read: 1 = run
        "normal_signal": "n1",      # Opta inputs written
        "accel_signal": "a1",
        "failure_signal": "f1",
        "couple_s": 0.25,           # exchange period with the Opta
    }

    def setup(self):
        o = self.options
        for key in ("period_s", "rated_speed_hz", "ramp_up_s", "run_down_s", "brake_s", "couple_s",
                    "load_settle_s"):
            if o[key] <= 0:
                raise ConfigError("%s: %s must be positive" % (self.name, key))
        unknown = sorted(set(o["names"]) - set(FIELDS))
        if unknown:
            raise ConfigError("%s: names: no such field %s" % (self.name, ", ".join(unknown)))
        if self.out_term:
            raise ConfigError("%s: out_terminator must be empty: the record carries its own line ends"
                              % self.name)
        self.run = self.add_signal("run", 0.0)
        self.speed = self.add_signal("speed", 0.0, lo=0.0)
        self.current = self.add_signal("current", 0.0, noise=o["current_noise_a"], lo=0.0)
        self.normal = self.add_signal("normal", 0.0)
        self.accel = self.add_signal("accel", 0.0)
        self.failure = self.add_signal("failure", 0.0)
        rest = dict(AT_REST, f_STATOR=o["f_stator_start"])
        self.fields = {name: self.add_signal(name, float(rest[name])) for name in FIELDS}
        self.cut = self.add_signal("cut", 0.0)
        self.failed = False
        self.started = False        # the pump has been started and its rotor has not stopped
        self.at_speed_s = 0.0       # seconds in state_speed since it was reached (for Izwk)
        self.next_record = 0.0
        self.coupled = False        # True after the first successful exchange with the Opta
        self.add_coupling(self._pump)

    # --- the pump model -----------------------------------------------------------------------

    def _pump(self, dt, signals):
        o = self.options
        rated = o["rated_speed_hz"]
        run = self.run.value >= 0.5
        if self.failed and not run:          # STOP resets a failure
            self.failed = False
            self.clear_faults("trip")
            self.log.info("failure reset by stop")
        speed = self.speed.value
        if self.failed:
            speed -= rated / o["brake_s"] * dt
        elif run:
            speed = min(rated, speed + rated / o["ramp_up_s"] * dt)
        else:
            speed -= rated / o["run_down_s"] * dt
        self.speed.target = max(0.0, speed)
        speed = self.speed.value
        at_speed = speed >= o["normal_fraction"] * rated
        accel = run and not self.failed and not at_speed
        self.normal.target = 1.0 if at_speed and not self.failed else 0.0
        self.accel.target = 1.0 if accel else 0.0
        self.failure.target = 1.0 if self.failed else 0.0
        self.current.target = (o["accel_current_a"] if accel else
                               o["normal_current_a"] if run and not self.failed and speed > 0 else 0.0)
        self._record_fields(run and not self.failed, speed, dt)

    def _record_fields(self, driven, speed, dt=0.0):
        """TMP_ZU and f_STATOR as seen while the pump starts and runs; ASSUMED for the run-down.
        Izwk (the load) follows the state: the numbers seen, the shape the emulation's choice."""
        o = self.options
        if driven:
            self.started = True
            state = (o["state_speed"] if speed >= o["speed_hz"] else
                     o["state_mid"] if speed >= o["mid_hz"] else o["state_start"])
        elif self.started and speed > 0:
            state = o["rundown_state"]
        else:
            self.started = False
            state = 0
        self.fields["TMP_ZU"].target = state
        if state != 0:
            self.fields["f_STATOR"].target = round(speed)
        if driven and state == o["state_speed"]:
            self.at_speed_s += dt
            part = max(0.0, 1.0 - self.at_speed_s / o["load_settle_s"])
            load = o["load_speed"] + (o["load_accel"] - o["load_speed"]) * part
        else:
            self.at_speed_s = 0.0
            load = (o["load_accel"] if driven and state == o["state_mid"] else
                    o["load_start"] if driven else o["load_rest"])
        self.fields["Izwk"].target = round(load)

    def state(self):
        if self.failed:
            return "ERR"
        if self.accel.value:
            return "ACC"
        return "NOR" if self.normal.value and self.run.value >= 0.5 else "STP"

    def trip(self, unit):
        self.failed = True
        self.step_couplings()

    # --- the RS-232 data output ---------------------------------------------------------------

    def record(self):
        """The next record as bytes, cut once if the signal cut says so."""
        text = format_record({name: sig.value for name, sig in self.fields.items()},
                             self.options["version"], self.options["names"]).encode("ascii")
        n = int(round(self.cut.value))
        if n:
            self.cut.release()
            self.cut.target = 0.0
            text = text[:n] if n > 0 else text[n:]
        return text

    def tick(self, now):
        if now >= self.next_record:
            self.send(self.record())
            self.next_record = now + self.options["period_s"]
        # wake often enough that the contacts follow the speed between two records
        return min(self.next_record, now + 0.1)

    # --- coupling with the Opta through its control port ---------------------------------------

    async def start(self, host="0.0.0.0"):
        await super().start(host)
        if self.options["opta_port"]:
            self._tasks.append(asyncio.ensure_future(self._exchange_loop()))

    def contacts(self):
        o = self.options
        return {o["normal_signal"]: self.normal.value, o["accel_signal"]: self.accel.value,
                o["failure_signal"]: self.failure.value}

    async def _exchange_loop(self):
        o = self.options
        while True:
            try:
                reader, writer = await asyncio.open_connection(o["opta_host"], o["opta_port"])
            except OSError as exc:
                self.log.warning("Opta control port %s:%d: %s", o["opta_host"], o["opta_port"], exc)
                await asyncio.sleep(1.0)
                continue

            async def call(req):
                writer.write((json.dumps(req) + "\n").encode())
                reply = json.loads(await reader.readline() or b"{}")
                if not reply.get("ok"):
                    raise ConnectionError("Opta control port: %s" % reply.get("error", "closed"))
                return reply

            try:
                while True:
                    reply = await call({"cmd": "get", "signal": o["run_signal"]})
                    self.run.target = 1.0 if reply["value"] >= 0.5 else 0.0
                    self.step_couplings()
                    for name, value in self.contacts().items():
                        await call({"cmd": "set", "signal": name, "value": value})
                    if not self.coupled:
                        self.coupled = True
                        self.log.info("coupled to the Opta at %s:%d", o["opta_host"], o["opta_port"])
                    await asyncio.sleep(o["couple_s"])
            except (OSError, ConnectionError, ValueError, KeyError) as exc:
                self.log.warning("exchange with the Opta failed: %s", exc)
                writer.close()
                await asyncio.sleep(1.0)
