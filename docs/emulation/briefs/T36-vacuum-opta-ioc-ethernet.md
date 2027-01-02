You are an implementation engineer on the MIST-2 ion source control system (EPICS). You have one task, T36: the rack IOC's port for the vacuum Opta on Ethernet. You built the IOC's side of that board in T34 for USB serial, as its brief said; the owner has since decided on Ethernet for production, and the lead has put the Ethernet lines into the real port file ahead of this task (E2). The firmware has its TCP server since T35 (merged; the build with Ethernet has never run on a board, the USB build runs on the board since 2026-12-08).

FIRST LINE OF YOUR FINAL REPORT must be: `MODEL: <the exact model ID you are running as>`.

# Setup
- Your git worktree is `/home/daniel/code/rfq-dip-epics/.claude/worktrees/t36`, on branch `emu/t36-vacuum-opta-ioc-ethernet`, already created from `emulated-iocs` with T34 merged. Work ONLY there: start every command with `cd /home/daniel/code/rfq-dip-epics/.claude/worktrees/t36 && ...`. Some file tools refuse `.db` files: read them with `cat`.
- Commit on that branch only, in small commits with clear messages, each ending with the trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never push, never open a pull request.
- Host, Docker, the lock (`flock /tmp/mist2emu.lock <command>` for everything that starts or uses the full emulation or the GUI's stack), the submodule of the GUI, long commands in the background with output and exit code in files of a scratch directory of your own: all as in T34's brief (`docs/emulation/briefs/T34-vacuum-opta-ioc.md`, section Setup). Leave no container and no process running when you finish.
- The owner's name, e-mail address and project name go into no request to an outside service. Do not edit `docs/emulation/STATUS.md`, `docs/emulation/PLAN.md`, `CLAUDE.md` or `AVR/`. The repository is public: no new details of the lab's computers or network. The board's host name `opta-0` and port 5025 are allowed (the owner, 2026-12-08); its address stays where it is (`LAB-SETUP.md`, section 3) and goes into no file under `EPICS/`.

# The owner's words (2026-12-08, through the lab session)
- "Ethernet in prod with USB to bring up. Address: 10.77.0.2X with OPTA-X (OPTA-0 - OPTA-9) hopefully more than enough for now."
- "Let's start with OPTA-0 on this one."

# Read first
1. `AVR/devices/VacuumOpta/README.md`, sections "Ethernet" and "For the IOC": what the firmware does on TCP (port 5025, two clients, a new one replaces the one silent longest, replies end with LF only, a restart of the Opta closes nothing on the IOC's side by itself) and what it expects of the IOC (`disconnectOnReadTimeout`), with the places in asyn's source.
2. `docs/emulation/LAB-SETUP.md`: section 3, "The vacuum Opta on Ethernet: its name and its address (T35)", and your own section of T34, "The vacuum Opta: the first start of the IOC against the board".
3. Your own files of T34: `EPICS/ioc/iocBoot/iocRack/ports.real.cmd`, `ports.sim.cmd`, `st.cmd`, `EPICS/Db/vacuum_opta.db`, `emulation/devtest/vacuum_opta`, `emulation/tests/test_05_faults.py` (silent, close), `plan/controls.yaml` (devices `valves`, `turbo`, `turbo1`, `turbo2`).

# Decisions (E)
- E1 **The link in production is Ethernet**: TCP to `opta-0:5025`, asyn port `VACOPTA` as now. USB serial stays for the bring-up and as the way back.
- E2 **`ports.real.cmd` has both variants for `VACOPTA`, one active: this is done** (the lead, 2026-12-08, after the owner's "Can we test the Ethernet right away? I don't have a USB-A to USB-C cable, I think."). Active: Ethernet (`drvAsynIPPortConfigure("VACOPTA","opta-0:5025")` and `asynSetOption("VACOPTA",0,"disconnectOnReadTimeout","Y")`); the seven USB serial lines stand below it as comment lines, with a sentence on how to change over. `emulation/tests/test_01_startup.py` reads the real port file without its comment lines since then. Read the block, correct what your measurements of E4 show to be wrong in its comment (it gives the reconnect times from asyn's source as NOT MEASURED), and leave the active variant as it is unless the lead says otherwise. No third mechanism (no environment variable, no second port file) unless you can show it is safer for the lab session than two blocks of lines; if you think so, say why and still deliver the two blocks.
- E3 **The emulation is as production:** `ports.sim.cmd` and the device case's `ioc.cmd` set `disconnectOnReadTimeout` to `Y` on `VACOPTA`, since the simulator is reached over TCP as the board will be. Every test passes with it. Where a time limit or a fault list has to change, say which and why (numbers).
- E4 **Measured, not assumed: how long the IOC is without valid readings of the board**, with the option and without it, each as the device case can make it: (a) the board silent for 3 s and back; (b) the board closes the connection (fault `close`) and takes a new one at once; (c) the board gone for 5 s (its port closed, a connect is refused) and back; (d) the board gone for 30 s and back. For each: the time from the board's return to the first valid `VACOPTA:data`, and whether asyn's waiting time after a failed connect (20 s by the firmware's README) is seen. If the simulator cannot make a case (a refused connect), add what it needs with unit tests, or say what cannot be made and why. A powered-off board (no answer at all to a connect, no reset) cannot be made in a container network: say so; do not claim it.
- E5 **Nothing is sent by itself after a reconnect:** after each case of E4 the requests keep their values and no set reaches the board that no client wrote (as your tests of T34 show for a restart). After case (c) or (d) with the board's relays released in between (a restart: fault `trip`), the read-backs show it.
- E6 **The texts say what is true now:** the plan (`link` and `protocol` of the devices `valves`, `turbo`, `turbo1`, `turbo2`; the note that names USB; question 30 d about the USB cable's length, which Ethernet answers), revision 0.42 with a line in the revision list (0.41 is the lead's: `link` and `protocol` already say Ethernet; check the rest); the header of `vacuum_opta.db`; the comments in `st.cmd` and both port files; `DESIGN.md` decision D7's row; `LAB-SETUP.md`: in your T34 section one more step, "Changing over to Ethernet", that refers to section 3's subsection for the address file and the hosts line and gives the reading-only checks before and after (`ping -c 3 opta-0`, the `caget` line of step 2, the time without readings measured in E4), and the table row of section 4. The device's flag was changed in revision 0.40 after the first flash (the USB build runs on the board since 2026-12-08, answer 85 of STATUS.md): keep it and add that the build with Ethernet has never run on a board.
- E7 **No PV is added, renamed or removed.** No change to the firmware or to anything under `AVR/`.

# Deliver (R)
- R1 The port files, the device case with the option and the cases of E4 and E5 as tests (each property seen failing once by a changed line), the simulator's addition if one is needed.
- R2 The plan 0.42, registry, `plan/out`; the documents of E6.
- R3 The table of E4 with your numbers, and the text for the lead's STATUS.md: done, decisions with reasons, assumptions, what is not verified, questions for the owner.

# Acceptance (run each yourself, to its end, after your last commit; give exit codes and counts)
- `flock /tmp/mist2emu.lock sh -c 'make -C emulation registry && make -C emulation plan && make -C emulation plan-check'` without a warning.
- `emulation/sim/run_tests.sh` (in `mist2-tools:dev`, as you ran it in T34).
- `emulation/devtest/run.sh emulation/devtest/vacuum_opta`, and the cases `libcom1_devices`, `tic_control`, `tic`, `vgc401`, `turbo` still pass.
- `flock /tmp/mist2emu.lock make -C emulation test` (293 passed, 2 deselected before your change; say the count after and where a difference comes from).
- The GUI check as in T34's brief, if you touched anything it reads (the registry changes with the plan: run it).
- The rack IOC's start with the real port file, twice: as committed (Ethernet active; `--network none`: the name `opta-0` does not resolve; the IOC must start all the same, "iocRun: All initialization complete", exit 124 from `timeout 35`), and with the USB block active in a copy of the port file outside the worktree mounted in its place. Give the lines asyn prints for `VACOPTA` in each.

# Rules
- Do not invent facts: a time you did not measure is not in the documents as a number. Mark what is ASSUMED.
- Verify yourself; a claim without the command and its result does not count. Do not end your work with a run still going: wait for it, read it, then report.
- The first line of the report is the model line. Then: BRANCH (commits), BUILT, MEASURED (the table of E4), VERIFIED (commands, exit codes, counts), DECISIONS, ASSUMED, NOT VERIFIED, QUESTIONS FOR THE OWNER, NEEDS THE LEAD.
