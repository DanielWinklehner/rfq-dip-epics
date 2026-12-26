# ports.real.cmd - asyn ports of the rack IOC on the real computer (MIST2_PORTS=real)
#
# Port configuration only, one block per serial line, bus or Ethernet device. The port names
# must equal those in ports.sim.cmd, st.cmd uses them.
#
# Device names under /dev/mist2/ come from the udev rules in EPICS/ioc/host: by serial number,
# as Windows on the rack computer listed them on 2026-11-24
# (reference/lab-2026/rack-serial-devices.txt), for the valve box and the MFC
# (99-mist2-serial.rules; seen to work on the rack server for the valve box, which the vacuum
# Opta replaces since T34, the MFC NOT TESTED), and by USB socket for the two Matsusada adapters,
# which report no serial number (99-mist2-matsusada.rules; co-u32 and usb-opt seen to work on the
# rack server). The lost interlock box has no port here since T37: the interlock is read on the
# vacuum Opta's input I8 (st.cmd, interlock_input.db); its rule line stays, marked as not used.
# The other names (naim, faradaycup, flowmeters, nt20-1, nt20-2, tic_station, vacuum-opta) have no rule: replace each with
# its /dev/serial/by-path/ name, found with one device plugged in at a time
# (docs/emulation/LAB-SETUP.md, section 3).
# ASSUMED, to be replaced when the real computer is set up:
#   - Serial settings: from the firmware or the manual of each device where they disagree with
#     the lab's st.cmd. The differences are listed in docs/emulation/STATUS.md. The lab's st.cmd
#     of 2026 (reference/lab-2026/EPICS/st.cmd) agrees with every line it has.
#
# "on error break" is needed in every file loaded with iocshLoad: the setting of st.cmd does not
# reach into this file, so without it a failing line here would not stop the startup.
on error break

# Matsusada AU supplies, the line on which units 1 and 2 answer (source, puller)
# Device name: EPICS/ioc/host/99-mist2-matsusada.rules, by the USB socket (no serial number)
drvAsynSerialPortConfigure("mat_opt","/dev/mist2/usb-opt")
asynSetOption("mat_opt",-1,"baud","9600")
asynSetOption("mat_opt",-1,"bits","8")
asynSetOption("mat_opt",-1,"parity","none")
asynSetOption("mat_opt",-1,"stop","1")
asynSetOption("mat_opt",-1,"clocal","Y")
asynSetOption("mat_opt",-1,"crtscts","N")

# Matsusada AU supplies, the line on which units 3 and 4 answer (lenses)
# Device name: EPICS/ioc/host/99-mist2-matsusada.rules, by the USB socket (no serial number)
drvAsynSerialPortConfigure("mat_co","/dev/mist2/co-u32")
asynSetOption("mat_co",-1,"baud","9600")
asynSetOption("mat_co",-1,"bits","8")
asynSetOption("mat_co",-1,"parity","none")
asynSetOption("mat_co",-1,"stop","1")
asynSetOption("mat_co",-1,"clocal","Y")
asynSetOption("mat_co",-1,"crtscts","N")

# Edwards nAIM ion gauge, RS-232
drvAsynSerialPortConfigure("AIM","/dev/mist2/naim")
asynSetOption("AIM",-1,"baud","9600")
asynSetOption("AIM",-1,"bits","8")
asynSetOption("AIM",-1,"parity","none")
asynSetOption("AIM",-1,"stop","1")
asynSetOption("AIM",-1,"clocal","Y")
asynSetOption("AIM",-1,"crtscts","N")

