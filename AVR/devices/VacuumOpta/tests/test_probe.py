#!/usr/bin/env python3
"""Runs ../vacuum_opta_probe.py against a fake VacuumOpta on a pseudo terminal (Linux).

Checks: the probe sends only I, A and ge1; it exits 0 for the right identity and 37 values,
1 for a wrong identity. The replies are those of the PC build (conversation.txt).
T35: the same over TCP (host:port) against a fake on 127.0.0.1, replies ending in LF only;
it names the build from the FW field; with --stay it asks only ge1."""
import os
import pty
import socket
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


def run_tcp(identity, extra=()):
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    received = []
    replies = {"I": identity, "A": "o" + ":".join(["0"] * 36 + ["1"]), "ge1": "o1"}

    def device():
        conn, _ = server.accept()
        buffer = b""
        while True:
            data = conn.recv(256)
            if not data:
                conn.close()
                return
            buffer += data
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                text = line.decode()
                received.append(text)
                conn.sendall((replies.get(text, "ERR0") + "\n").encode())   # one write

    threading.Thread(target=device, daemon=True).start()
    address = "127.0.0.1:%d" % server.getsockname()[1]
    result = subprocess.run([sys.executable, "-I", PROBE, address] + list(extra),
                            capture_output=True, text=True, timeout=30)
    server.close()
    return result, received


tcp, sent = run_tcp("oID=VacuumOpta;FW=Dec  8 2026 tcp;PROTO=2;CH=" + CH)
print(tcp.stdout)
assert tcp.returncode == 0, tcp.returncode
assert sent == ["I", "A", "ge1"], sent
assert "build: USB and TCP" in tcp.stdout, tcp.stdout
assert "build: USB only" in good.stdout, good.stdout
stay, sent = run_tcp("oID=VacuumOpta;FW=Dec  8 2026 tcp;PROTO=2;CH=" + CH, ["--stay", "2"])
assert stay.returncode == 0, stay.returncode
assert sent[:3] == ["I", "A", "ge1"] and len(sent) >= 5 and set(sent[3:]) == {"ge1"}, sent
bad, sent = run_tcp("oID=SolenoidValveBox;FW=Nov 24 2026;PROTO=2;CH=s1,s2")
assert bad.returncode == 1, bad.returncode
closed = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
closed.bind(("127.0.0.1", 0))
port = closed.getsockname()[1]
closed.close()                       # nothing listens there now
none = subprocess.run([sys.executable, "-I", PROBE, "127.0.0.1:%d" % port],
                      capture_output=True, text=True, timeout=30)
assert none.returncode == 2, none.returncode
print("c) probe over TCP: sends only %s (and ge1 with --stay); exit 0, 1, 2 as on USB; "
      "names the build" % sent)
