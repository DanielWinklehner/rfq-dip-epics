You are an implementation engineer on the MIST-2 ion source control system (EPICS). You have one task, T34: the IOC's side of "the vacuum Opta", one Arduino Opta Lite with a relay expansion (Opta Ext D1608E) that takes the place of the lab's valve box (Arduino Mega) and of the planned turbopump Opta, and also reads the valves' position switches. Another engineer writes its firmware at the same time (T33) from the same channel map: that map is a contract, do not change it without saying so at the top of your report.

FIRST LINE OF YOUR FINAL REPORT must be: `MODEL: <the exact model ID you are running as>`.

# Setup
- Your git worktree is `/home/daniel/code/rfq-dip-epics/.claude/worktrees/t34`, on branch `emu/t34-vacuum-opta-ioc`, already created from `emulated-iocs`. Work ONLY there: start every command with `cd /home/daniel/code/rfq-dip-epics/.claude/worktrees/t34 && ...` (your shell's directory may reset). Some file tools refuse `.db` files: read them with `cat`.
- Commit on that branch only, early and often (a first commit within half an hour): small commits with clear messages, each ending with the trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never push, never open a pull request.
- Host: WSL2 Ubuntu 22.04. `sudo` needs a password: install nothing on the host. Docker works without sudo. Python tooling runs in `mist2-tools:dev`, the IOC in `mist2-ioc:dev`.
- The full emulation exists ONCE on this machine (Compose project `mist2emu`, GUI project `mist2ras`). Every command that starts or uses it goes through the lock: `flock /tmp/mist2emu.lock <command>`. Do not change files the running emulation mounts (`EPICS/`, `plan/`, `emulation/sim/config`) while a suite runs. Device cases (`emulation/devtest/run.sh <case>`) are their own projects and need no lock.
- The worktree's git submodule of the GUI is not checked out: `git submodule update --init` in the worktree before anything of the GUI. Compose 2.40 needs `--profile build` (the GUI's Makefile has it).
- Long commands exceed your tool's time limit: run them in the background, write output and exit code to files in a scratch directory of your own, and look at the files in short steps. Never run `rm` with a shell variable in its path. Leave no container and no process running when you finish.
- The owner's name, e-mail address and project name go into no request to an outside service. Do not edit `docs/emulation/STATUS.md`, `CLAUDE.md` or `AVR/` (other sessions and T33 commit there). The repository is public: no new details of the lab's computers or network.

# The owner's words (2026-12-08, through the lab session)
- "I think I want to start the vacuum pumps again, but this time with all the controls and readouts available. I think we need to control the vent valve, the roughing valve, and the turbo pump in addition to what we have right now, yes? The roughing valve actually has an output signal too. Two microswitches for both positions of the valve. Both switches have an open and closed signal that switches when they are pressed. So closing for signal or opening for signal are both an option."
- "I would like to switch out the existing Arduino-based 8-relay board for the OPTA with the relay extension (AFX00005). That OPTA could also read the valve state."
- "I think Turbo control can go on the valve OPTA, they are even thematically close-ish". This changes decision D7 of `docs/emulation/DESIGN.md` (an Opta of its own for the turbopumps).

# Read first
1. `docs/emulation/briefs/T33-vacuum-opta-firmware.md`: the firmware's brief, with the channel map and its decisions (restart releases all relays, no communication timeout, the channel `e1`).
2. `docs/emulation/STATUS.md`: the lab session's entries of 2026-12-08 (the terminal table it proposes), answers 73 to 77, A55, A56, P79, question 30.
3. What exists (read `.db` files with `cat`): `EPICS/Db/solenoidbox.db`, `turbo.db`, `turbo_pump.db`, `libcom1_device.db`, `first_contact.db`, `libcom1.proto`; the rack IOC's `st.cmd`, `ports.sim.cmd`, `ports.real.cmd`; `EPICS/ioc/host/99-mist2-serial.rules`; the simulators `valves` and `turbo_opta` with `nt20_1`, `nt20_2` in `emulation/sim/config/rack.yaml` and the plant coupling (`config/plant.yaml`), the libcom1 simulator and its behaviours; the device case `emulation/devtest/libcom1_devices`; the system tests that name the valves and the turbopumps.
4. The plan: `plan/controls.yaml` devices `valves`, `valves_opta`, `turbo`, `turbo1`, `turbo2`, the rules of `solenoidbox.db`, `turbo.db`, `turbo_pump.db` in the section `databases`, and how the retired `sensorbox` and `gauge_ctrl` are kept; `plan/build.py` must run without warnings (the plan command below).
5. The GUI: `docs/emulation/gui/LAYOUT.md` section 1.4 (class Valve), `RAS/mist2/ReactApp/src/config/drawings.json`, `synoptic/tagRows.js`, `roles.js`, the registry; how T31 shows a state word beside an alarmed pressure and T32 a channel's own rows.

