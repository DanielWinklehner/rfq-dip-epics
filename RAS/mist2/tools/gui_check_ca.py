"""Channel Access and simulator side of tools/gui-check.sh.

Runs in the tools container of the emulation (pyepics, mist2sim on the path),
with the repository at /repo. Every name comes from the registry.

    read OUT.json               value, severity and connection of every PV
    fault SIM[:UNIT] ...        make simulators (or one unit) silent
    clear SIM[:UNIT] ...        clear their faults
    set SIM SIGNAL VALUE        hold a simulator signal (the interlock's input)
    release SIM SIGNAL          give it back to the simulator
    switches SIM CHANNEL        print the simulator's signals of the closed-end and
                                open-end switch that follow CHANNEL, and their gate
    interlock                   print the simulator and the signal of the interlock's
                                input, and the permit PV (T37: the vacuum Opta, i8)
    get PV                      print the PV's value (as a string)
    put PV VALUE                write VALUE and wait for the write to complete
    beat PV SECONDS             add 1 to PV once a second for that long, as the
                                logger does with its counter (a stand-in)
    wait PV VALUE [SECONDS]     until PV reads VALUE (as a string), exit 1 if not
    hold PV VALUE SECONDS       PV reads VALUE all that time, exit 1 if not
    sequence                    print the device of class sequence and the simulators and
                                signals of its two gauges (the vacuum start, T39)
    cart rest|turbo|run         the TIC cart at rest (both pumps off, the AIM off, the
                                foreline valve closed); once its turbopump is started,
                                at speed at once; or running again (both pumps on, the
                                turbopump at speed, the AIM on, the valve closed)
    compare A.json B.json GUI.json
                                check the GUI's values against two reads that
                                bracket it in time; prints one line per failure
"""
import json
import math
import sys
import time

import epics
from mist2sim.control import ControlClient

REGISTRY = "/repo/RAS/mist2/ReactApp/src/registry/registry.json"
registry = json.load(open(REGISTRY))


def all_pvs():
    """Every PV of the registry: IOC records and every device record."""
    out = {}
    for ioc in registry["iocs"].values():
        out.update(ioc["pvs"])
    for device in registry["devices"].values():
        out.update(device["pvs"])
    return out


def field_name(name, info):
    return name + ".VAL$" if info["type"] in ("lsi", "lso") else name


def read(path):
    infos = all_pvs()
    pvs = {name: epics.PV(field_name(name, info), form="ctrl") for name, info in infos.items()}
    deadline = time.time() + 5
    for pv in pvs.values():
        pv.wait_for_connection(max(0.1, deadline - time.time()))
    result = {}
    for name, pv in pvs.items():
        if not pv.connected:
            result[name] = {"connected": False}
            continue
        number = pv.get(use_monitor=False, timeout=2)
        array = infos[name]["type"] in ("aai", "waveform")
        result[name] = {
            "connected": True,
            "text": pv.get(as_string=True, use_monitor=False, timeout=2),
            # NaN is no JSON number (the browser side reads this file): None, and "nan" says so
            "number": number if isinstance(number, (int, float)) and not math.isnan(number) else None,
            "nan": isinstance(number, float) and math.isnan(number),
            "array": [float(x) for x in (number if hasattr(number, "__len__") else [number])] if array else None,
            "long": infos[name]["type"] in ("lsi", "lso"),
            "severity": pv.severity,
            "status": pv.status,
        }
    json.dump(result, open(path, "w"), indent=1)
    print(f"read {len(result)} PVs, {sum(1 for r in result.values() if r['connected'])} connected")


def control(spec):
    name, _, unit = spec.partition(":")
    sim = registry["simulators"][name]
    return ControlClient(sim["host"], sim["control_port"], timeout=5.0), (int(unit) if unit else None)


def fault(specs):
    for spec in specs:
        client, unit = control(spec)
        with client:
            client.fault("silent", unit=unit)
        print(f"silent: {spec}")


def clear(specs):
    for spec in specs:
        client, unit = control(spec)
        with client:
            client.clear(unit=unit)
        print(f"cleared: {spec}")


