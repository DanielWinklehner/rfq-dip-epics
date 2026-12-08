#!/usr/bin/env python3
"""Runs ../vacuum_opta_probe.py against a fake VacuumOpta on a pseudo terminal (Linux).

Checks: the probe sends only I, A and ge1; it exits 0 for the right identity and 37 values,
1 for a wrong identity. The replies are those of the PC build (conversation.txt)."""
import os
import pty
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
PROBE = os.path.join(HERE, "..", "vacuum_opta_probe.py")
CH = ("s1,s2,s3,s4,s5,s6,s7,s8,r1,r2,r3,r4,i1,i2,i3,i4,i5,i6,i7,i8,"
      "x1,x2,x3,x4,x5,x6,x7,x8,y1,y2,y3,y4,y5,y6,y7,y8,e1")


def run(identity):
    master, slave = pty.openpty()
    received = []
    replies = {"I": identity, "A": "o" + ":".join(["0"] * 36 + ["1"]), "ge1": "o1"}

    def device():
        buffer = b""
        while True:
            try:
                data = os.read(master, 256)
            except OSError:
                return
            if not data:
                return
            buffer += data
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                text = line.decode()
                received.append(text)
                os.write(master, (replies.get(text, "ERR0") + "\r\n").encode())

    threading.Thread(target=device, daemon=True).start()
    result = subprocess.run([sys.executable, "-I", PROBE, os.ttyname(slave)],
                            capture_output=True, text=True, timeout=20)
    os.close(slave)
    return result, received


good, sent = run("oID=VacuumOpta;FW=Dec  8 2026;PROTO=2;CH=" + CH)
print(good.stdout)
assert good.returncode == 0, good.returncode
assert sent == ["I", "A", "ge1"], sent
bad, sent = run("oID=SolenoidValveBox;FW=Nov 24 2026;PROTO=2;CH=s1,s2")
assert bad.returncode == 1, bad.returncode
assert all(not s.lower().startswith("s") and not s.startswith("P") for s in sent), sent
print("c) probe: sends only %s; exit 0 for VacuumOpta, 1 for another identity" % sent)
