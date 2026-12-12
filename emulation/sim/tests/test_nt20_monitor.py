"""nt20_monitor: pump model, relays, the talk-only record output and the coupling to the Opta."""

import unittest

from helpers import LineClient, wait_until

from mist2sim.control import ControlClient
from mist2sim.core import ConfigError, FakeClock, SimThread, build
from mist2sim.devices.nt20_monitor import AT_REST, FIELDS, format_record

FAST = {"ramp_up_s": 10.0, "run_down_s": 20.0, "brake_s": 5.0, "rated_speed_hz": 1000.0,
        "current_noise_a": 0.0}

# The record seen on hardware with the pump off (lab session, 2026-12-09, docs/emulation/STATUS.md),
# byte for byte: 11 lines, each ended by CR LF; line 11 ends with 4 spaces, ";" and 5 spaces.
SEEN = (
    b"CRC      =18591    ;     V2.6\r\n"
    b"PTCK1    =    9    ;     PTCT     =    9\r\n"
    b"NKORR    =  129    ;     EVZRG    =    0\r\n"
    b"PSTEU    =  127    ;     PTCK2    =    7\r\n"
    b"Uzwk     =    4    ;     Izwk     =    7\r\n"
    b"GATE_TIME=10500    ;     UOFFSET  =    0\r\n"
    b"PT_TEMP  =    0    ;     U24V     =  153\r\n"
    b"U12V     =  147    ;     USER     =  147\r\n"
    b"TMP_TYPE =    9    ;     f_STATOR =  597\r\n"
    b"TMP_ZU   =    0    ;     FAILURE  =    0\r\n"
    b"OVLD     =    0    ;     \r\n"
)


def nt20(clock=None, **options):
    return build({"name": "nt20", "type": "nt20_monitor", "port": 0, "control_port": 0,
                  "options": dict(FAST, **options)}, clock=clock)


def contacts(sim):
    return [sim.signals[n].value for n in ("normal", "accel", "failure")]


def zu_f(sim):
    return sim.signals["TMP_ZU"].value, sim.signals["f_STATOR"].value


class RecordTest(unittest.TestCase):
    def test_the_record_seen_with_the_pump_off(self):
        self.assertEqual(len(SEEN), 436)
        self.assertEqual([len(l) + 2 for l in SEEN.split(b"\r\n")[:-1]], [31] + [42] * 9 + [27])
        text = format_record(AT_REST, "V2.6").encode("ascii")
        self.assertEqual(len(text), 436)
        self.assertEqual(text, SEEN)
        self.assertEqual(len(FIELDS), 20)

    def test_the_simulator_sends_it_at_rest(self):
        sim = nt20()
        self.assertEqual(sim.tick(0.0), 0.1)
        self.assertEqual(sim.outbox, [SEEN])               # no line end added by the core
        self.assertEqual(sim.process(b"anything"), [])     # it never answers

    def test_wider_and_negative_numbers_are_printed_whole(self):
        text = format_record(dict(AT_REST, Uzwk=123456, Izwk=-12))
        self.assertIn("Uzwk     =123456    ;     Izwk     =  -12\r\n", text)
        self.assertEqual(len(text), 437)

    def test_every_field_is_a_signal_the_control_port_sets(self):
        sim = nt20()
        for name in FIELDS:
            self.assertEqual(sim.signals[name].value, AT_REST[name])
        sim.signals["GATE_TIME"].force(2970)
        sim.tick(0.0)
        self.assertIn(b"GATE_TIME= 2970    ;", sim.outbox[0])

    def test_cut_once_at_the_head_or_the_tail(self):
        sim = nt20()
        sim.signals["cut"].force(200)
        sim.tick(0.0)
        sim.signals["cut"].force(-100)
        sim.tick(8.0)
        sim.tick(16.0)
        self.assertEqual(sim.outbox, [SEEN[:200], SEEN[-100:], SEEN])
        self.assertEqual(sim.signals["cut"].value, 0)

    def test_period(self):
        sim = nt20()
        sim.tick(0.0)
        self.assertEqual(sim.tick(5.0), 5.1)               # next record due at 8 s
        self.assertEqual(len(sim.outbox), 1)
        sim.tick(8.0)
        self.assertEqual(len(sim.outbox), 2)

    def test_another_name_in_a_fields_place(self):
        sim = nt20(names={"Izwk": "Izwx"})
        sim.tick(0.0)
        self.assertEqual(sim.outbox, [SEEN.replace(b"Izwk", b"Izwx")])
        with self.assertRaises(ConfigError):
            nt20(names={"nothing": "x"})

    def test_a_line_end_of_the_core_is_refused(self):
        with self.assertRaises(ConfigError):
            build({"name": "nt20", "type": "nt20_monitor", "port": 0, "out_terminator": "\r\n"})


class ModelTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.sim = nt20(self.clock)

    def advance(self, seconds, step=0.1):
        for _ in range(int(round(seconds / step))):
            self.clock.advance(step)
            self.sim.step_couplings()

    def test_start_accelerate_normal_stop(self):
        sim = self.sim
        self.advance(1)
        self.assertEqual(contacts(sim), [0, 0, 0])
        sim.run.target = 1
        self.advance(1)
        self.assertEqual(contacts(sim), [0, 1, 0])
        self.assertAlmostEqual(sim.speed.value, 100.0, delta=1)
        self.assertEqual(sim.current.value, 2.5)
        self.advance(7.5)                                 # 850 Hz, above 80 %
        self.assertEqual(contacts(sim), [1, 0, 0])
        self.advance(5)
        self.assertEqual(sim.speed.value, 1000.0)
        self.assertEqual(sim.current.value, 0.6)
        sim.run.target = 0
        self.advance(2)                                   # runs down: 900 Hz, still NORMAL
        self.assertEqual(contacts(sim), [1, 0, 0])
        self.assertEqual(sim.current.value, 0.0)
        self.advance(20)
        self.assertEqual((contacts(sim), sim.speed.value), ([0, 0, 0], 0.0))

    def test_tmp_zu_and_f_stator_as_seen(self):
        """597 at the start with the pump standing; 3 from the start, 4 from 482, 5 from 595, the
        speed while running; from the stop on TMP_ZU 0 at once, while the rotor still coasts, and
        f_STATOR the value of the stop (both seen 2026-12-09 after a STOP from full speed)."""
        sim = self.sim
        self.assertEqual(zu_f(sim), (0, 597))
        sim.run.target = 1
        self.advance(0.5)                                 # 50 Hz
        self.assertEqual(zu_f(sim), (3, 50))
        self.advance(4.3)                                 # 480 Hz
        self.assertEqual(zu_f(sim)[0], 3)
        self.advance(0.1)                                 # 490 Hz
        self.assertEqual(zu_f(sim), (4, 490))
        self.advance(1.1)                                 # 600 Hz
        self.assertEqual(zu_f(sim), (5, 600))
        self.advance(5)
        self.assertEqual(zu_f(sim), (5, 1000))
        sim.run.target = 0
        self.advance(1)                                   # 950 Hz, coasting
        self.assertEqual(zu_f(sim), (0, 1000))            # f_STATOR keeps the value of the stop
        self.advance(25)
        self.assertEqual((sim.speed.value,) + zu_f(sim), (0.0, 0, 1000))

    def test_izwk_the_load(self):
        """7 standing; load_start in state 3, load_accel in 4, then a straight line down to
        load_speed over load_settle_s at speed; 7 again at once after the stop."""
        sim = nt20(self.clock, load_settle_s=10.0)
        self.sim = sim
        izwk = lambda: sim.signals["Izwk"].value
        self.assertEqual(izwk(), 7)
        sim.run.target = 1
        self.advance(0.5)
        self.assertEqual((zu_f(sim)[0], izwk()), (3, 185))
        self.advance(4.4)                                 # 490 Hz
        self.assertEqual((zu_f(sim)[0], izwk()), (4, 140))
        self.advance(1.1)                                 # 600 Hz, at speed
        self.assertEqual(zu_f(sim)[0], 5)
        self.assertGreater(izwk(), 100)
        self.advance(5)
        self.assertTrue(70 < izwk() < 90, izwk())         # half way: 80
        self.advance(6)
        self.assertEqual(izwk(), 20)
        sim.run.target = 0
        self.advance(0.5)
        self.assertEqual((zu_f(sim)[0], izwk()), (0, 7))  # the rotor still turns

    def test_rundown_state_is_a_configuration_value(self):
        sim = nt20(self.clock, rundown_state=7)
        self.sim = sim
        sim.run.target = 1
        self.advance(15)
        sim.run.target = 0
        self.advance(2)                                   # 900 Hz
        self.assertEqual(zu_f(sim), (7, 900))
        self.advance(20)                                  # stands: 0, the last value followed
        self.assertEqual(zu_f(sim)[0], 0)
        self.assertLessEqual(zu_f(sim)[1], 10)

    def test_the_other_fields_keep_their_values_while_running(self):
        sim = self.sim
        sim.run.target = 1
        self.advance(15)
        for name in FIELDS:
            if name not in ("TMP_ZU", "f_STATOR", "Izwk"):
                self.assertEqual(sim.signals[name].value, AT_REST[name], name)

    def test_trip_latches_until_stop(self):
        sim = self.sim
        sim.run.target = 1
        self.advance(12)
        sim.add_fault("trip")
        self.assertEqual(contacts(sim), [0, 0, 1])
        self.advance(2)                                   # brakes: 200 Hz/s
        self.assertAlmostEqual(sim.speed.value, 600.0, delta=1)
        self.assertEqual(sim.state(), "ERR")
        self.assertEqual(zu_f(sim), (0, 1000))            # ASSUMED: as after a stop
        self.advance(10)
        self.assertEqual(contacts(sim), [0, 0, 1])        # still failed while run is on
        sim.run.target = 0
        self.advance(0.1)
        self.assertEqual(contacts(sim), [0, 0, 0])
        self.assertEqual(sim.fault_list(), [])            # the stop also ended the fault