def signal(name, sig, value=None):
    client, _ = control(name)
    with client:
        if value is None:
            client.release(sig)
            print(f"released: {name} {sig}")
        else:
            client.set(sig, float(value))
            print(f"set: {name} {sig} = {value}")


def switches(sim, channel):
    """The switches of a simulator that follow a relay channel, from its configuration."""
    import glob
    import yaml
    for path in sorted(glob.glob("/repo/emulation/sim/config/*.yaml")):
        entries = yaml.safe_load(open(path))
        for entry in entries if isinstance(entries, list) else []:
            if isinstance(entry, dict) and entry.get("name") == sim:
                found = {c["at"]: c for c in entry["options"]["channels"]
                         if c.get("behaviour") == "switch" and c.get("follows") == channel}
                print(found[0]["id"], found[1]["id"], found[0]["gate"])
                return 0
    print(f"FAIL no switches follow {sim} {channel}", file=sys.stderr)
    return 1


def interlock():
    """The interlock's input: the one simulator whose silence fails the permit (the role open of
    the device of class interlock), and the channel at the place INPUT of its array (the load's
    macro) in the simulator's configuration, whose channels are in query-all order. The same
    rule as emulation/tests/system.py (interlock_input)."""
    import yaml
    found = [d for d in registry["devices"].values() if d["class"] == "interlock"]
    if len(found) != 1:
        print("FAIL %d devices of class interlock" % len(found), file=sys.stderr)
        return 1
    device = found[0]
    permit = device["roles"]["open"]
    sims = sorted({ref.partition(":")[0] for ref in device["pvs"][permit].get("fails_with", [])})
    place = [int(l["macros"]["INPUT"]) for l in device["loads"] if "INPUT" in l["macros"]]
    if len(sims) != 1 or len(place) != 1:
        print("FAIL the interlock's input: simulators %s, places %s" % (sims, place), file=sys.stderr)
        return 1
    with open("/repo/" + registry["simulators"][sims[0]]["config"]) as f:
        entry = next(e for e in yaml.safe_load(f) if e["name"] == sims[0])
    print(sims[0], entry["options"]["channels"][place[0]]["id"], permit)
    return 0


def _sequence():
    """The sequence of the device of class sequence, read with the service's own reader from
    its configuration file, and the TIC's roles in the registry."""
    sys.path.insert(0, "/repo/sequences")
    from mist2seq.config import load
    device = next(i for i, d in registry["devices"].items() if d["class"] == "sequence")
    state = registry["devices"][device]["roles"]["state"]
    config = load("/repo/sequences/config/mist2.yaml")
    seq = next(s for s in config.sequences if state.startswith(s.prefix + ":"))
    return device, seq


def _sim_of(pv):
    for device in registry["devices"].values():
        if pv in device["pvs"]:
            ref = device["pvs"][pv].get("sim") or device["simulators"][0]
            return device, ref.partition(":")[0]
    raise KeyError(pv)


def sequence():
    """The device, then for the foreline gauge and the cross's gauge (the until of steps 2 and
    6): the simulator, its pressure signal and the PV."""
    device, seq = _sequence()
    foreline = seq.steps[1].until[0].pv
    apg = seq.steps[5].until[0].pv
    out = [device]
    for pv in (foreline, apg):
        dev, sim = _sim_of(pv)
        channel = next((c for c, ch in dev.get("channels", {}).items() if ch["roles"].get("p") == pv), None)
        # the TIC's gauge on socket N: its signal gN.pressure; a gauge of its own: pressure
        out += [sim, "g%s.pressure" % channel[len("gauge"):] if channel else "pressure", pv]
    print(" ".join(out))
    return 0


def _tic():
    _, seq = _sequence()
    backing_req, valve_req, turbo_req, aim_req = [s.put.pv for s in seq.steps if s.put]
    dev, sim = _sim_of(backing_req)
    roles = {c: ch["roles"] for c, ch in dev["channels"].items()}
    valve = next(ch["roles"] for d in registry["devices"].values() for ch in d.get("channels", {}).values()
                 if ch["roles"].get("cmd") == valve_req)
    return sim, roles, valve, (backing_req, valve_req, turbo_req, aim_req)


