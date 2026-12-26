You are an implementation engineer on the MIST-2 ion source control system (EPICS). You have one task, T42: two checks failed once each without a fault being found. Find the cause of the one in the system tests by measurement and mend it where it belongs; give the GUI check's reloads a second try.

FIRST LINE OF YOUR FINAL REPORT must be: `MODEL: <the exact model ID you are running as>`.

# Setup
- Your git worktree is `/home/daniel/code/rfq-dip-epics/.claude/worktrees/t42`, on branch `emu/t42-checks-without-fault`, already created from `emulated-iocs` (with T38 and T39 merged). Read `CLAUDE.md` at its top first.
- Commit on that branch only, in small commits with clear messages, each ending with the trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never push, never open a pull request, never merge, fetch or pull.
- Host: WSL2 with Docker, no `sudo`. Everything that starts or uses the full emulation (Compose project `mist2emu`) or the GUI's stack runs as `flock /tmp/mist2emu.lock <command>`: one copy at a time, shared with other engineers, and the lock is not first come, first served. Device cases (`emulation/devtest/run.sh <case>`) have a network of their own and need no lock. Long commands in the background; wait for them, do not poll.
- **Do not rebuild the shared images** (`mist2-ioc:dev`, `mist2-tools:dev`, the GUI's): other engineers' runs use them.
- **Do not change a file that a running emulation mounts** while it runs; make your change, then start the run.
- The owner's name, e-mail address and project name go into no request to an outside service. Do not edit `docs/emulation/STATUS.md`, `docs/emulation/PLAN.md` or `CLAUDE.md`. The repository is public: no device path, address or serial number of the lab goes into any file.
- A safety check in this environment refuses shell commands it cannot read as harmless (for example a removal with the path in a variable). Do not work around a refusal: use another way (a new folder name) and say so in your report.

# What was seen
- **P97, the system tests (the lead's run of 2026-12-12 on your starting tree):** `make -C emulation test` ended with 45 failed, 257 passed. The first failure was `emulation/tests/test_04_ack.py::test_acknowledged_set_to_silent_device_alarms_and_is_not_executed[VALVE:s6:set]`: the vacuum Opta's simulator was made silent, the write ended in alarm as it must, the simulator was freed, the device's other PVs read valid again, and then the write in the test's `finally` that puts the request back left it `VALVE:s6:set=0.0 INVALID/COMM` (the assertion at the end of `unacknowledged`). The cases s1 to s5 had passed just before. Then s7 and s8 failed at their start ("not within 15 s: valves before the test: ..."), and all 42 cases of `test_05_faults.py` failed at their start with "not within 20 s: the other PVs before the fault: []". The tests after `test_05` passed. A second run on the same tree passed: 303 passed, 2 deselected. The computer was not busy (28 cores, load below 1).
- The same case passed on 2026-12-09 on the tree with T38 and in every run of T39's engineer. T39's merge changed neither the valve records nor the vacuum Opta's port nor these tests.
- **The lead's guess, not shown, and not to be mended as if it were shown:** a request sent while the simulator was silent runs into its reply timeout up to a second after the simulator is freed; the emulation's port for the vacuum Opta is a TCP port with `disconnectOnReadTimeout` (`EPICS/ioc/iocBoot/iocRack/ports.sim.cmd`, as production's `ports.real.cmd`), so the port closes on that timeout and is open again a moment later; a write in that moment ends in COMM.
- **Why it matters beyond the test:** if the IOC can lose a write shortly after the board answers again, an operator's request in that moment ends in alarm though the board is there, and a step of the start sequence (T39: a request must read back without alarm within 2 s) stops on it.
- **P96, the GUI check (T39's engineer, 2026-12-09):** one of three runs ended with `FAIL scale: page.waitForSelector: Timeout 30000ms exceeded` in step 12 (lin and log), on `main.reload()`; the same run logged "/?tab=infrastructure did not render within 30 s, loading it again". The runs before and after passed. `RAS/mist2/tools/gui-check.mjs` has three `reload()` calls followed by `waitForSelector("[data-banner]")` with no second try; its `open()` has one.

# Read first
1. `emulation/tests/test_04_ack.py`, `test_05_faults.py` (`quiet`, `others_of`, `run_fault`), `system.py` (`fault`, `wait_for`, `put`, the monitors), `emulation/tests/README.md`, `emulation/Makefile` (the target `test` and its `ARGS`).
2. `EPICS/Db/vacuum_opta.db`, `first_contact.db`, `libcom1.proto` (`com1_setLink_ack`), the rack IOC's `st.cmd` (the valve records), `ports.sim.cmd` and `ports.real.cmd` (the comment on `disconnectOnReadTimeout` with what T36 measured).
3. The vacuum Opta's simulator and how a fault "silent" is set and cleared (`emulation/sim`), and the device case `emulation/devtest/vacuum_opta`.
4. `RAS/mist2/tools/gui-check.mjs`: `open()` and the three reloads; `gui-check.sh`.

# Decisions (E)
- E1 **See it fail before you change anything.** Run the valve cases of `test_04_ack.py` in a loop against the emulation, with the rack IOC's and the simulator's log of each run kept until the run is judged (a folder outside the repository). Choose the loop so that a rare failure has a fair chance: at least 60 passes over the eight valve cases, more if a pass is quick. If it does not fail, widen before you give up: the whole of `test_04_ack.py`, then the tests in the suite's order up to it. You may raise asyn's trace on the port `VACOPTA` for these runs, in the emulation only and in no committed file. Report the count: runs, failures, which case.
- E2 **Name the cause from what the logs show,** with the lines: what was sent, what came back, when the port closed and opened, when the test wrote. If the lead's guess is wrong, say what it is instead. If you cannot make it fail, say so plainly, change nothing in the IOC on a guess, and do E4 and E5 only.
- E3 **Mend it where it belongs.** If the test writes into a window that an operator could hit as well, the fault is the IOC's or the port's and not only the test's: say what an operator sees on hardware in that case, and propose the mend with its cost before you build anything that changes how production talks to the board. A change to `disconnectOnReadTimeout` or to the valve records needs the device case `vacuum_opta` (28 tests, T36's measurements) to pass unchanged, and no PV is renamed. If the fault is the simulator's or the test's (a request swallowed at the moment the silence ends, a write before the device has settled), mend it there, and say why an operator cannot hit it.
- E4 **One failed case shall not make 44 others fail without saying why.** The message of `test_05`'s wait before a fault (and of `test_04`'s wait before a case) names every PV that is INVALID at that moment, with its value, status and since when, not only those that turned INVALID in the last second. Whether a case that leaves its request in alarm puts it in order again before it fails (so that the next cases can run) is yours to decide and to give a reason for; do not loosen the precondition itself (no fault is started on a device that has not settled).
- E5 **The GUI check's reloads get the second try of `open()`,** through one helper used by all three, with a "note:" line when the second try was needed, as `open()` writes one. Nothing else in the check changes.
- E6 No new PV and no change of the plan are expected. If a database changes, `plan/controls.yaml` stays true and `python plan/build.py` runs without a warning.

# Deliver (R)
- R1 The measurement of E1 and the cause of E2, in your report and, in short, where the mend is (a comment at the place).
- R2 The mend of E3 with a test that fails without it, or the plain statement that it could not be made to fail.
- R3 E4 and E5.
- R4 In your report: the text for the lead's STATUS.md (what P96 and P97 turned out to be, decisions with reasons, assumptions, what is not verified, questions for the owner).

# Acceptance (run each yourself, to its end, after your last commit; give exit codes and counts)
- E1's loop again after the mend, the same number of runs: no failure.
- `flock /tmp/mist2emu.lock make -C emulation test`, twice. On your starting commit: 303 passed, 2 deselected, about 17 minutes.
- The GUI check, twice (the command of T34's brief, under the lock). On your starting commit: 438 PASS, 0 FAIL.
- `emulation/devtest/run.sh emulation/devtest/vacuum_opta` (28 passed on your starting commit), and every other device case whose files you touched.
- `emulation/sim/run_tests.sh` in `mist2-tools:dev` (217 unit tests) if you touched a simulator.
- `flock /tmp/mist2emu.lock sh -c 'make -C emulation registry && make -C emulation plan && make -C emulation plan-check'` without a warning; `git diff --stat` against your starting commit shows nothing under `plan/` unless E6 applies.
- If you touched anything under `EPICS/`: both IOCs' start with the real port file (`--network none`, as in T36's brief): "iocRun: All initialization complete" once, exit 124 from `timeout 35`.

# Rules
- Do not invent facts: a cause is what a log shows. Mark every guess as a guess.
- Do not rename existing PVs.
- Verify yourself; a claim without the command and its result does not count. Do not end your work with a run still going: wait for it, read it, then report.
- The first line of the report is the model line. Then: BRANCH (commits), MEASURED (E1), CAUSE (E2), BUILT, VERIFIED (commands, exit codes, counts), DECISIONS, ASSUMED, NOT VERIFIED, QUESTIONS FOR THE OWNER, NEEDS THE LEAD.