class TcpTest(unittest.TestCase):
    def test_records_on_the_line_silent_and_garbage(self):
        sim = nt20(period_s=1.0)          # a record takes 0.45 s at 9600 baud
        with SimThread([sim]):
            c = LineClient(sim.port, term=b"\r\n")
            self.addCleanup(c.close)
            self.assertEqual(c.readline(2.5), b"CRC      =18591    ;     V2.6")
            for line in SEEN.split(b"\r\n")[1:-1]:
                self.assertEqual(c.readline(1.0), line)
            with ControlClient("127.0.0.1", sim.control_port) as ctl:
                ctl.set("cut", -60)                       # the tail of a record: its last 2 lines
                self.assertTrue(wait_until(lambda: c.readline(1.0) == b"OVLD     =    0    ;     ", 2.0))
                ctl.fault("silent")
                while c.readline(0.7) is not None:        # what was on its way
                    pass
                self.assertIsNone(c.readline(1.5))
                ctl.clear()
                self.assertIsNotNone(c.readline(2.0))
                ctl.fault("garbage")                      # the whole record garbled, no line end
                self.assertTrue(wait_until(lambda: c.readline(0.5) is None, 3.0))
                ctl.clear()

    def test_coupled_to_an_opta(self):
        opta = build({"name": "opta", "type": "libcom1", "port": 0, "control_port": 0,
                      "out_terminator": "\n", "options": {
                          "identity": "TurboOpta", "number_format": "g", "channels": [
                              {"id": "r1", "behaviour": "relay"},
                              {"id": "n1"}, {"id": "a1"}, {"id": "f1"}]}})
        with SimThread([opta]):
            pump = nt20(opta_port=opta.control_port, couple_s=0.05)
            with SimThread([pump]):
                c = LineClient(opta.port)
                self.addCleanup(c.close)
                self.assertTrue(wait_until(lambda: pump.coupled, 2.0))
                self.assertEqual(c.ask(b"Sr11"), b"ok")
                self.assertTrue(wait_until(lambda: c.ask(b"A") == b"o1:0:1:0", 2.0))
                with ControlClient("127.0.0.1", pump.control_port) as ctl:
                    ctl.fault("trip")
                self.assertTrue(wait_until(lambda: c.ask(b"A") == b"o1:0:0:1", 2.0))
                self.assertEqual(c.ask(b"Sr10"), b"ok")
                self.assertTrue(wait_until(lambda: c.ask(b"A") == b"o0:0:0:0", 2.0))


if __name__ == "__main__":
    unittest.main()