def _wait(test, seconds, what):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if test():
            return True
        time.sleep(0.3)
    print(f"FAIL {what} within {seconds} s")
    return False


def _value(pv, as_string=False):
    return epics.caget(pv, as_string=as_string, use_monitor=False, timeout=3)


def cart(what):
    sim, r, valve, (backing, valve_req, turbo, aim) = _tic()
    client = control(sim)[0]
    ok = True
    with client:
        def cut_short(speed, words):
            client.set("turbo.speed", float(speed))
            client.release("turbo.speed")
            return _wait(lambda: _value(r["turbo"]["state"], True) == words, 10, f"turbopump {words}")
        if what == "rest":
            for pv in (aim, valve_req, turbo):
                epics.caput(pv, 0, wait=True, timeout=10)
            ok &= cut_short(0.0, "Stopped")
            ok &= _wait(lambda: _value(turbo.replace("start:set", "_started")) == 0, 15, "the turbopump start's hold over")
            epics.caput(backing, 0, wait=True, timeout=10)
            ok &= _wait(lambda: all(_value(pv) == 0 for pv in (r["backing"]["run_state"], r["turbo"]["run_state"],
                                                              r["gauge2"]["enable_state"]))
                        and _value(valve["position"], True) == "closed" and _value(valve["agree"], True) == "agrees",
                        15, "the cart at rest")
        elif what == "turbo":
            ok &= _wait(lambda: _value(r["turbo"]["run_state"]) == 1, 60, "the turbopump started")
            ok &= cut_short(100.0, "Running")
        else:
            epics.caput(valve_req, 0, wait=True, timeout=10)
            epics.caput(backing, 1, wait=True, timeout=10)
            ok &= _wait(lambda: _value(r["backing"]["state"], True) == "On", 10, "the backing pump On")
            epics.caput(turbo, 1, wait=True, timeout=10)
            ok &= _wait(lambda: _value(r["turbo"]["run_state"]) == 1, 10, "the turbopump runs")
            ok &= cut_short(100.0, "Running")
            ok &= _wait(lambda: (_value(r["gauge1"]["p"]) or 1.0) <= 1e-2, 15, "the APG at 1e-2 torr or below")
            epics.caput(aim, 1, wait=True, timeout=10)
            ok &= _wait(lambda: _value(r["gauge2"]["enable_state"]) == 1, 10, "the AIM on")
    print(f"{'PASS' if ok else 'FAIL'} the cart {what}")
    return 0 if ok else 1


def same(seen, value):
    a, b = first_number(seen), first_number(value)
    return seen == value or (a is not None and b is not None and abs(a - b) < 1e-6)


def hold(name, value, seconds):
    pv = epics.PV(field_name(name, all_pvs()[name]), form="ctrl")
    deadline = time.time() + float(seconds)
    while time.time() < deadline:
        seen = pv.get(as_string=True, use_monitor=False, timeout=2)
        if not same(seen, value):
            print(f"FAIL {name} = {seen!r}, expected to stay {value!r} for {seconds} s")
            return 1
        time.sleep(0.3)
    print(f"PASS {name} stayed {value} for {seconds} s")
    return 0


def wait(name, value, seconds=15):
    pv = epics.PV(field_name(name, all_pvs()[name]), form="ctrl")
    deadline = time.time() + float(seconds)
    seen = None
    while time.time() < deadline:
        seen = pv.get(as_string=True, use_monitor=False, timeout=2)
        if same(seen, value):
            print(f"PASS {name} = {value}")
            return 0
        time.sleep(0.3)
    print(f"FAIL {name} = {seen!r}, expected {value!r} within {seconds} s")
    return 1


def get(name):
    pv = epics.PV(field_name(name, all_pvs()[name]), form="ctrl")
    value = pv.get(as_string=True, use_monitor=False, timeout=5)
    if value is None:
        print(f"FAIL {name}: no value", file=sys.stderr)
        return 1
    print(value)
    return 0


def put(name, value):
    pv = epics.PV(name)
    number = first_number(value)
    if number is not None and math.isfinite(number) and number == int(number) and "." not in value:
        number = int(number)                 # an integer field (PROC) takes no float
    if not pv.wait_for_connection(5) or pv.put(value if number is None else number, wait=True, timeout=10) is None:
        print(f"FAIL {name} := {value}: not written")
        return 1
    print(f"put: {name} = {value}")
    return 0