# The vacuum Opta (T34): an Arduino Opta Lite with the relay expansion D1608E, libcom1 protocol 2
# (AVR/devices/VacuumOpta). In place of the valve box (Arduino Mega, AVR12) and of the turbopump
# Opta of the plan (TURBO, never built); since T37 it also reads the interlock's input (its own I8),
# in place of the lost interlock box: while this port reads nothing, interlock_open is INVALID
# and the AU supplies and the REK are switched off. A restart of the board releases all its
# relays (the firmware). Seen on hardware by 2026-12-08: the USB build's bench check, the network build's
# identity over USB, a ping and the probe's reading over the network from the lab computer; the
# rack IOC reads the board over Ethernet since 2026-12-08 and switches relays through it; the
# foreline valve's relay and its two position switches are wired and seen working; the board is
# in the rack and was found again by the IOC after each of two power-offs. Seen on 2026-12-09:
# the Faraday cup's valve on the expansion's relay 4, switched through the IOC, the cup moved
# (owner; relay off = cup in, relay on = cup out, so a restart of the board drives the cup in).
# The MFC shutoff valve, the vent valve and the turbopump are not wired yet. The current state: docs/emulation/STATUS.md, P84, P86, P89,
# P90 and answer 89.
#
# Two ways to the same port, one of them active. Ethernet is for production, USB to bring the
# board up (owner, answer 80). Ethernet is the active one since 2026-12-08: there was no cable at
# hand from the rack server to the Opta's USB-C socket (owner).
#
# Ethernet (active). The firmware's TCP server, port 5025, plain text, no password: for the lab's
# private network only. The host name opta-0 needs a line in /etc/hosts on the rack server
# (docs/emulation/LAB-SETUP.md, section 3); no address stands here, the repository is public.
# disconnectOnReadTimeout: a read that runs into its timeout closes the connection, so that asyn
# opens a new one after a restart of the Opta or a pulled cable, and does not wait on a dead one.
# asyn connects again at once; after a connect that fails it tries again every 20 s.
# Measured against the simulator (T36, device case vacuum_opta, the same with and without the
# option): board silent 3 s, valid readings 0.4 s after it answers again; connection closed by
# the board, 0.4 s; board gone (a connect refused) for 5 s, valid readings 16 s after it is back
# (21 s without readings), for 30 s, 11 s after (41 s without): the 20 s between attempts. The
# option makes the difference only when the board vanishes without closing the connection (off,
# or a cable pulled long): that cannot be made in a container network, NOT MEASURED.
# Seen on the board on 2026-12-08, one run: 21.0 s without readings after a reset (STATUS.md,
# P86), as against the simulator for a board gone 5 s.
drvAsynIPPortConfigure("VACOPTA","opta-0:5025")
asynSetOption("VACOPTA",0,"disconnectOnReadTimeout","Y")

# USB (not active). To use it: take the "#" from the seven lines below and put one before each of
# the two lines above. The baud rate means nothing to the Opta's USB port; an Opta restarts only
# when its port is opened at 1200 baud (the upload's touch), so neither the IOC's start nor its
# end restarts it. Device name: /dev/mist2/vacuum-opta, from a line in
# EPICS/ioc/host/99-mist2-serial.rules once the board's serial number is known (NOT KNOWN yet).
# Until then the lab session puts the board's name from `ls -l /dev/serial/by-id/` here
# (docs/emulation/LAB-SETUP.md, "The vacuum Opta").
#drvAsynSerialPortConfigure("VACOPTA","/dev/mist2/vacuum-opta")
#asynSetOption("VACOPTA",-1,"baud","115200")
#asynSetOption("VACOPTA",-1,"bits","8")
#asynSetOption("VACOPTA",-1,"parity","none")
#asynSetOption("VACOPTA",-1,"stop","1")
#asynSetOption("VACOPTA",-1,"clocal","Y")
#asynSetOption("VACOPTA",-1,"crtscts","N")

# MKS GV50A mass flow controller, RS-485. Device name: EPICS/ioc/host/99-mist2-serial.rules
drvAsynSerialPortConfigure("MFC","/dev/mist2/mfc")
asynSetOption("MFC",-1,"baud","9600")
asynSetOption("MFC",-1,"bits","8")
asynSetOption("MFC",-1,"parity","none")
asynSetOption("MFC",-1,"stop","1")
asynSetOption("MFC",-1,"clocal","Y")
asynSetOption("MFC",-1,"crtscts","N")

# Faraday cup readout, Arduino Opta, libcom1 protocol 1, USB serial (the lab's COM16, 115200 8N1)
drvAsynSerialPortConfigure("AVR16","/dev/mist2/faradaycup")
asynSetOption("AVR16",-1,"baud","115200")
asynSetOption("AVR16",-1,"bits","8")
asynSetOption("AVR16",-1,"parity","none")
asynSetOption("AVR16",-1,"stop","1")
asynSetOption("AVR16",-1,"clocal","Y")
asynSetOption("AVR16",-1,"crtscts","N")

# Cooling water flow meters, Arduino Opta, libcom1 protocol 1, USB serial (the lab's COM23,
# 115200 8N1)
drvAsynSerialPortConfigure("AVR23","/dev/mist2/flowmeters")
asynSetOption("AVR23",-1,"baud","115200")
asynSetOption("AVR23",-1,"bits","8")
asynSetOption("AVR23",-1,"parity","none")
asynSetOption("AVR23",-1,"stop","1")
asynSetOption("AVR23",-1,"clocal","Y")
asynSetOption("AVR23",-1,"crtscts","N")

