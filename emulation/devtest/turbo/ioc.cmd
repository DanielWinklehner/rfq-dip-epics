# ioc.cmd of the turbo case: the Opta for both pumps, and one listen-only port per NT 20
drvAsynIPPortConfigure("TURBO", "$(SIM_HOST):5000")
dbLoadRecords("$(MIST2_DB)/turbo.db", "PORT=TURBO,DEVICE=TURBO")
dbLoadRecords("$(MIST2_DB)/libcom1_device.db", "PORT=TURBO,DEVICE=TURBO")
dbLoadRecords("$(MIST2_DB)/turbo_pump.db", "P=TURBO1,DEVICE=TURBO,PORT=TURBO,RELAY=r1,RUN=0,NORMAL=4,ACCEL=5,FAILURE=6")
dbLoadRecords("$(MIST2_DB)/turbo_pump.db", "P=TURBO2,DEVICE=TURBO,PORT=TURBO,RELAY=r2,RUN=1,NORMAL=7,ACCEL=8,FAILURE=9")
# The NT 20 monitor ports with the rack IOC's macros (iocBoot/iocRack/st.cmd; the test compares them)
drvAsynIPPortConfigure("NT20_1", "$(SIM_HOST):5001")
dbLoadRecords("$(MIST2_DB)/nt20_monitor.db",   "P=TURBO1,PORT=NT20_1,SPEED_FIELD=f_STATOR,SPEED_FACTOR=1,GATE_FIELD=TMP_ZU,SPEED_WHILE=A=3||A=4||A=5,SPEED_REST=,CURRENT_FIELD=,CURRENT_FACTOR=1,LOAD_FIELD=Izwk,LOAD_OFFSET=7,LOAD_FACTOR=100/(193-7),LOAD_EGU=%,LOAD_PREC=0")
drvAsynIPPortConfigure("NT20_2", "$(SIM_HOST):5002")
dbLoadRecords("$(MIST2_DB)/nt20_monitor.db",   "P=TURBO2,PORT=NT20_2,SPEED_FIELD=f_STATOR,SPEED_FACTOR=1,GATE_FIELD=TMP_ZU,SPEED_WHILE=A=3||A=4||A=5,SPEED_REST=,CURRENT_FIELD=,CURRENT_FACTOR=1,LOAD_FIELD=Izwk,LOAD_OFFSET=7,LOAD_FACTOR=100/(193-7),LOAD_EGU=%,LOAD_PREC=0")
# Test only, on pump 1's port beside TURBO1 (every protocol on the port frames alike):
#   TURBO3  no source: SPEED_FIELD empty, the gate as TURBO1's (open while the pump runs)
#   TURBO4  as TURBO1 with SPEED_REST=0 (only to test the mechanism: the rack keeps it empty,
#           since TMP_ZU 0 is seen while the rotor coasts), and
#           CURRENT_FIELD=Izwk with a factor (the mechanism of current:get), and the load
#           with an offset, a factor, a unit and a precision (as a percentage would be set:
#           one line); its offset 9 lies above Izwk at rest (7), so it reads -1, not clipped
dbLoadRecords("$(MIST2_DB)/nt20_monitor.db",   "P=TURBO3,PORT=NT20_1,SPEED_FIELD=,SPEED_FACTOR=1,GATE_FIELD=TMP_ZU,SPEED_WHILE=A=3||A=4||A=5,SPEED_REST=0")
dbLoadRecords("$(MIST2_DB)/nt20_monitor.db",   "P=TURBO4,PORT=NT20_1,SPEED_FIELD=f_STATOR,SPEED_FACTOR=1,GATE_FIELD=TMP_ZU,SPEED_WHILE=A=3||A=4||A=5,SPEED_REST=0,CURRENT_FIELD=Izwk,CURRENT_FACTOR=0.5,LOAD_FIELD=Izwk,LOAD_OFFSET=9,LOAD_FACTOR=100/200,LOAD_EGU=%,LOAD_PREC=1")
# Test only: TURBO5 on a third NT 20 simulator that prints "Izwx" in the place of "Izwk"
drvAsynIPPortConfigure("NT20_3", "$(SIM_HOST):5003")
dbLoadRecords("$(MIST2_DB)/nt20_monitor.db",   "P=TURBO5,PORT=NT20_3,SPEED_FIELD=f_STATOR,SPEED_FACTOR=1,GATE_FIELD=TMP_ZU,SPEED_WHILE=A=3||A=4||A=5,SPEED_REST=,CURRENT_FIELD=,CURRENT_FACTOR=1,LOAD_FIELD=Izwk,LOAD_OFFSET=0,LOAD_FACTOR=1,LOAD_EGU=,LOAD_PREC=0")
