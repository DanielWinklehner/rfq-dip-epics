#!../../bin/linux-x86_64/mist2
## st.cmd - rack IOC (the control computer in the rack)
##
## The same file for the emulation and for the real computer. Start it with
##     ../run-ioc.sh iocRack <sim|real>
## which sets TOP, IOC and MIST2_PORTS. The asyn ports come from ports.$(MIST2_PORTS).cmd.

## Any failing command stops the startup and the IOC exits with code 1 (mist2Main.cpp):
## an unset MIST2_PORTS, a missing port file or a failing dbLoadRecords never leaves a
## half-configured IOC running. The setting does not reach into files loaded with iocshLoad,
## so each port file starts with its own "on error break".
on error break

epicsEnvSet("MIST2_DB", "$(TOP)/../Db")
epicsEnvSet("STREAM_PROTOCOL_PATH", "$(MIST2_DB)")

dbLoadDatabase("$(TOP)/dbd/mist2.dbd")
mist2_registerRecordDeviceDriver(pdbbase)

## Asyn ports: emulation (sim) or real serial ports (real)
iocshLoad("$(TOP)/iocBoot/$(IOC)/ports.$(MIST2_PORTS).cmd")

dbLoadRecords("$(MIST2_DB)/ioc_info.db", "P=IOC-RACK")

## State of the data logger (logger/), written by it over Channel Access once a second
dbLoadRecords("$(MIST2_DB)/logger_status.db", "P=LOGGER")

## Devices
## Prefixes are those of the lab's IOC of 2023 (reference/lab-2023/EPICS/st.cmd) and of its last
## state, copied on 2026-11-24 (reference/lab-2026/EPICS/st.cmd).

# High-voltage supplies Matsusada AU, four on two optical chains (owner, 2026-11-21). The PV
# name is built from DEV (default AU-20P7) and the unit number. The source supply is an AU20P15
# and the lab names it AU-20P15-1 (its matsusada_au20p15.db, reference/lab-2026): DEV=AU-20P15.
# PERMIT (default interlock_open, interlock_input.db below) forces an output off while it is
# non-zero or INVALID, and clears its request (latch). With each supply its first contact
# (supply_first_contact.db): output state and voltage setting taken over, nothing sent.
dbLoadRecords("$(MIST2_DB)/matsusada_au20p7.db", "PORT=mat_opt,UNITNUM=1,DEV=AU-20P15,IFS=15")  # ion source, AU20P15
dbLoadRecords("$(MIST2_DB)/supply_first_contact.db", "S=AU-20P15-1")
dbLoadRecords("$(MIST2_DB)/matsusada_au20p7.db", "PORT=mat_opt,UNITNUM=2")         # puller, AU20N7.5
dbLoadRecords("$(MIST2_DB)/supply_first_contact.db", "S=AU-20P7-2")
dbLoadRecords("$(MIST2_DB)/matsusada_au20p7.db", "PORT=mat_co,UNITNUM=3")          # lens 1, AU20P7.5
dbLoadRecords("$(MIST2_DB)/supply_first_contact.db", "S=AU-20P7-3")
dbLoadRecords("$(MIST2_DB)/matsusada_au20p7.db", "PORT=mat_co,UNITNUM=4")          # lens 2, AU20N7.5
dbLoadRecords("$(MIST2_DB)/supply_first_contact.db", "S=AU-20P7-4")
# One command for all outputs off: #AL SW0 on both chains
dbLoadRecords("$(MIST2_DB)/au_alloff.db", "PORT1=mat_opt,PORT2=mat_co,R1=AU-20P15-1:SetToggleOutput,R2=AU-20P7-2:SetToggleOutput,R3=AU-20P7-3:SetToggleOutput,R4=AU-20P7-4:SetToggleOutput")

