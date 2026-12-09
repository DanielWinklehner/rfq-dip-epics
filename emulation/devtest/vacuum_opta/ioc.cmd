# ioc.cmd of the case vacuum_opta: the vacuum Opta and both NT 20 monitor ports, on the
# emulation's simulators (sim_from_rack.py) and with the rack IOC's own lines. Every
# dbLoadRecords line below is a copy of iocBoot/iocRack/st.cmd (the test compares them).
# Since T37 also the interlock's input (interlock_input.db) and, for test_interlock.py, the
# ion source's AU supply on its own line (mat_opt), whose permit is interlock_open.
drvAsynIPPortConfigure("VACOPTA", "$(SIM_HOST):5036")
# As in ports.real.cmd and ports.sim.cmd (T36): a read that runs into its timeout closes the
# connection. test_vacuum_opta_reconnect.py runs once without it (a last line switches it off).
asynSetOption("VACOPTA",0,"disconnectOnReadTimeout","Y")
drvAsynIPPortConfigure("NT20_1", "$(SIM_HOST):5032")
drvAsynIPPortConfigure("NT20_2", "$(SIM_HOST):5033")
drvAsynIPPortConfigure("mat_opt", "$(SIM_HOST):5008")

dbLoadRecords("$(MIST2_DB)/vacuum_opta.db",    "PORT=VACOPTA,DEVICE=VACOPTA,FLNK1=VALVE:data,FLNK2=VALVE:s1:_closed,FLNK3=INTLK:_good")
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
dbLoadRecords("$(MIST2_DB)/valve_position.db", "DEVICE=VALVE,N=1,BOARD=VACOPTA,CLOSED=20,OPEN=21,CLOSED_ACTIVE=1,OPEN_ACTIVE=1,TRAVEL=5")
dbLoadRecords("$(MIST2_DB)/interlock_input.db", "BOARD=VACOPTA,INPUT=19,GOOD=1,DEVICE=INTLK")
dbLoadRecords("$(MIST2_DB)/turbo_pump.db",     "P=TURBO1,DEVICE=VACOPTA,PORT=VACOPTA,RELAY=r1,RUN=8,NORMAL=12,ACCEL=13,FAILURE=14")
dbLoadRecords("$(MIST2_DB)/turbo_pump.db",     "P=TURBO2,DEVICE=VACOPTA,PORT=VACOPTA,RELAY=r2,RUN=9,NORMAL=15,ACCEL=16,FAILURE=17")
dbLoadRecords("$(MIST2_DB)/first_contact.db", "P=TURBO1,N=start,REQ=TURBO1:start:set,RB=TURBO1:start:get")
dbLoadRecords("$(MIST2_DB)/first_contact.db", "P=TURBO2,N=start,REQ=TURBO2:start:set,RB=TURBO2:start:get")
dbLoadRecords("$(MIST2_DB)/nt20_monitor.db",   "P=TURBO1,PORT=NT20_1,SPEED_FIELD=f_STATOR,SPEED_FACTOR=1,GATE_FIELD=TMP_ZU,SPEED_WHILE=A=3||A=4||A=5,SPEED_REST=,CURRENT_FIELD=,CURRENT_FACTOR=1,LOAD_FIELD=Izwk,LOAD_OFFSET=7,LOAD_FACTOR=100/(193-7),LOAD_EGU=%,LOAD_PREC=0")
dbLoadRecords("$(MIST2_DB)/nt20_monitor.db",   "P=TURBO2,PORT=NT20_2,SPEED_FIELD=f_STATOR,SPEED_FACTOR=1,GATE_FIELD=TMP_ZU,SPEED_WHILE=A=3||A=4||A=5,SPEED_REST=,CURRENT_FIELD=,CURRENT_FACTOR=1,LOAD_FIELD=Izwk,LOAD_OFFSET=7,LOAD_FACTOR=100/(193-7),LOAD_EGU=%,LOAD_PREC=0")
dbLoadRecords("$(MIST2_DB)/matsusada_au20p7.db", "PORT=mat_opt,UNITNUM=1,DEV=AU-20P15,IFS=15")  # ion source, AU20P15
dbLoadRecords("$(MIST2_DB)/supply_first_contact.db", "S=AU-20P15-1")

# Test only: a second poll of eight values on the same line, as solenoidbox.db would make with its
# own poll (its defaults). Passive; the load test scans it for its measurement only.
dbLoadRecords("$(CASE_DIR)/second_poll.db",    "PORT=VACOPTA")
