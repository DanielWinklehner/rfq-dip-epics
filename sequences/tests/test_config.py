"""The configuration file: the repository's own file is valid and as the brief and the owner's
words say; every kind of mistake refuses the whole file, with the place named. No EPICS."""
import copy
import os
import tempfile
import unittest

import yaml

from mist2seq import config as C

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_FILE = os.path.join(HERE, "..", "config", "mist2.yaml")


def raw():
    with open(REPO_FILE, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


class RepositoryFile(unittest.TestCase):
    def setUp(self):
        self.cfg = C.load(REPO_FILE)
        self.seq = self.cfg.sequences[0]

    def test_it_loads_with_the_vacuum_start(self):
        self.assertEqual(self.seq.prefix, "SEQ-VACSTART")
        self.assertEqual(len(self.seq.steps), 9)
        self.assertEqual(len(self.seq.preconditions), 7)

    def test_no_step_writes_the_big_turbopump(self):
        """The owner starts the big turbopump at its controller (answer 94): no request of TURBO1
        or TURBO2 is written by any step, in any sequence of the file."""
        for seq in self.cfg.sequences:
            for step in seq.steps:
                if step.put:
                    self.assertFalse(step.put.pv.startswith(("TURBO1:", "TURBO2:")), step.put.pv)
        with open(REPO_FILE, encoding="utf-8") as handle:
            self.assertNotIn("TURBO1:start:set", handle.read())

    def test_the_owners_order(self):
        """Backing on - foreline valve open - little turbo on - big turbo on (answer 69); the AIM
        after the big turbopump (P92)."""
        puts = [s.put.pv for s in self.seq.steps if s.put]
        self.assertEqual(puts, ["TIC:backing:start:set", "VALVE:s1:set", "TIC:turbo:start:set", "TIC:gauge2:on:set"])
        names = [s.name for s in self.seq.steps]
        self.assertLess(names.index("Start big turbopump at its controller"), names.index("AIM on"))
        self.assertTrue(self.seq.steps[names.index("Start big turbopump at its controller")].confirm)

    def test_every_wait_has_a_limit_and_names_fit(self):
        for step in self.seq.steps:
            self.assertLessEqual(len(step.name), C.NAME_MAX)
            if step.until or step.confirm:
                self.assertIsNotNone(step.limit)

    def test_switches_lists_the_four_requests(self):
        lines = self.seq.switches()
        self.assertEqual(len(lines), 4)
        self.assertTrue(lines[0].startswith("1 Backing pump on: TIC:backing:start:set := 1"))


class Refused(unittest.TestCase):
    def refused(self, change, words):
        data = raw()
        change(data)
        with self.assertRaises(C.ConfigError) as caught:
            C.make(data)
        self.assertIn(words, str(caught.exception))

    def step(self, n):
        return lambda d: d["sequences"][0]["steps"][n]

    def test_unknown_keys(self):
        self.refused(lambda d: d.update(perod_s=1), "file: unknown key 'perod_s'")
        self.refused(lambda d: d["sequences"][0].update(extra=1), "sequences[0]: unknown key 'extra'")
        self.refused(lambda d: d["sequences"][0]["steps"][2].update(untill=[]), "sequences[0].steps[2]: unknown key 'untill'")
        self.refused(lambda d: d["sequences"][0]["steps"][1]["until"][0].update(valu=1),
                     "sequences[0].steps[1].until[0]: unknown key 'valu'")

    def test_missing_keys(self):
        self.refused(lambda d: d.pop("accept_s"), "file: key 'accept_s' missing")
        self.refused(lambda d: d["sequences"][0]["steps"][1].pop("limit"), "steps[1]: key 'limit' missing")
        self.refused(lambda d: d["sequences"][0]["steps"][0].pop("name"), "steps[0]: key 'name' missing")
        self.refused(lambda d: d["sequences"][0]["preconditions"][0].pop("text"), "preconditions[0]: key 'text' missing")

    def test_bad_values(self):
        self.refused(lambda d: d["sequences"][0]["steps"][0].update(name="x" * 40), "at most 39 characters")
        self.refused(lambda d: d["sequences"][0]["steps"][1]["until"][0].update(op="=<"), ".op: one of")
        self.refused(lambda d: d["sequences"][0]["steps"][1]["until"][0].update(op="<", value="low"),
                     "compares with == or != only")
        self.refused(lambda d: d["sequences"][0]["steps"][1].update(limit=-1), "must be above 0")
        self.refused(lambda d: d["sequences"][0]["steps"][1].update(limit="10"), "a number is needed")
        self.refused(lambda d: d["sequences"][0]["steps"][1].update(keep="yes"), "keep: true or a list")
        self.refused(lambda d: d["sequences"][0]["steps"][6].update(keep=True), "keep: true needs until")
        self.refused(lambda d: d["sequences"][0]["steps"][1].update(reason="X:r"), "reason: only with put")
        self.refused(lambda d: d["sequences"][0]["steps"][6].update(confirm="yes"), "confirm: true or false")
        self.refused(lambda d: d["sequences"][0]["steps"][6].pop("confirm"), "a step needs put, until or confirm")
        self.refused(lambda d: d["sequences"][0].update(prefix="SEQ VAC"), "prefix: a PV prefix is needed")
        self.refused(lambda d: d["sequences"][0]["steps"].extend(copy.deepcopy(d["sequences"][0]["steps"][:4])),
                     "at most 12 steps")
        self.refused(lambda d: d["sequences"].append(copy.deepcopy(d["sequences"][0])), "a prefix appears twice")

    def test_not_yaml(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "bad.yaml")
            with open(path, "w") as handle:
                handle.write("period_s: [1\n")
            with self.assertRaises(C.ConfigError):
                C.load(path)


if __name__ == "__main__":
    unittest.main()
