"""The configuration file of the sequence service: read, checked, turned into plain objects.

No EPICS import. Every key is known: an unknown key, a missing one or a value of the wrong kind
refuses the whole file, with the place named ("sequences[0].steps[2].until[0]: unknown key
'valu'"), before the service connects to anything. Format: docs/emulation/SEQUENCE.md, section 3.
"""
import math
import re

import yaml

NAME_MAX = 39          # a step's name is shown in a stringin record (40 bytes with the end)
SLOTS = 12             # step slots in sequence.db (s1 to s12)
OPERATORS = ("<", "<=", ">", ">=", "==", "!=")
PREFIX = re.compile(r"^[A-Za-z0-9_:-]+$")


class ConfigError(Exception):
    pass


class Condition:
    """A PV, an operator and a value. A text value compares with the record's state string
    (an enum), a number with the value."""

    def __init__(self, pv, op, value, text=None):
        self.pv, self.op, self.value, self.text = pv, op, value, text

    def words(self):
        return "%s %s %s" % (self.pv, self.op, self.value)


class Put:
    def __init__(self, pv, value):
        self.pv, self.value = pv, value


class Step:
    def __init__(self, name, put=None, reason=None, until=(), confirm=False, limit=None, keep=()):
        self.name, self.put, self.reason = name, put, reason
        self.until, self.confirm, self.limit, self.keep = list(until), confirm, limit, list(keep)


class Sequence:
    def __init__(self, prefix, title, preconditions, steps):
        self.prefix, self.title = prefix, title
        self.preconditions, self.steps = preconditions, steps

    def pvs(self):
        """Every PV the sequence names, in the order they appear."""
        names = [c.pv for c in self.preconditions]
        for step in self.steps:
            if step.put:
                names.append(step.put.pv)
            if step.reason:
                names.append(step.reason)
            names += [c.pv for c in step.until + step.keep]
        return list(dict.fromkeys(names))

    def switches(self):
        """One line per step that writes a request: what a start will switch."""
        return ["%d %s: %s := %g" % (n, s.name, s.put.pv, s.put.value)
                for n, s in enumerate(self.steps, 1) if s.put]


class Settings:
    def __init__(self, period_s, accept_s, keep_grace_s):
        self.period_s, self.accept_s, self.keep_grace_s = period_s, accept_s, keep_grace_s


class Config:
    def __init__(self, settings, sequences):
        self.settings, self.sequences = settings, sequences


# --- checks ---------------------------------------------------------------------------------------

def _mapping(data, where, required, optional=()):
    if not isinstance(data, dict):
        raise ConfigError("%s: a mapping is needed, not %r" % (where, data))
    for key in data:
        if key not in required and key not in optional:
            raise ConfigError("%s: unknown key %r" % (where, key))
    for key in required:
        if key not in data:
            raise ConfigError("%s: key %r missing" % (where, key))
    return data


def _number(value, where, positive=True):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ConfigError("%s: a number is needed, not %r" % (where, value))
    if positive and value <= 0:
        raise ConfigError("%s: must be above 0, not %r" % (where, value))
    return float(value)


def _pv(value, where):
    if not isinstance(value, str) or not value or any(c.isspace() for c in value):
        raise ConfigError("%s: a PV name is needed, not %r" % (where, value))
    return value


def _text(value, where, limit=None):
    if not isinstance(value, str) or not value.strip():
        raise ConfigError("%s: a text is needed, not %r" % (where, value))
    if limit and len(value) > limit:
        raise ConfigError("%s: at most %d characters, not %d (%r)" % (where, limit, len(value), value))
    return value


def _condition(data, where, with_text=False):
    _mapping(data, where, ("pv", "op", "value") + (("text",) if with_text else ()))
    op = data["op"]
    if op not in OPERATORS:
        raise ConfigError("%s.op: one of %s, not %r" % (where, " ".join(OPERATORS), op))
    value = data["value"]
    if isinstance(value, str):
        if op not in ("==", "!="):
            raise ConfigError("%s: a text value (a state word) compares with == or != only" % where)
    else:
        value = _number(value, where + ".value", positive=False)
    text = _text(data["text"], where + ".text", 120) if with_text else None
    return Condition(_pv(data["pv"], where + ".pv"), op, value, text)