# Leybold NT 20 no. 1, RS-232 data output, listen only. Seen on hardware (2026-12-09, lab
# session, a recording with stty on the rack server): 9600 baud, 8 data bits, no parity, 1 stop
# bit, no handshake (neither RTS/CTS nor XON/XOFF); the unit only sends, on pin 2 of its 25-pin
# socket (the lead: socket pin 2 to the adapter's pin 2, pin 7 to pin 5, the adapter's pin 3 not
# connected). The lines below set exactly that. The adapter reports no serial number and is
# named by its socket on the rack server, as the TIC's: the socket is taken as fixed for now (the
# owner, 2026-12-09: "Regarding the USB, assume fixed for now"). The name below was read on the
# rack server on 2026-12-15 (ls -l /dev/serial/by-path/, the owner's paste, after its boot of that
# day; lab session). The adapter moved to another socket or hub port loses the name. Not seen
# when this line was written: the IOC reading the unit through it.
drvAsynSerialPortConfigure("NT20_1","/dev/serial/by-path/pci-0000:01:00.0-usb-0:3.4.4:1.0-port0")
asynSetOption("NT20_1",-1,"baud","9600")
asynSetOption("NT20_1",-1,"bits","8")
asynSetOption("NT20_1",-1,"parity","none")
asynSetOption("NT20_1",-1,"stop","1")
asynSetOption("NT20_1",-1,"clocal","Y")
asynSetOption("NT20_1",-1,"crtscts","N")
asynSetOption("NT20_1",-1,"ixon","N")
asynSetOption("NT20_1",-1,"ixoff","N")

# Leybold NT 20 no. 2, RS-232 data output, listen only. As no. 1 (not installed in phase 1).
drvAsynSerialPortConfigure("NT20_2","/dev/mist2/nt20-2")
asynSetOption("NT20_2",-1,"baud","9600")
asynSetOption("NT20_2",-1,"bits","8")
asynSetOption("NT20_2",-1,"parity","none")
asynSetOption("NT20_2",-1,"stop","1")
asynSetOption("NT20_2",-1,"clocal","Y")
asynSetOption("NT20_2",-1,"crtscts","N")
asynSetOption("NT20_2",-1,"ixon","N")
asynSetOption("NT20_2",-1,"ixoff","N")

# INFICON VGC401, the foreline gauge's controller, RS-232, read only (T30). 9600 baud is the
# controller's default (manual tinb01e1-f p. 82); the rate is a setting of the controller.
# 8N1, no handshake (p. 55). NOT TESTED on the controller.
# Device name: EPICS/ioc/host/99-mist2-serial.rules, by the serial number of its USB adapter.
drvAsynSerialPortConfigure("VGC","/dev/mist2/vgc401")
asynSetOption("VGC",-1,"baud","9600")
asynSetOption("VGC",-1,"bits","8")
asynSetOption("VGC",-1,"parity","none")
asynSetOption("VGC",-1,"stop","1")
asynSetOption("VGC",-1,"clocal","Y")
asynSetOption("VGC",-1,"crtscts","N")

# Edwards TIC station, RS-232, read only (T29). 9600 8N1, Xon/Xoff (TIC Turbo Controller manual
# D397-12-880 2.4.5). The probe read the controller with these settings on the lab computer on
# 2026-11-25 (lab session). Seen on hardware the same day, 15:06: this IOC reads it on the rack
# server (identity, variant, gauge 1, both pumps, all without alarm; lab session, by caget).
# Device name: tic_station is the owner's name for it (2026-11-25). Its adapter (Prolific
# PL2303, 067b:2303) reports no serial number, so the name needs a rule by the rack server's
# USB socket, which does not exist yet: until then the adapter's /dev/serial/by-path/ name
# goes here.
# The by-path name below, lab session 2026-11-25: on the rack server the adapter is /dev/ttyUSB3
# with ID_PATH=pci-0000:01:00.0-usb-0:4.4:1.0 (the owner's paste of udevadm from there), behind
# the owner's USB extension, which is a hub: socket 4 of the computer, port 4 of the hub. The
# link's name is made from that ID_PATH as on the lab computer. The IOC opens it and reads the
# TIC through it (seen 15:06). The adapter moved to another socket or hub port loses the name.
# EPICS/ioc/host/99-mist2-serial.rules has a line for /dev/mist2/tic_station by the same socket
# since that day; this line changes to that name once the rule file is installed on the rack
# server and the name is seen there.
drvAsynSerialPortConfigure("TIC","/dev/serial/by-path/pci-0000:01:00.0-usb-0:4.4:1.0-port0")
asynSetOption("TIC",-1,"baud","9600")
asynSetOption("TIC",-1,"bits","8")
asynSetOption("TIC",-1,"parity","none")
asynSetOption("TIC",-1,"stop","1")
asynSetOption("TIC",-1,"clocal","Y")
asynSetOption("TIC",-1,"crtscts","N")
asynSetOption("TIC",-1,"ixon","Y")
asynSetOption("TIC",-1,"ixoff","N")
