"""T41: after a USB dropout the running IOC reads every serial device again, without a restart.

The test bed (E1): each device sits behind a pseudo-terminal under /dev/mist2/<name> in the IOC's
container (ptybridge.c, started by ioc-pre.sh), opened by drvAsynSerialPortConfigure with the
options of ports.real.cmd. "away" closes the master and removes the name; "back" makes a NEW
pseudo-terminal (another number) under the same name, as udev does when an adapter comes back.

E2, what the test bed is (ptybridge --probe in the IOC image, kernel 6.18 of WSL2, 2026-12-09):
after the master is closed, the slave that the IOC holds is hung up by the kernel:
    read, O_NONBLOCK (asyn's poll, timeout 0)   0 at once (no error: "nothing yet" for asyn)
    read, blocking, VMIN 0 VTIME 11             0 at once (asyn's read loop spins on it until
                                                its own timer ends the read)
    write                                       -1 EIO (asyn closes the port)
    poll POLLIN|POLLOUT                         at once, POLLIN POLLOUT POLLERR POLLHUP
    tcgetattr, tcsetattr, tcflush               -1 EIO (asyn closes the port at a tcsetattr,
                                                which it makes when the read timeout changes)
    open the slave's old name                   -1 ENOENT
ASSUMED, until the lab's test (docs/emulation/LAB-SETUP.md, "A USB plug pulled and put back"):
a tty whose USB serial adapter has gone behaves alike (the kernel hangs up both the same way).

E3, the IOC as it was before T41 (measure_dropout.py on this case with the starting commit's
nt20_monitor.db, 2026-12-12; one run each; CPU as a share of one core; the log lines while away
/ after the return until the first valid reading). A run on 2026-12-09, before a restart of the
computer, gave the same picture; its output is lost.

    device, away  first valid reading after return  log lines  CPU there / away   fds before/after
    TIC, 5 s      1.6 s                             9 / 2      0.0023 / 0.0000     11 / 11
    TIC, 60 s     0.8 s                             12 / 3     0.0020 / 0.0010     11 / 11
    NT 20, 5 s    never (150 s)                     0 / 0      0.0020 / 0.0020     11 / 11
    NT 20, 60 s   never (150 s)                     0 / 0      0.0020 / 0.0020     11 / 11

The TIC comes back by itself: the first write to the dead slave fails (EIO), asyn closes the
port and opens the name again by autoConnect, at once and then every 20 s while it is missing.
(Why it took only 0.8 to 1.8 s in some runs, sooner than the 20 s timer, is not explained.) The
NT 20 never comes back: nothing is written, so asyn never closes the dead slave, and the IOC's
poll reads 0 bytes from it once a second (no busy thread: CPU the same). The log says nothing.

With the remedy of T41 (the same measurement on this tree, one run each, 2026-12-12):

    TIC, 5 s      16.4 s                            12 / 3     0.0023 / 0.0000     11 / 11
    TIC, 60 s     1.8 s                             13 / 3     0.0020 / 0.0007     11 / 11
    NT 20, 5 s    17.6 s                            0 / 0      0.0013 / 0.0040     11 / 11
    NT 20, 60 s   26.1 s                            1 / 1      0.0020 / 0.0017     11 / 11

The TIC's time depends on where its return falls in asyn's 20 s between openings (0.8 to
16.4 s in these runs; at most about 21 s). The NT 20 after 5 s away: the closing at an age of
21 s, then the next record; after 60 s away: asyn's next opening (every 20 s) and the next record. The NT 20's two log
lines: "autoConnect could not connect" once while it is away, "port is now connected" after.
"""
import os
import time

import epics
import pytest

from mist2sim.control import ControlClient

from dropout import INVALID, bridge, cpu_over, ioc, log_lines, read, wait_for

SIM = os.environ["SIM_HOST"]

AGE_LIMIT, PERIOD = 20, 30          # the rack's NT 20: the database's defaults
NT20_BACK = AGE_LIMIT + 1 + 20 + 10 + 5   # the closing, asyn's 20 s between openings, a record
                                    # every 8 to 10 s, margin
TIC_BACK = 20 + 5                   # asyn opens the name every 20 s while it is missing


def valid_after(t):
    return lambda v, s, ts: s == 0 and ts > t


def nt20_just_read(p=1):
    """Wait for a record to have been framed (age 0 or 1), so that the next comes some 7 s later."""
    assert wait_for("TURBO%d:age:get" % p, lambda v, s, ts: v <= 1, 15) is not None


@pytest.fixture
def pump2():
    with ControlClient(SIM, 6002) as c:
        yield c
        c.clear()


# --- the asked port: the TIC -----------------------------------------------------------------------

@pytest.mark.parametrize("away", [5, 60])
def test_tic_comes_back_by_itself(away):
    """A port the IOC asks: the first write to the dead node fails, asyn closes it and opens the
    name again while the IOC keeps asking. Nothing of T41 acts here."""
    pv = "TIC:gauge1:getpressure"
    assert wait_for(pv, lambda v, s, ts: s == 0, 10) is not None
    assert bridge("tic", "away") == "ok away"
    # INVALID within 1 s, or after StreamDevice's LockTimeout (5 s) for requests that were
    # queued when the port closed (seen: 6 s)
    assert wait_for(pv, lambda v, s, ts: s == INVALID, 10) is not None
    time.sleep(away)
    assert bridge("tic", "back").startswith("ok back /dev/pts/")
    t = time.time()
    took = wait_for(pv, valid_after(t), TIC_BACK)
    print("\nTIC away %d s: valid %.1f s after its return" % (away, took or -1))
    assert took is not None