# Vacuum gauges. The six-way cross's APG and AIM are on the Edwards TIC station (tic.db below,
# sockets 1 and 2; owner, 2026-11-25). The homemade gauge controller (pressure.db) is out
# of the system (owner, 2026-11-25: "Yes, drop it"): no longer loaded.
# Edwards nAIM: deferred by the owner (2026-11-25), loaded without its gauge (INVALID).
dbLoadRecords("$(MIST2_DB)/aim.db",            "PORT=AIM,DEVICE=AIM")
# The requests take over the state of their device at its first answer, sending nothing
# (first_contact.db): the cold cathode, the valves, the pumps
dbLoadRecords("$(MIST2_DB)/first_contact.db", "P=AIM,N=enable,REQ=AIM:enable,RB=AIM:_enable:get")
# Foreline gauge: INFICON VGC401, read only (T30). The prefix is the plan's name for this pressure.
dbLoadRecords("$(MIST2_DB)/vgc401.db",         "PORT=VGC,DEVICE=PRESSURE:foreline")
# Edwards TIC station (T29): three gauge sockets, turbopump, backing pump, read only (tic.db)
dbLoadRecords("$(MIST2_DB)/tic.db",            "PORT=TIC,DEVICE=TIC")
# ... and its three requests (T32): the cart's turbopump and backing pump started and stopped, the
# AIM on socket 2 switched, each one acknowledged command, refused by the IOC where the hardware
# needs it (tic_control.db); each takes over the station's state at the first contact
dbLoadRecords("$(MIST2_DB)/tic_control.db",    "PORT=TIC,DEVICE=TIC,SOCKET=2,OBJ=914")
dbLoadRecords("$(MIST2_DB)/first_contact.db", "P=TIC,N=turbo,REQ=TIC:turbo:start:set,RB=TIC:turbo:start:get")
dbLoadRecords("$(MIST2_DB)/first_contact.db", "P=TIC,N=backing,REQ=TIC:backing:start:set,RB=TIC:backing:start:get")
dbLoadRecords("$(MIST2_DB)/first_contact.db", "P=TIC,N=gauge2,REQ=TIC:gauge2:on:set,RB=TIC:gauge2:on:get")

# Cooling water: five flow meters on an Arduino Opta (libcom1 protocol 1: no identity records).
# It replaces the sensor box (sensorbox.db), which the lab's st.cmd of 2026 no longer loads.
dbLoadRecords("$(MIST2_DB)/flowmeters.db",     "PORT=AVR23,DEVICE=FLOW")

# The vacuum Opta (T34): an Arduino Opta Lite with the relay expansion D1608E, libcom1 protocol 2
# (AVR/devices/VacuumOpta; Ethernet in production, USB serial to bring it up, as ports.real.cmd
# says; the emulation reaches it over TCP as production does). One board, one asyn port VACOPTA,
# one query per poll, in
# place of the valve box (Arduino Mega, AVR12) and of the turbopump Opta that was never built
# (TURBO). It switches the valves, reads the foreline valve's position switches and starts, stops
# and reads turbopump 1 (owner, 2026-12-08). Its 37 channels: vacuum_opta.db. Which relay or input
# is which valve, switch or contact is said by the macros below (the lab session's proposal of
# 2026-12-08; wired and seen working by 2026-12-09: the foreline valve with its two switches and
# the Faraday cup's valve; the rest not wired); the firmware knows only plain channels.
# After each poll the board processes, in this order: its expansion's records, the valves' array,
# the foreline valve's position switches, the interlock's input and interlock_open (below).
dbLoadRecords("$(MIST2_DB)/vacuum_opta.db",    "PORT=VACOPTA,DEVICE=VACOPTA,FLNK1=VALVE:data,FLNK2=VALVE:s1:_closed,FLNK3=INTLK:_good")
# The valves, VALVE:* as on the old box: s1 foreline valve, s2 MFC shutoff valve, s3 vent valve,
# s4 Faraday cup (relay off = cup in, relay on = cup out, as the owner plumbed it, 2026-12-09:
# a released relay drives the cup in), s5 to s8 free, on the expansion's relays 1 to 8 (the
# board's values 0 to 7).
# VALVE:data takes them from the board's array (no poll of its own) and is INVALID while the
# expansion is lost. Identity, firmware and channel list of the board: VALVE:id and the others.
dbLoadRecords("$(MIST2_DB)/solenoidbox.db",    "PORT=VACOPTA,DEVICE=VALVE,DTYP=Soft Channel,INP=VACOPTA:data NPP MS,SCAN=Passive,SIML=VACOPTA:_exp:lost,SIOL=VACOPTA:data NPP")
dbLoadRecords("$(MIST2_DB)/libcom1_device.db", "PORT=VACOPTA,DEVICE=VALVE")
dbLoadRecords("$(MIST2_DB)/first_contact.db", "P=VALVE,N=s1,REQ=VALVE:s1:set,RB=VALVE:s1:get")
dbLoadRecords("$(MIST2_DB)/first_contact.db", "P=VALVE,N=s2,REQ=VALVE:s2:set,RB=VALVE:s2:get")
dbLoadRecords("$(MIST2_DB)/first_contact.db", "P=VALVE,N=s3,REQ=VALVE:s3:set,RB=VALVE:s3:get")
dbLoadRecords("$(MIST2_DB)/first_contact.db", "P=VALVE,N=s4,REQ=VALVE:s4:set,RB=VALVE:s4:get")
dbLoadRecords("$(MIST2_DB)/first_contact.db", "P=VALVE,N=s5,REQ=VALVE:s5:set,RB=VALVE:s5:get")
dbLoadRecords("$(MIST2_DB)/first_contact.db", "P=VALVE,N=s6,REQ=VALVE:s6:set,RB=VALVE:s6:get")
dbLoadRecords("$(MIST2_DB)/first_contact.db", "P=VALVE,N=s7,REQ=VALVE:s7:set,RB=VALVE:s7:get")
dbLoadRecords("$(MIST2_DB)/first_contact.db", "P=VALVE,N=s8,REQ=VALVE:s8:set,RB=VALVE:s8:get")
# The foreline valve's two position switches (the owner's "roughing valve": "Yes, roughing valve =
# foreline valve on channel 1", 2026-12-08): x1 closed end, x2 open end (the board's values 20
# and 21), each high when the valve is at its end (ASSUMED, A55: the contact that closes when
# pressed; CLOSED_ACTIVE=0 or OPEN_ACTIVE=0 turns one round). TRAVEL: seconds the position may
# differ from a changed request (ASSUMED, default 5). Display and alarm only.
dbLoadRecords("$(MIST2_DB)/valve_position.db", "DEVICE=VALVE,N=1,BOARD=VACOPTA,CLOSED=20,OPEN=21,CLOSED_ACTIVE=1,OPEN_ACTIVE=1,TRAVEL=5")
# The interlock (T37): one relay contact of IBA's interlock system, closed while good, between the
# vacuum Opta's supply plus and its own input I8 (the board's value 19), high = good (owner,
# 2026-12-09: decided, IBA's contact not wired; since 11:34 that day I8 is bridged to the supply
# plus by a wire, so interlock_open reads 0 whatever IBA's system says). INTLK:good:get is the
# input, interlock_open the permit of the AU supplies and the REK worked out from it, both after
# each poll of the board (FLNK3 above). No hold time: an opening shorter than a poll (0.5 s) can go
# unseen (interlock_input.db). In place of the lost interlock box (interlockbox.db on its own port, with
# the Opta of AVR/devices/InterlockOpta that stood in for it), which this IOC no longer loads.
# Not personnel protection.
dbLoadRecords("$(MIST2_DB)/interlock_input.db", "BOARD=VACOPTA,INPUT=19,GOOD=1,DEVICE=INTLK")

