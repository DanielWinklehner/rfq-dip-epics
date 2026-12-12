#!/usr/bin/env python3
"""Read-only first contact with the vacuum Opta (AVR/devices/VacuumOpta), on USB or over TCP.

    vacuum_opta_probe.py /dev/ttyACM0        USB, Linux (Python 3 standard library only)
    vacuum_opta_probe.py COM5                USB, Windows (needs pyserial: pip install pyserial)
    vacuum_opta_probe.py 192.0.2.10:5025     TCP: the Opta's address and port (standard library)
    ... --stay 60                            then stay connected for 60 s and ask "ge1" twice a
                                             second, printing each reply (as the IOC polls)

Sends only "I" (identity), "A" (all channels) and "ge1", and prints every reply with the time
it took and every channel by name. Sends no set and no "P", so it switches nothing. Opens a USB
port at 115200 baud (the USB port ignores the rate; 1200 would restart the Opta into its
bootloader, so it is never used). On USB stop the IOC first: one program per port. Over TCP
the Opta takes two clients at a time; a third replaces the one that has been silent longest.

Says which firmware build answers: the FW field of the identity ends in " tcp" in the build
with the TCP server.

Exit code 0: the identity is VacuumOpta with the 37 channels in the expected order and "A"
gave 37 values (and with --stay: every "ge1" answered); 1: not; 2: the port or the address
cannot be opened.
"""

import os
import re
import socket
import sys
import time

CHANNELS = (["s%d" % k for k in range(1, 9)] + ["r%d" % k for k in range(1, 5)]
            + ["i%d" % k for k in range(1, 9)] + ["x%d" % k for k in range(1, 9)]
            + ["y%d" % k for k in range(1, 9)] + ["e1"])
MEANING = {"s": "D1608E relay %d", "r": "Opta relay %d", "i": "Opta input I%d",
           "x": "D1608E input I%d", "y": "D1608E input I%d", "e": "expansion in use"}
TIMEOUT_S = 2.0


class PosixPort:
    def __init__(self, path):
        import termios
        import tty
        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY)
        tty.setraw(self.fd)
        attrs = termios.tcgetattr(self.fd)
        attrs[4] = attrs[5] = termios.B115200
        termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
        termios.tcflush(self.fd, termios.TCIOFLUSH)

    def write(self, data):
        os.write(self.fd, data)

    def read(self, timeout):
        import select
        ready, _, _ = select.select([self.fd], [], [], timeout)
        return os.read(self.fd, 256) if ready else b""


class PyserialPort:
    def __init__(self, path):
        import serial  # pyserial
        self.port = serial.Serial(path, 115200, timeout=0.1)
        self.port.reset_input_buffer()

    def write(self, data):
        self.port.write(data)

    def read(self, timeout):
        self.port.timeout = timeout
        return self.port.read(256)


class TcpPort:
    def __init__(self, host, port):
        self.sock = socket.create_connection((host, port), timeout=TIMEOUT_S)

    def write(self, data):
        self.sock.sendall(data)

    def read(self, timeout):
        import select
        ready, _, _ = select.select([self.sock], [], [], timeout)
        return self.sock.recv(256) if ready else b""


def open_port(name):
    """host:port is TCP; anything else a serial port."""
    match = re.fullmatch(r"(.+):(\d+)", name)
    if match and not name.startswith("/"):
        return TcpPort(match.group(1), int(match.group(2)))
    return PosixPort(name) if os.name == "posix" else PyserialPort(name)


def ask(port, command):
    """Sends one line, returns (reply without line end, seconds) or (None, seconds)."""
    start = time.monotonic()
    port.write(command.encode() + b"\n")
    buffer = b""
    while time.monotonic() - start < TIMEOUT_S:
        buffer += port.read(0.1)
        if b"\n" in buffer:
            line = buffer.split(b"\n", 1)[0].rstrip(b"\r")
            return line.decode(errors="replace"), time.monotonic() - start
    return None, time.monotonic() - start


def name_of(channel):
    letter, number = channel[0], int(channel[1])
    text = MEANING[letter]
    if letter == "y":
        number += 8
    return text % number if "%d" in text else text


def main(argv):
    stay = None
    if len(argv) == 4 and argv[2] == "--stay":
        try:
            stay = float(argv[3])
        except ValueError:
            stay = None
        if stay is None or stay <= 0:
            print(__doc__)
            return 2
    elif len(argv) != 2:
        print(__doc__)
        return 2
    try:
        port = open_port(argv[1])
    except Exception as error:  # noqa: BLE001 - any failure to open is reported the same way
        print("cannot open %s: %s" % (argv[1], error))
        return 2
    good = True
    identity, seconds = ask(port, "I")
    print("I  -> %s  (%.3f s)" % (identity, seconds))
    expected = "oID=VacuumOpta;"
    if identity is None or not identity.startswith(expected):
        print("   not the VacuumOpta firmware")
        good = False
    elif not identity.endswith(";CH=" + ",".join(CHANNELS)):
        print("   the channel list differs from the one this probe knows")
        good = False
    else:
        firmware = identity.split(";FW=", 1)[1].split(";", 1)[0]
        print("   build: %s" % ("USB and TCP" if firmware.endswith(" tcp") else "USB only"))
    reply, seconds = ask(port, "A")
    print("A  -> %s  (%.3f s)" % (reply, seconds))
    values = reply[1:].split(":") if reply and reply.startswith("o") else []
    if len(values) != len(CHANNELS):
        print("   %d values, expected %d" % (len(values), len(CHANNELS)))
        good = False
    for channel, value in zip(CHANNELS, values):
        print("   %-3s %-4s %s" % (channel, value, name_of(channel)))
    reply, seconds = ask(port, "ge1")
    print("ge1 -> %s  (%.3f s)" % (reply, seconds))
    if stay is not None:
        end = time.monotonic() + stay
        while time.monotonic() < end:
            time.sleep(0.5)
            reply, seconds = ask(port, "ge1")
            print("%s ge1 -> %s  (%.3f s)" % (time.strftime("%H:%M:%S"), reply, seconds))
            sys.stdout.flush()
            if reply is None:
                good = False
    print("result: %s" % ("as expected" if good else "NOT as expected"))
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