# --- the listening port: the NT 20 -------------------------------------------------------------------

@pytest.mark.parametrize("away", [5, 60])
def test_nt20_comes_back_after_silence(away):
    """A port the IOC only listens to: back after the device's return with no restart, both
    readers (raw: age:get, frame: the numbers); the age rises all the time the device is away."""
    before = read("TURBO1:int:reopens")[0]
    nt20_just_read()
    time.sleep(1.5)                                 # between two records
    assert bridge("nt20-1", "away") == "ok away"
    ages = []
    t_away = time.time()
    while time.time() - t_away < away:
        ages.append(read("TURBO1:age:get")[0])
        time.sleep(1.0)
    assert bridge("nt20-1", "back").startswith("ok back /dev/pts/")
    t = time.time()
    took = wait_for("TURBO1:nt20:CRC:get", valid_after(t), NT20_BACK)
    print("\nNT 20 away %d s: a whole record %.1f s after its return; closings %d; ages %s"
          % (away, took or -1, read("TURBO1:int:reopens")[0] - before, ages))
    assert took is not None
    assert all(b >= a for a, b in zip(ages, ages[1:])), "the age was reset while away"
    assert wait_for("TURBO1:age:get", lambda v, s, ts: v <= 10 and s == 0, 3) is not None
    for rec in ("raw:get", "nt20:f_STATOR:get", "load:get"):
        assert read("TURBO1:" + rec)[1] == 0
    assert read("TURBO1:int:reopens")[0] > before


def test_record_cut_by_a_closing_is_not_taken():
    """The port is closed (as the silence closes it) while a record comes in: the cut record
    gives no values; the next whole record is taken."""
    inputs = []                                     # each input that brought bytes (int:keep)
    keep = epics.PV("TURBO1:int:keep.VAL$", form="time", auto_monitor=True,
                    callback=lambda value=None, **kw: inputs.append(
                        bytes(int(c) & 0xFF for c in value).split(b"\0")[0]))
    reopens = epics.PV("TURBO1:int:reopens.PROC")
    assert keep.wait_for_connection(5) and reopens.wait_for_connection(5)
    nt20_just_read()
    _, _, stamp = read("TURBO1:nt20:CRC:get")
    del inputs[:]
    assert bridge("nt20-1", "waitbyte", timeout=15) == "ok byte"    # a record has begun
    time.sleep(0.1)                                                 # some 100 bytes of 436
    reopens.put(1, wait=True)                                       # the closing of int:reopen
    t_cut = time.time()
    time.sleep(3.0)
    lengths = [len(x) for x in inputs]
    print("\ncut record: inputs of %s bytes, the last starts %r" % (
        lengths, inputs[-1][:12] if inputs else None))
    assert lengths and all(0 < n < 436 for n in lengths), "no cut record seen"
    assert read("TURBO1:nt20:CRC:get")[2] == stamp, "the cut record was taken"
    took = wait_for("TURBO1:nt20:CRC:get", valid_after(t_cut), 15)
    assert took is not None and took > 4             # the next record, 8 s after the cut one
    assert len(inputs[-1]) == 436
    keep.clear_callbacks()


def test_silence_is_quiet_and_100_closings_cost_nothing(pump2):
    """The device there and silent (TURBO2, closed every 2 s) and a device never there (TURBO3,
    every 30 s): no log line, no descriptor lost, no CPU, the other ports unaffected."""
    fds0 = ioc()["fds"]
    cpu_there = cpu_over(20)
    n0 = len(log_lines())
    r2, r3 = read("TURBO2:int:reopens")[0], read("TURBO3:int:reopens")[0]
    pump2.fault("silent")
    t0 = time.time()
    cpu_silent = None
    while read("TURBO2:int:reopens")[0] - r2 < 100:
        assert time.time() - t0 < AGE_LIMIT + 2 * 100 + 30, "fewer than 100 closings"
        if cpu_silent is None and time.time() - t0 > AGE_LIMIT + 5:
            cpu_silent = cpu_over(20)
        for pv in ("TIC:gauge1:getpressure", "TURBO1:nt20:CRC:get", "TURBO1:age:get"):
            assert read(pv)[1] == 0, "%s disturbed" % pv
        time.sleep(1.0)
    took = time.time() - t0
    fds1 = ioc()["fds"]
    lines = log_lines()[n0:]
    closings3 = read("TURBO3:int:reopens")[0] - r3
    print("\n100 closings of TURBO2 in %.0f s, %d of TURBO3; log lines %d; fds %d -> %d; CPU "
          "there %.4f, silent %.4f of a core" % (took, closings3, len(lines), fds0, fds1,
                                                 cpu_there, cpu_silent))
    print("   " + "\n   ".join(lines[:20]))
    assert lines == []
    assert fds1 == fds0
    assert closings3 >= int(took // PERIOD) - 1
    assert cpu_silent < 0.02
    assert read("TURBO2:age:get")[0] > 100 and read("TURBO2:raw:get")[1] == INVALID
    pump2.clear()
    t = time.time()
    assert wait_for("TURBO2:nt20:CRC:get", valid_after(t), 15) is not None