# Mass flow controller MKS GV50A (RS-485, address 254)
dbLoadRecords("$(MIST2_DB)/mfc.db",            "PORT=MFC,DEVICE=MFC,ADDR=254")

# Faraday cup readout (Arduino Opta on a USB serial line, libcom1 protocol 1: no identity records)
dbLoadRecords("$(MIST2_DB)/faradaycup.db",     "PORT=AVR16,DEVICE=FC1")

# Turbopumps (Leybold NT 20): run relay and status contacts on the vacuum Opta (above), one
# listen-only port per pump for its RS-232 data output. Turbopump 1: Opta relay r1 (the board's
# value 8), contacts NORMAL, ACCEL, FAILURE on the Opta's inputs I1 to I3 (12 to 14). Turbopump 2
# (not installed in phase 1): r2 (9), I4 to I6 (15 to 17).
dbLoadRecords("$(MIST2_DB)/turbo_pump.db",     "P=TURBO1,DEVICE=VACOPTA,PORT=VACOPTA,RELAY=r1,RUN=8,NORMAL=12,ACCEL=13,FAILURE=14")
dbLoadRecords("$(MIST2_DB)/turbo_pump.db",     "P=TURBO2,DEVICE=VACOPTA,PORT=VACOPTA,RELAY=r2,RUN=9,NORMAL=15,ACCEL=16,FAILURE=17")
dbLoadRecords("$(MIST2_DB)/first_contact.db", "P=TURBO1,N=start,REQ=TURBO1:start:set,RB=TURBO1:start:get")
dbLoadRecords("$(MIST2_DB)/first_contact.db", "P=TURBO2,N=start,REQ=TURBO2:start:set,RB=TURBO2:start:get")
# The NT 20's RS-232 record (layout seen on hardware, 2026-12-09): its 20 numbers as
# TURBO<n>:nt20:<NAME>:get. TURBO<n>:speed:get shows SPEED_FIELD times SPEED_FACTOR while
# SPEED_WHILE holds for the state field GATE_FIELD (A: its value; TMP_ZU 3, 4, 5 as seen while the
# pump starts and runs), and SPEED_REST otherwise: empty = INVALID. Keep SPEED_REST empty, never
# 0: seen on hardware (2026-12-09), TMP_ZU is 0 from the first record after STOP while the rotor
# still coasts for minutes, and f_STATOR keeps 597 then; the unit does not tell the run-down.
# f_STATOR in Hz, factor 1, is ASSUMED (A65). TURBO<n>:current:get has no source (CURRENT_FIELD
# empty: INVALID): Izwk has no known unit. TURBO<n>:load:get shows (LOAD_FIELD (Izwk) - LOAD_OFFSET)
# times LOAD_FACTOR in every state, in LOAD_EGU with LOAD_PREC decimals. See EPICS/Db/nt20_monitor.db.
# The load in percent, 7 taken off (the owner's decision, 2026-12-09, "Percent, 7 taken off"):
#   load = (Izwk - ZERO) / (FULL - ZERO) * 100 %, written below as LOAD_OFFSET=ZERO and
#   LOAD_FACTOR=100/(FULL-ZERO), with
#   ZERO = 7    Izwk in all 296 records seen with the drive off (2026-12-09)
#   FULL = 193  the highest Izwk seen, in the run-up of 2026-12-09 (one run)
# A new reference is a change of that one number (FULL; ZERO twice) in both lines. Whole percent
# (one count of Izwk is about half a percent). Not clipped: above FULL more than 100 %, below
# ZERO less than 0 %, so that a run that leaves the scale is seen.
# After a USB dropout (T41): the IOC never writes to these ports, so the database closes a port
# that brought no input for AGE_LIMIT + 1 s (21) and again every REOPEN_PERIOD s (the default
# 30, ASSUMED) while it stays silent; asyn opens the name again. A port without its device
# (TURBO2 today) is closed every 30 s without a log line. See EPICS/Db/nt20_monitor.db.
dbLoadRecords("$(MIST2_DB)/nt20_monitor.db",   "P=TURBO1,PORT=NT20_1,SPEED_FIELD=f_STATOR,SPEED_FACTOR=1,GATE_FIELD=TMP_ZU,SPEED_WHILE=A=3||A=4||A=5,SPEED_REST=,CURRENT_FIELD=,CURRENT_FACTOR=1,LOAD_FIELD=Izwk,LOAD_OFFSET=7,LOAD_FACTOR=100/(193-7),LOAD_EGU=%,LOAD_PREC=0")
dbLoadRecords("$(MIST2_DB)/nt20_monitor.db",   "P=TURBO2,PORT=NT20_2,SPEED_FIELD=f_STATOR,SPEED_FACTOR=1,GATE_FIELD=TMP_ZU,SPEED_WHILE=A=3||A=4||A=5,SPEED_REST=,CURRENT_FIELD=,CURRENT_FACTOR=1,LOAD_FIELD=Izwk,LOAD_OFFSET=7,LOAD_FACTOR=100/(193-7),LOAD_EGU=%,LOAD_PREC=0")