def beat(name, seconds):
    pv = epics.PV(name)
    if not pv.wait_for_connection(5):
        print(f"FAIL {name}: not connected")
        return 1
    value = pv.get(use_monitor=False, timeout=2)
    for _ in range(int(seconds)):
        value += 1
        pv.put(value, wait=True, timeout=2)
        time.sleep(1)
    print(f"beat: {name} counted {seconds} times")
    return 0


def first_number(text):
    try:
        return float(text.split()[0])
    except (ValueError, IndexError, AttributeError):
        return None


def near(g, lo, hi, digits):
    slack = 0.25 * max(abs(lo), abs(hi), abs(g)) + 10.0 * 10 ** -digits + 1e-12
    return lo - slack <= g <= hi + slack and not math.isnan(g)


def matches(shown, a, b):
    """The value the GUI showed lies between two CA reads (with some slack for
    noise), or equals one of them as text."""
    gui_text = shown["value"]
    if gui_text in (a["text"], b["text"]):
        return True
    if gui_text == "INVALID":
        return 3 in (a["severity"], b["severity"])
    if a.get("nan") and b.get("nan"):
        # a value that is NaN (an NT 20 speed without a source in the state, T38): the GUI's
        # expert table shows what the PV server sends for it, None
        return gui_text.split(" ")[0] in ("None", "NaN", "nan")
    if a["array"] is not None:
        try:
            g = [float(x) for x in gui_text.split(",")]
        except ValueError:
            return False
        return len(g) == len(a["array"]) and all(
            near(x, *sorted((y, z)), 6) for x, y, z in zip(g, a["array"], b["array"]))
    g = first_number(gui_text)
    if g is None or a["number"] is None or b["number"] is None:
        # A long text that changes with every update (the last turbopump
        # record, noise in its current) may have shown a third value. Its
        # time stamp does not tell: through pvServer it was seen to carry the
        # time of the next update with the text of the one before.
        return a["long"] and gui_text not in ("", "no connection")
    lo, hi = sorted((a["number"], b["number"]))
    return near(g, lo, hi, len(str(a["text"]).partition(".")[2]))


def compare(path_a, path_b, path_gui):
    a, b, gui = (json.load(open(p)) for p in (path_a, path_b, path_gui))
    failures = 0
    checked = 0
    for name, shown in gui["expert"].items():
        ra, rb = a.get(name), b.get(name)
        if not (ra and rb and ra["connected"] and rb["connected"]):
            print(f"FAIL {name}: not connected through Channel Access")
            failures += 1
            continue
        checked += 1
        if not matches(shown, ra, rb):
            print(f"FAIL {name}: GUI shows {shown['value']!r}, Channel Access {ra['text']!r} then {rb['text']!r}")
            failures += 1
        sev_names = ["NO_ALARM", "MINOR", "MAJOR", "INVALID"]
        if shown["sevr"] not in (sev_names[ra["severity"]], sev_names[rb["severity"]]):
            print(f"FAIL {name}: GUI severity {shown['sevr']}, Channel Access {sev_names[ra['severity']]}")
            failures += 1
    print(f"compared {checked} PVs shown by the GUI with Channel Access: {failures} failures")
    return 1 if failures else 0


def main():
    command, *args = sys.argv[1:]
    if command == "read":
        read(args[0])
    elif command == "fault":
        fault(args)
    elif command == "clear":
        clear(args)
    elif command == "set":
        signal(*args)
    elif command == "release":
        signal(*args)
    elif command == "switches":
        return switches(*args)
    elif command == "interlock":
        return interlock()
    elif command == "get":
        return get(*args)
    elif command == "put":
        return put(*args)
    elif command == "beat":
        return beat(*args)
    elif command == "wait":
        return wait(*args)
    elif command == "hold":
        return hold(*args)
    elif command == "sequence":
        return sequence()
    elif command == "cart":
        return cart(*args)
    elif command == "compare":
        return compare(*args)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