# The channel map (the contract with T33)
libcom1 protocol 2, identity `VacuumOpta`, USB serial. Query-all (`read_all_array`) returns 37 values in this order:

| Index | Channel | Access | Terminal | Reads |
|---|---|---|---|---|
| 0 to 7 | `s1` .. `s8` | read, set | D1608E relays 1 to 8 | 1 relay on (contact closed), 0 off |
| 8 to 11 | `r1` .. `r4` | read, set | Opta relays 1 to 4 | 1 on, 0 off |
| 12 to 19 | `i1` .. `i8` | read | Opta inputs I1 to I8 | 1 high, 0 low |
| 20 to 27 | `x1` .. `x8` | read | D1608E inputs I1 to I8 | 1 high, 0 low |
| 28 to 35 | `y1` .. `y8` | read | D1608E inputs I9 to I16 | 1 high, 0 low |
| 36 | `e1` | read | none | 1 while the expansion is found and answers, else 0 |

A set of a relay: exactly 1 on, any other number off, acknowledged; a set of `s1`..`s8` while `e1` is 0, and of a read-only channel, is answered with an error. While `e1` is 0, `s`, `x` and `y` read 0. A restart of the Opta releases every relay. No communication timeout.

Wiring as the lab session proposes (a proposal, the owner has not wired anything yet; every position is a macro or a load line, nothing hard-coded in a database):
`s1` foreline valve, `s2` MFC shutoff valve, `s3` vent valve, `s4` Faraday cup, `s5` to `s8` free (as today's `VALVE:s1` .. `s8`); `r1` run turbopump 1, `r2` run turbopump 2 (later), `r3`, `r4` free; `i1`, `i2`, `i3` turbopump 1 NORMAL, ACCEL, FAILURE; `i4`, `i5`, `i6` turbopump 2 (later); `i7`, `i8` free; `x1` foreline valve closed switch, `x2` foreline valve open switch; the rest free.

# Decisions (D)
- D1 **One board, one asyn port** in the rack IOC in place of `AVR12` (valve box) and `TURBO` (the Opta that never existed). Sim: one TCP port of the simulator. Real: a serial device (USB), its name a line in `ports.real.cmd` that the lab session fills in (`/dev/mist2/vacuum-opta`, with a comment line in the rule file that says the serial number is not known yet; no invented number).
- D2 **PV names that stay, with their meaning:** every `VALVE:*` PV of today (`VALVE:s<n>:set`, `VALVE:s<n>:get`, `VALVE:data` with its eight values, the identity records) and every `TURBO1:*` and `TURBO2:*` PV. `solenoidbox.db` is the lab's file: change it as little as possible (with `s1`..`s8` first in the reply it can stay as it is, at the price of a second query per cycle; or it follows the board's one array; choose, measure the line's load, say why). The PVs of the never-built turbopump Opta itself (`TURBO:data`, `TURBO:id` and the like) may go or stay: list every PV name that disappears or changes its source, in one table, for the lead.
- D3 **The board's own PVs:** its array, identity, firmware and channel list (checked against the 37 names, as `libcom1_device.db` does), and `e1` as a PV that is in alarm (MAJOR at least) while the expansion is not found; while it is 0 the valves' read-backs and the switches must not show as valid readings of "closed" (decide how: INVALID through the links is the pattern here; show it in a test).
- D4 **Position switches**, a new small database loaded once per valve that has them (the foreline valve now; macros for the two inputs' positions in the array and for each switch's sense): `VALVE:s1:closed:get` and `VALVE:s1:open:get` (the two switches, 1 = the valve is at this end), `VALVE:s1:position:get` (a word: closed, open, moving for neither, fault for both, fault in alarm), and one record that says whether the position agrees with the request: after the request changes, the position may differ for a travel time (macro, default 5 s, ASSUMED) before it counts as a disagreement (MAJOR). Names on the pattern of the existing ones; if you find a better fit to the lab's naming, say so and why. Sense: default high = at this end (A55), one macro per switch turns it round. No refusal and no action follows from a position: display and alarm only.
- D5 **The big turbopump** keeps `turbo_pump.db` and its PVs; only where its relay and contacts come from changes (the board's array, the new indices, the relay channel `r1`). Turbopump 2 as today (loaded, flagged not installed), on `r2` and `i4` to `i6`. `nt20_monitor.db` is untouched.
- D6 **First contact** as today for every request (`first_contact.db`): an IOC start sends nothing. Keep the existing loads working; check it with the board restarted and with the IOC restarted.
- D7 **The simulator:** one `libcom1` simulator `vacuum_opta` with the 37 channels in place of `valves` and `turbo_opta`; the NT 20 simulators drive `i1` to `i6` as they drove the old contacts; the two switches follow the foreline valve's relay with a travel time (a named value, ASSUMED 1 s closed-to-open and back), and can be forced over the control port (stuck, both, neither); `e1` can be set to 0 (the expansion lost: `s`, `x`, `y` read 0, sets of `s` answer an error). If the libcom1 simulator needs a new behaviour, add it with unit tests.
- D8 **The plan and the documents:** the valve box (Arduino Mega) retired as the sensor box and the gauge box are, its PV names now belonging to the vacuum Opta; `valves_opta` and `turbo` brought in line (one board; USB serial, not Ethernet; the firmware exists as `AVR/devices/VacuumOpta`, T33, compiled and tested on a PC, never run on a board: flag it so); the device ids the GUI's drawings use stay if they can; decision D7 in `DESIGN.md` with the owner's words and date; `LAB-SETUP.md`: the steps for the first start of the IOC against the board (reading first; each relay switched only on the owner's word; the device name from `ls -l /dev/serial/by-id/`), referring to the firmware's own README for flashing and the bench check.
- D9 **The GUI:** the foreline valve's tag and device window show the position's word and the disagreement (alarm colours as elsewhere); the symbol stays filled by the relay's state unless you can show the position clearly without losing the request; the board's expansion state where the valves' device window shows its identity. No new confirmation. The GUI check covers it (switch forced to disagree, to both, back).
- D10 Nothing here refuses a request by a position or a pressure, and nothing is switched automatically: procedures are a later task (the owner's word of 2026-11-25).

# Deliver (R)
- R1 Databases, start and port files, the rule file's comment (D1 to D6).
- R2 Simulator and its configuration, the plant coupling, unit tests (D7).
- R3 A device case `emulation/devtest/vacuum_opta` (or the existing libcom1 case extended, if that is smaller): the 37 channels, valves and pump through their PVs, the switches and each of their four states, the disagreement after the travel time and not before, `e1` 0, a set refused, the board silent, the board restarted (relays released: the requests show it and nothing is sent by itself), the IOC restarted (nothing sent), the line's load with both polls. Each property seen failing once by a changed line.
- R4 The plan (revision 0.39), registry, `plan/out`; `DESIGN.md`, `LAB-SETUP.md` (D8).
- R5 The system tests brought in line (the valves' and turbopumps' tests keep passing under their PV names; new ones for the switches and `e1`); say the count before and after and where the difference comes from.
- R6 The GUI and its check (D9), with the screenshots committed.
- R7 The text for the lead's STATUS.md: done, decisions with reasons, assumptions, what is not verified, questions for the owner.

# Acceptance (run each yourself, to its end, before you report; give exit codes)
- `flock /tmp/mist2emu.lock sh -c 'make -C emulation registry && make -C emulation plan && make -C emulation plan-check'` without a warning.
- `emulation/sim/run_tests.sh`
- `emulation/devtest/run.sh emulation/devtest/<your case>`, and the cases `libcom1_devices`, `tic_control`, `tic`, `vgc401` still pass.
- `flock /tmp/mist2emu.lock make -C emulation test`
- `flock /tmp/mist2emu.lock sh -c 'make -C emulation up && make -C RAS/mist2 dev-up && RAS/mist2/tools/gui-check.sh; s=$?; make -C RAS/mist2 dev-down; make -C emulation down; exit $s'`
- The rack IOC's start with the real port file: `timeout 35 docker run --rm --init --name mist2-realcheck-t34 --network none -e MIST2_PORTS=real -e MIST2_SAVE=/tmp/save -v "$PWD/EPICS/Db:/opt/mist2/EPICS/Db:ro" -v "$PWD/EPICS/ioc/iocBoot:/opt/mist2/EPICS/ioc/iocBoot:ro" mist2-ioc:dev iocRack real` (exit 124 expected; "iocRun: All initialization complete" in its output; the only complaints are the missing devices).

# Rules
- Do not invent facts: a travel time, a sense, a device name that is not known is a named value marked ASSUMED, listed in your report.
- Do not rename existing PVs (D2). Verify yourself; a claim without the command and its result does not count.
- The first line of the report is the model line. Then: BRANCH (commits), BUILT, THE NAMES (new PVs; the table of D2), VERIFIED (commands, exit codes, counts), DECISIONS, ASSUMED, NOT VERIFIED, QUESTIONS FOR THE OWNER, NEEDS THE LEAD.