# The start of the vacuum system as one sequence (T39): the records of the sequence service
# sequences/mist2seq (sequence.db), which runs beside this IOC and writes the same requests as the
# GUI's buttons (TIC, foreline valve, AIM), so every refusal above stays in force. Never run on
# hardware. A convenience, not protection.
dbLoadRecords("$(MIST2_DB)/sequence.db",       "P=SEQ-VACSTART")

## Limits (the current limits of the HV supplies): autosave. At the start the defaults file of
## this IOC is restored, then the file saved at run time in $(MIST2_SAVE)/$(IOC), which
## overrides it (missing at the first start: the defaults apply). Every PV of a record with
## info(autosaveFields, ...) is saved within 5 s of a change. run-ioc.sh creates the directory.
set_savefile_path("$(MIST2_SAVE)/$(IOC)")
set_requestfile_path("$(MIST2_SAVE)/$(IOC)")
save_restoreSet_DatedBackupFiles(0)
set_pass0_restoreFile("$(TOP)/iocBoot/$(IOC)/limits.defaults")
set_pass0_restoreFile("limits.sav")
afterIocRunning("makeAutosaveFileFromDbInfo $(MIST2_SAVE)/$(IOC)/limits.req autosaveFields")
afterIocRunning("create_monitor_set limits.req 5")

iocInit
