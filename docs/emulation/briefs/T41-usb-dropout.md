You are an implementation engineer on the MIST-2 ion source control system (EPICS). You have one task, T41: after a USB dropout the running IOC finds every serial device again by itself, without a restart. First a test that shows what happens today, then the remedy where a port does not come back.

FIRST LINE OF YOUR FINAL REPORT must be: `MODEL: <the exact model ID you are running as>`.

# Setup
- Your git worktree is `/home/daniel/code/rfq-dip-epics/.claude/worktrees/t41`, on branch `emu/t41-usb-dropout`, already created from `emulated-iocs` (with T38 merged: the NT 20's records as the real unit sends them). Work ONLY there: start every command with `cd /home/daniel/code/rfq-dip-epics/.claude/worktrees/t41 && ...`. Some file tools refuse `.db` files: read them with `cat`.
- Commit on that branch only, in small commits with clear messages, each ending with the trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never push, never open a pull request.
- Host, Docker, the lock (`flock /tmp/mist2emu.lock <command>` for everything that starts or uses the full emulation or the GUI's stack), the submodule of the GUI, long commands in the background with output and exit code in files of a scratch directory of your own: all as in T34's brief (`docs/emulation/briefs/T34-vacuum-opta-ioc.md`, section Setup). Leave no container and no process running when you finish.
- **Do not rebuild the shared images** (`mist2-ioc:dev`, `mist2-tools:dev`): other engineers' runs use them. What the images hold: the IOC image has `gcc`, `perl`, `stty`, no Python and no `socat`; the tools image has Python 3 without pyserial. A helper you need is built inside your case (E1).
- The owner's name, e-mail address and project name go into no request to an outside service. Do not edit `docs/emulation/STATUS.md`, `docs/emulation/PLAN.md` or `CLAUDE.md`. The repository is public: no new details of the lab's computers or network, and no device path of the lab goes into any file.

# What the owner said, and what is known
- The owner, 2026-12-09: "(in the past, sparks have caused USB port assignments to shuffle)", and on the NT 20's adapter: "Regarding the USB, assume fixed for now, but it's a sore point, because we spent significant time in the past trying to make everything port-agnostic and I was hoping we could do that again." A spark in the ion source can make a USB device drop off the bus and come back; the kernel then gives it a new number (`ttyUSB0` becomes `ttyUSB3`).
- **The names survive that already:** the IOC opens names under `/dev/mist2/` that udev rules make, by serial number or by USB socket (`EPICS/ioc/host/*.rules`, `EPICS/ioc/iocBoot/*/ports.real.cmd`). After the device is back the name points to the new node. Names that do not depend on the socket are NOT this task (question 40 to the owner).
- **Open is whether the running IOC opens the name again** (STATUS.md, P94). My reading of asyn's serial driver in the IOC image (asyn 4-46, `/opt/epics/support/asyn/asyn/drvAsynSerial/drvAsynSerialPort.c`), not tested:
  - A failed write, or a read that ends with an error other than "try again", closes the port. With autoConnect asyn opens the name again, about every 20 s. So a port the IOC **asks** should be back within about 20 s of the device's return.
  - A read that returns no byte is taken as "nothing yet" and closes nothing. A tty whose device is gone gives exactly that, as far as I know the kernel (ASSUMED: the kernel hangs the tty up; a read then returns 0 at once, a write fails with EIO). So a port the IOC **only listens to** would stay on the dead node, silent, until the IOC is restarted. The NT 20's two ports are such ports: nothing is ever written to them.
  - A read that returns 0 at once, asked again and again, could also keep a thread of the IOC busy. Not known; measure it (E3).
- Seen on hardware so far: on 2026-11-25 the INFICON's readings came back valid by themselves each time its plug was back (P76; which plug the owner pulled, the RS-232 or the USB side, is not written down). The NT 20 has been read only by hand recording, never through the IOC.

# Read first
1. `docs/emulation/STATUS.md`: P94, P76, question 40, and A17, A65, A66 on the NT 20.
2. `EPICS/Db/nt20_monitor.db` (the two ages and their limit) and `EPICS/Db/nt20_monitor.proto`, `EPICS/ioc/iocBoot/iocRack/st.cmd`, both `ports.real.cmd`, both `ports.sim.cmd`.
3. `emulation/devtest/run.sh`, `compose.yaml`, `st.cmd`, and the case `emulation/devtest/turbo` (its `ioc.cmd`: the NT 20's ports as TCP ports to the simulator).
4. asyn's serial driver named above (`readIt`, `writeIt`, `closeConnection`, `connectIt`), asynManager's autoConnect (`DEFAULT_SECONDS_BETWEEN_PORT_CONNECT`), the asyn record (`/opt/epics/support/asyn/db/asynRecord.db`, its connect field), and how StreamDevice treats a port that disconnects and connects under a record that waits for input (I/O Intr).

# Decisions (E)
- E1 **A test bed for a serial port that goes away and comes back.** A pseudo-terminal behind a name (a symbolic link, as `/dev/mist2/<name>` is one), opened by the IOC with `drvAsynSerialPortConfigure` and the options of the real port file. A helper carries the bytes between the pseudo-terminal and the device's simulator, and on request takes the device away (the master closed, the name removed) and brings it back after a pause (a NEW pseudo-terminal, another number, the same name). A pseudo-terminal lives in the container that opened it, so the helper runs beside the IOC process; how you build it is yours (a small C program compiled when the case starts, for example). Nothing of it goes into the IOC's own start files.
- E2 **Show first what the test bed is.** With a probe of a few lines: what a read, a write and a poll return on the slave after the master is closed. Write the result into the case's header. That a tty whose USB adapter is gone behaves the same stays ASSUMED until the lab's test (E7); say so wherever the result is used.
- E3 **Measure the IOC as it is, before you change anything,** for one port the IOC asks (your choice of device; say why) and for the NT 20's listening port, each with the device away for 5 s and for 60 s:
  - the seconds from the device's return to the first valid reading, with no restart; or that it never comes back (wait at least 150 s);
  - the lines the IOC logs, counted, while the device is away and after;
  - the IOC process's CPU time while the device is away (from `/proc`, over 30 s), against the same 30 s with the device there;
  - the number of open file descriptors of the IOC before and after.
  Report the four numbers per case as a table. This is the answer to P94 and is worth the task by itself.
- E4 **Where a port does not come back by itself, the IOC opens it again after silence.** For the NT 20: when the age of the last input has passed its limit, the port is closed and opened again, and again once per period while the silence lasts (the period a macro of the database, ASSUMED 30 s; the records come every 8 to 10 s). With the means asyn and the database give (the asyn record's connect field, an option, a record that drives it): **no change to the sources of asyn or StreamDevice.** If only such a change would do, stop and report.
  - Silence is a normal state, for days: the controller switched off at the mains, or a port whose device was never there (the second pump's port today). The re-opening must then be quiet and harmless: no more log lines than today per hour (count them), no file descriptor lost over 100 re-openings, no effect on any other port, no busy thread.
  - A record that was cut by a re-opening is not taken: the database's rule for a damaged record covers it; show it in a test.
- E5 **The asked ports:** if E3 shows one that does not come back, or comes back only after its device needs something sent first, the same remedy or the right one for it; say what you found. What is sent again after a re-opening (a handler at connect, a first command) is checked for the one device you test and read from the protocol files for the others.
- E6 **A table of every serial port of both IOCs** (from both `ports.real.cmd` and the databases): its device, whether the IOC asks it on a period, asks once and then listens, or only listens, and what follows for it after a dropout (tested here, or read and not tested). It goes into `docs/emulation/DESIGN.md` where the ports are described. The network ports are not this task; one sentence on what asyn does for them is enough.
- E7 **The test on hardware, as a section of `docs/emulation/LAB-SETUP.md`,** for the lab session with the owner's hand. Each pull of a plug is the owner's step and needs his word each time; nothing is pumping and nothing is under voltage; the lab session only reads. Two adapters: one the IOC asks (the TIC's) and the NT 20's. What is noted: the kernel's device number before and after (`ls -l` of the name), the IOC's log lines, the seconds from the plug's return to the first valid reading, `TURBO1:age:get`, the IOC's CPU load while the plug is out. No device path of the lab in the text.
- E8 **No new public PV and no change to the plan** is what I expect: the records of the remedy are internal (`$(P):int:...`, as the database has them). If you find a public PV is needed (a sign for the operator that a port is away, beyond the INVALID values of today), do not add it: describe it under NEEDS THE LEAD.
- E9 **Not in scope:** names that do not depend on the USB socket, the udev rules, the Arduino boards' restart on opening their port, the simulators' protocols.

# Deliver (R)
- R1 The new device case (name it for what it tests) with the helper, E2's probe result and E3's table.
- R2 The remedy of E4 (and E5 where needed) in `EPICS/Db/nt20_monitor.db` and where it is loaded, with its tests: the listening port back within a stated time after the device's return, with no IOC restart; the quiet silence; the 100 re-openings.
- R3 E6's table and E7's section.
- R4 In your report: the text for the lead's STATUS.md: what P94 turned out to be (tested, with the numbers), decisions with reasons, assumptions, what is not verified, questions for the owner.

# Acceptance (run each yourself, to its end, after your last commit; give exit codes and counts)
- The new case, twice in a row: `emulation/devtest/run.sh emulation/devtest/<case>`.
- It fails with the re-opening taken out: one changed line, the failing test named, the line restored.
- `emulation/devtest/run.sh emulation/devtest/turbo`; the other device cases if you touched anything they read.
- `flock /tmp/mist2emu.lock sh -c 'make -C emulation registry && make -C emulation plan && make -C emulation plan-check'` without a warning; `git diff --stat` against your starting commit shows nothing under `plan/` (E8).
- `emulation/sim/run_tests.sh` (in `mist2-tools:dev`).
- `flock /tmp/mist2emu.lock make -C emulation test` (the count before, on your starting commit, is in the lead's message).
- The GUI check as in T34's brief, once (the turbopump's card reads this database).
- Both IOCs' start with the real port file (`--network none`, as in T36's brief): "iocRun: All initialization complete" once, exit 124 from `timeout 35`. And the rack IOC once for 200 s the same way: the log lines per minute before your change and after (no device is there, so every serial port is silent: this is the quiet of E4).

# Rules
- Do not invent facts: what a tty does when its USB device goes is ASSUMED until hardware shows it. Mark every such place.
- Do not rename existing PVs.
- Verify yourself; a claim without the command and its result does not count. Do not end your work with a run still going: wait for it, read it, then report.
- The first line of the report is the model line. Then: BRANCH (commits), BUILT, MEASURED (E3's table), VERIFIED (commands, exit codes, counts), DECISIONS, ASSUMED, NOT VERIFIED, QUESTIONS FOR THE OWNER, NEEDS THE LEAD.
