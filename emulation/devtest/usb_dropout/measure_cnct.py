"""E3 of T43: what camonitor shows of the asyn record's CNCT, and whose time stamps it prints.

    emulation/devtest/run.sh emulation/devtest/usb_dropout measure_cnct.py -s

Measured, nothing asserted; not collected by a plain run (its name does not start with test_).
camonitor from the tools container (as the lab computer has it in the pvServer container), with
the server's time stamps and, in brackets, the client's (-t sc). Three runs:
  - test_cnct: the NT 20 no. 1 goes away between two records, stays away 55 s (the database
    closes the port at an age of 21 s and then every 30 s), comes back; camonitor on
    TURBO1:int:port.CNCT, the closings counter, the age and a value, until the first valid
    record after the return and 5 s more;
  - test_cnct_device_there_but_silent: TURBO2's pump silent 30 s with its device there
    (closed every 2 s): TURBO2:int:port.CNCT and the closings counter;
  - test_tic_stamps_when_invalid_and_back: the TIC away 10 s: the time stamps of a gauge's
    value when it turns INVALID and when it is valid again.
The test's own times are printed beside them (UTC, the tools container's clock; in Docker all
containers read the one clock of the kernel).

Seen on 2026-12-12 (one run each): CNCT does not change when the device goes; "Disconnect" at
each closing by the database; with the device there "Connect" some 10 ms after it, with the
device away not until asyn opens the name again after its return ("Connect" 0.35 s after the
return in this run; asyn tries every 20 s). Its time stamp is "<undefined>" (the record is
never processed): only the client's time, in brackets, dates it. The other records' stamps are
the IOC's time of processing: at the connection they show the time of their last processing,
before camonitor started; the NT 20's numbers keep the stamp of the last record when they turn
INVALID, TURBO1:age:get and TURBO1:int:reopens carry the time of the closing; the TIC's gauge
turned INVALID with a new stamp 0.6 s after the device went.
"""
import os
import subprocess
import time

from dropout import bridge, read, wait_for

PVS = ["TURBO1:int:port.CNCT", "TURBO1:int:reopens", "TURBO1:age:get", "TURBO1:nt20:CRC:get"]


def stamp(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t)) + ".%03d" % (t % 1 * 1000)


def test_cnct():
    assert bridge("nt20-1", "state").startswith("present")
    assert wait_for("TURBO1:nt20:CRC:get", lambda v, s, ts: s == 0, 20) is not None
    assert wait_for("TURBO1:age:get", lambda v, s, ts: v <= 1, 15) is not None
    time.sleep(1.5)
    t_cam = time.time()
    cam = subprocess.Popen(["camonitor", "-t", "sc"] + PVS, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True)
    time.sleep(3.0)
    events = [("camonitor started", t_cam)]
    assert bridge("nt20-1", "away") == "ok away"
    events.append(("away", time.time()))
    time.sleep(55.0)
    answer = bridge("nt20-1", "back")
    t_back = time.time()
    events.append((answer, t_back))
    took = wait_for("TURBO1:nt20:CRC:get", lambda v, s, ts: s == 0 and ts > t_back, 60)
    events.append(("first valid CRC seen by polling (%s s after back)" % took, time.time()))
    time.sleep(5.0)
    cam.terminate()
    out = cam.communicate(timeout=5)[0]
    print("\nE3 of T43, the bridge (tools container's clock, UTC):")
    for what, t in events:
        print("   %s  %s" % (stamp(t), what))
    print("camonitor -t sc %s:" % " ".join(PVS))
    print("   " + "\n   ".join(out.splitlines()))
    print("reopens now: %s" % (read("TURBO1:int:reopens")[0],))


def camonitor(pvs, action, after):
    """camonitor -t sc on pvs while action() runs, then `after` s more: its lines."""
    cam = subprocess.Popen(["camonitor", "-t", "sc"] + pvs, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True)
    time.sleep(2.0)
    events = action()
    time.sleep(after)
    cam.terminate()
    out = cam.communicate(timeout=5)[0]
    print("\nthe test's own times (UTC):")
    for what, t in events:
        print("   %s  %s" % (stamp(t), what))
    print("camonitor -t sc %s:" % " ".join(pvs))
    print("   " + "\n   ".join(out.splitlines()))


def test_cnct_device_there_but_silent():
    """TURBO2 (closed every 2 s while silent): the device stays, the pump is silent 30 s."""
    from mist2sim.control import ControlClient
    SIM = os.environ["SIM_HOST"]

    def action():
        with ControlClient(SIM, 6002) as c:
            c.fault("silent")
            t0 = time.time()
            time.sleep(30.0)
            c.clear()
            return [("silent", t0), ("talks again", time.time())]
    camonitor(["TURBO2:int:port.CNCT", "TURBO2:int:reopens"], action, 12.0)


def test_tic_stamps_when_invalid_and_back():
    """The TIC away 10 s: the time stamps of its values when they turn INVALID and come back."""
    assert wait_for("TIC:gauge1:getpressure", lambda v, s, ts: s == 0, 10) is not None

    def action():
        assert bridge("tic", "away") == "ok away"
        t0 = time.time()
        time.sleep(10.0)
        answer = bridge("tic", "back")
        t1 = time.time()
        took = wait_for("TIC:gauge1:getpressure", lambda v, s, ts: s == 0 and ts > t1, 30)
        return [("away", t0), (answer, t1), ("first valid by polling, %s s" % took, time.time())]
    camonitor(["TIC:gauge1:getpressure"], action, 3.0)