def _conditions(data, where):
    if not isinstance(data, list) or not data:
        raise ConfigError("%s: a list of at least one condition is needed" % where)
    return [_condition(c, "%s[%d]" % (where, i)) for i, c in enumerate(data)]


def _step(data, where):
    _mapping(data, where, ("name",), ("put", "reason", "until", "confirm", "limit", "keep"))
    name = _text(data["name"], where + ".name", NAME_MAX)
    put = None
    if "put" in data:
        p = _mapping(data["put"], where + ".put", ("pv", "value"))
        put = Put(_pv(p["pv"], where + ".put.pv"), _number(p["value"], where + ".put.value", positive=False))
    reason = None
    if "reason" in data:
        if not put:
            raise ConfigError("%s.reason: only with put (the request's reason record)" % where)
        reason = _pv(data["reason"], where + ".reason")
    until = _conditions(data["until"], where + ".until") if "until" in data else []
    confirm = data.get("confirm", False)
    if not isinstance(confirm, bool):
        raise ConfigError("%s.confirm: true or false, not %r" % (where, confirm))
    if not (put or until or confirm):
        raise ConfigError("%s: a step needs put, until or confirm" % where)
    if (until or confirm) and "limit" not in data:
        raise ConfigError("%s: key 'limit' missing (every wait has a time limit)" % where)
    limit = _number(data["limit"], where + ".limit") if "limit" in data else None
    keep = []
    if "keep" in data:
        if data["keep"] is True:
            if not until:
                raise ConfigError("%s.keep: true needs until (it keeps the until conditions)" % where)
            keep = until
        elif isinstance(data["keep"], list):
            keep = _conditions(data["keep"], where + ".keep")
        else:
            raise ConfigError("%s.keep: true or a list of conditions, not %r" % (where, data["keep"]))
    return Step(name, put, reason, until, confirm, limit, keep)


def _sequence(data, where):
    _mapping(data, where, ("prefix", "title", "steps"), ("preconditions",))
    prefix = data["prefix"]
    if not isinstance(prefix, str) or not PREFIX.match(prefix):
        raise ConfigError("%s.prefix: a PV prefix is needed, not %r" % (where, prefix))
    title = _text(data["title"], where + ".title", 60)
    pre = data.get("preconditions") or []
    if not isinstance(pre, list):
        raise ConfigError("%s.preconditions: a list is needed" % where)
    preconditions = [_condition(c, "%s.preconditions[%d]" % (where, i), with_text=True) for i, c in enumerate(pre)]
    steps = data["steps"]
    if not isinstance(steps, list) or not steps:
        raise ConfigError("%s.steps: a list of at least one step is needed" % where)
    if len(steps) > SLOTS:
        raise ConfigError("%s.steps: at most %d steps (the slots of sequence.db), not %d" % (where, SLOTS, len(steps)))
    return Sequence(prefix, title, preconditions, [_step(s, "%s.steps[%d]" % (where, i)) for i, s in enumerate(steps)])


def make(data):
    """A checked Config from the parsed YAML."""
    _mapping(data, "file", ("period_s", "accept_s", "keep_grace_s", "sequences"))
    settings = Settings(_number(data["period_s"], "period_s"), _number(data["accept_s"], "accept_s"),
                        _number(data["keep_grace_s"], "keep_grace_s"))
    seqs = data["sequences"]
    if not isinstance(seqs, list) or not seqs:
        raise ConfigError("sequences: a list of at least one sequence is needed")
    sequences = [_sequence(s, "sequences[%d]" % i) for i, s in enumerate(seqs)]
    prefixes = [s.prefix for s in sequences]
    if len(set(prefixes)) != len(prefixes):
        raise ConfigError("sequences: a prefix appears twice: %s" % prefixes)
    return Config(settings, sequences)


def load(path):
    with open(path, encoding="utf-8") as handle:
        try:
            data = yaml.safe_load(handle)
        except yaml.YAMLError as exc:
            raise ConfigError("%s: not YAML: %s" % (path, exc))
    try:
        return make(data)
    except ConfigError as exc:
        raise ConfigError("%s: %s" % (path, exc))
