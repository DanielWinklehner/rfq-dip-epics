You are an implementation engineer on the MIST-2 ion source control system (EPICS). You have one task, T38: the data output of the turbopump controller TURBOTRONIK NT 20 as the real unit sends it, in place of the invented record format of T5.

FIRST LINE OF YOUR FINAL REPORT must be: `MODEL: <the exact model ID you are running as>`.

# Setup
- Your git worktree is `/home/daniel/code/rfq-dip-epics/.claude/worktrees/t38`, on branch `emu/t38-nt20-records`, already created from `emulated-iocs` (with T37 merged). Work ONLY there: start every command with `cd /home/daniel/code/rfq-dip-epics/.claude/worktrees/t38 && ...`. Some file tools refuse `.db` files: read them with `cat`.
- Commit on that branch only, in small commits with clear messages, each ending with the trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never push, never open a pull request.
- Host, Docker, the lock (`flock /tmp/mist2emu.lock <command>` for everything that starts or uses the full emulation or the GUI's stack), the submodule of the GUI, long commands in the background with output and exit code in files of a scratch directory of your own: all as in T34's brief (`docs/emulation/briefs/T34-vacuum-opta-ioc.md`, section Setup). Leave no container and no process running when you finish.
- The owner's name, e-mail address and project name go into no request to an outside service. Do not edit `docs/emulation/STATUS.md`, `docs/emulation/PLAN.md` or `CLAUDE.md`. The repository is public: no new details of the lab's computers or network, and no device path of the lab goes into any file (E7).

# What was seen on hardware (2026-12-09, lab session; the unit's pump was OFF)
Read the lab session's entry in `docs/emulation/STATUS.md`, section "Seen on hardware, lab session": "2026-12-09: the NT 20 sends: seven records of 436 bytes in 60 s on the new lead; the record's layout", and the entries around it. In short:

- Line: 9600 baud, 8 data bits, no parity, 1 stop bit, no handshake. The unit only sends. Every byte seen is printable ASCII, CR (0x0D) or LF (0x0A).
- One record is 436 bytes: 11 lines, each ended by CR LF, no byte between two records. Seven records in 60 s (the manual says every 8 s; the interval was not timed).
- A field is a name left-aligned in 9 characters, `=`, a number right-aligned in 5 characters. Two fields per line with 4 spaces, `;` and 5 spaces between them. Line 1 has the text `V2.6` in the second field's place, without `=`. Line 11 has one field and ends with the 4 spaces, `;` and 5 spaces. Line lengths with the line end: 31, nine times 42, 27.
- The record seen (spaces exact; the entry in STATUS.md has it in a code block, take it from there):

      CRC      =18591    ;     V2.6
      PTCK1    =    9    ;     PTCT     =    9
      NKORR    =  129    ;     EVZRG    =    0
      PSTEU    =  127    ;     PTCK2    =    7
      Uzwk     =    4    ;     Izwk     =    7
      GATE_TIME=10500    ;     UOFFSET  =    0
      PT_TEMP  =    0    ;     U24V     =  153
      U12V     =  147    ;     USER     =  147
      TMP_TYPE =    9    ;     f_STATOR =  597
      TMP_ZU   =    0    ;     FAILURE  =    0
      OVLD     =    0    ;     

- **Not known:** what the names mean, their units, whether a number can be negative or wider than 5 characters, which fields change, what the unit sends while it starts, runs or has failed, and what `CRC` is computed over. All seven records of the 60 s were the same, byte for byte (the `CRC` field too). **With the pump off `f_STATOR` reads 597, the value it ended at the last time the pump ran** (the next section).

# What was seen with the pump running (2026-12-09, afternoon; the owner's recording on the rack server, read by the lab session)
Read the lab session's entry in `docs/emulation/STATUS.md`, "Seen on hardware, lab session", on the NT 20's records with the pump running (the same day, after 14:32), and anything it adds later on the run-down. 314 records from standstill through the run-up to full speed, every one whole (11 lines, 20 numbers and the text `V2.6`), one every 8 to 10 s, mostly 9. In short:

- **`TMP_ZU` is a state:** 0 at standstill; 3 from the pump's start; 4 from `f_STATOR` 482; 5 from `f_STATOR` 595 and from then on at full speed. What the unit calls these states is not known, and no other value has been seen.
- **`f_STATOR` follows the pump only while `TMP_ZU` is not 0:** 68 in the first running record, rising evenly by about 1.5 a second, 595 after 5 min 51 s, 597 from then on. **At standstill it keeps the last value: 597 with the pump standing.** The simulator's configuration gives the pump 600 Hz (`rack.yaml`: a TURBOVAC 1000 C at 36,000 rpm, the type being the owner's "I think"), so the stator's frequency in Hz is the reading that fits (the lead's assumption A65); **the unit is not confirmed** (the owner has been asked what the unit's front shows at speed).
- `Uzwk`: 4 at standstill, 38 rising to 179 in the run-up, 192 to 198 at speed. `Izwk`: 7 at standstill, 176 to 193 in the first part of the run-up, 136 to 144 after it, falling to 19 to 20 within about 100 s of reaching speed. The intermediate circuit's voltage and current is a reading of the two names, not a finding; no unit is known.
- `GATE_TIME`: 10500 at standstill, 6688 falling to about 2970 in the run-up, rising to about 5650 at speed. `UOFFSET`: 0 at standstill, 17 while running. `U12V` 146, down to 136 in the run-up. `PTCT` 9, for some minutes 8. `U24V` 152 to 155, `USER` 147 to 150. `PSTEU` 128 in all 314 (127 in the morning's seven).
- The same in all 314: `CRC` 18591, `PTCK1` 9, `NKORR` 129, `EVZRG` 0, `PTCK2` 7, `PT_TEMP` 0, `TMP_TYPE` 9, `FAILURE` 0, `OVLD` 0.
- **Not known yet:** the run-down (which state `TMP_ZU` shows while the pump coasts, and whether `f_STATOR` follows it down), a failure, and every unit. The lead passes on what the lab session reports while you work.

# Read first
1. `EPICS/Db/nt20_monitor.db` and `nt20_monitor.proto` (T5: the invented format of one line, the age, the disabling of stale values), `EPICS/Db/turbo_pump.db` (the pump's start and its three contacts on the vacuum Opta: not part of this task), the rack IOC's `st.cmd` and both port files (ports `NT20_1`, `NT20_2`).
2. `emulation/sim/mist2sim/devices/nt20_monitor.py` (the pump model and `format_record()`), `emulation/sim/tests/test_nt20_monitor.py`, `emulation/sim/config/rack.yaml` (`nt20_1`, `nt20_2`), the device cases `emulation/devtest/turbo` and `emulation/devtest/vacuum_opta` (both load `nt20_monitor.db`), `emulation/tests/test_05_faults.py` (the NT 20's faults; `raw` stays valid under garbage).
3. The GUI: `RAS/mist2/ReactApp/src/components/devices/Turbo.jsx`, the expert view, the registry's devices `turbo1`, `turbo2`.
4. The plan: `plan/controls.yaml`, devices `turbo`, `turbo1`, `turbo2`, the database entry `nt20_monitor.db`; `docs/emulation/DESIGN.md` section 4; `docs/emulation/LAB-SETUP.md`, the NT 20's parts.

# Decisions (E)
- E1 **The parser reads the record as it was seen, and nothing is guessed.** The IOC shows each of the 20 numbers in a record of its own under the unit's own name, spelled as the unit spells it, proposed `$(P):nt20:<NAME>:get` (`TURBO1:nt20:f_STATOR:get`, `TURBO1:nt20:Uzwk:get`, ...), integer, without a unit, with a description that says the meaning is not known; and the text of line 1 (`V2.6`) in `$(P):nt20:version:get`. The names' pattern is the lead's assumption: keep it in one place so that it is changed easily.
- E2 **A record is taken whole or not at all.** All numbers the IOC shows come from one and the same record. A record that is damaged, cut short, has another number of lines or another name in a field's place gives no values (the numbers keep what they had and turn INVALID when the age limit is reached, as stale values do now); an IOC that starts in the middle of a record takes the first whole one. How you frame a record (by its lines, or by the silence between two records: a record takes 0.45 s to send and the next comes seconds later) is yours to choose; say why, and show each of these cases with a test. Numbers are read without assuming more than was seen where that costs nothing: a number wider than 5 characters or with a minus sign must not be taken as another number silently; say what your parser does with each.
- E3 **`$(P):raw:get` and `$(P):age:get` keep their names and meanings:** the last record as it came (now 436 bytes in 11 lines: enlarge it, and say how line ends are shown), and the seconds since the last record. The age limit's default (20 s) stays unless your reading of the seen interval (seven records in 60 s) says otherwise.
- E4 **`$(P):speed:get` follows `f_STATOR`, but only while `TMP_ZU` says that the pump runs; `$(P):current:get` stays without a source.** Both keep their names; do not rename and do not remove them.
  - The speed's source is a configuration value of the load line in `st.cmd`: the field (`f_STATOR`), a factor (1; the record's unit is Hz already, ASSUMED to be the field's), and **the gate: the state field (`TMP_ZU`) and the list of its values in which the speed's field follows the pump** (3, 4, 5 as seen). With `TMP_ZU` at any other value the speed is INVALID: **a standing pump must never read 597, and it does not read 0 either**, because nobody has seen yet whether 0 means that the rotor stands or only that the drive is off while it coasts. Make "the value to show in these states" a second configuration value, empty today, so that the day the run-down is read it is one line. Tests: with the gate open the speed follows the field; with `TMP_ZU` 0 and `f_STATOR` 597 it is INVALID; with the source left empty it is INVALID.
  - `$(P):current:get` gets no source: `Izwk` has no unit and its meaning is a guess. The same mechanism (field and factor) is there for it, empty.
  - `TMP_ZU` is shown as its number, like the other fields. No state gets a word in the IOC or the GUI: the plan's notes say what was seen at each value.
  - In the GUI the 20 numbers and the version are shown in the pump's window or the expert view (your choice; say which and why), under the unit's names; the speed shows its value or INVALID as the GUI shows any INVALID value.
- E5 **The simulator sends records of this layout,** byte for byte: given the numbers of the record seen with the pump off, `format_record()` returns exactly those 436 bytes (a unit test with the record above as its fixture, checked in length and content). Every field of the record is a signal of the simulator that the control port can set (so that tests change them); at rest they hold the values seen. **The pump model drives two of them, as seen:** `TMP_ZU` (0 while the pump stands, 3 from its start, 4 and 5 from the frequencies seen, as configuration values) and `f_STATOR` (the model's speed in Hz while `TMP_ZU` is not 0; at standstill it keeps the last value, and it holds 597 at the simulator's start, as the real unit did). What the model does in its run-down is not known from hardware: make it a configuration value and mark it ASSUMED. The other fields keep their values at rest unless a test sets them: do not model what is not understood, and say in `rack.yaml` that a running simulated pump still sends the standstill's `Uzwk` and `Izwk`. The model's own times (start, run-up, the three contacts to the Opta) stay as they are: they are the emulation's choice, shorter than the 5 min 51 s seen, and the comment says so. The faults of the simulator's core still work on this port (silent, garbage, close); a record cut in the middle can be made (add what is needed, with unit tests).
- E6 **The emulation is as production:** `st.cmd` is the same for both, so in the emulation `TURBO<n>:speed:get` follows the simulated pump while it runs and is INVALID while it stands, and `:current:get` is INVALID. Whatever in the tests, the plant model, the GUI check or the logger's lists relied on a speed of 0 at standstill or on the current follows; say what changed and why. The plant model reads the simulator's own speed signal, not the record: check that this still holds. `TURBO<n>:state:get` and the other records of `turbo_pump.db` do not depend on this port and are unchanged.
- E7 **The real port file:** check that the lines of `NT20_1` and `NT20_2` in `ports.real.cmd` set what was seen (9600 baud, 8 data bits, no parity, 1 stop bit, no handshake) and correct them if not. Do **not** put a device path there: the adapter's socket is not final and the owner is asked first. The comment says what was seen and that the port holds no device yet.
- E8 **The texts say what is true now:** the headers of `nt20_monitor.db`, `nt20_monitor.proto` and the simulator (the layout is seen on hardware, 2026-12-09, with the pump off and running; `TMP_ZU` and `f_STATOR` as seen, every unit and the other fields' meaning NOT KNOWN; no longer "invented"); the plan (devices `turbo`, `turbo1`, `turbo2`: the new PVs, the notes, the flag; the next revision after the one you find, with a line in the revision list); `DESIGN.md` section 4; `LAB-SETUP.md`: the lead as it was made and seen working (the unit sends on pin 2 of its 25-pin socket: pin 2 to pin 2 of the 9-pin adapter, pin 7 to pin 5; the adapter's pin 3 unconnected), the reading-only checks once the port has a device (`caget -S TURBO1:raw:get.VAL$`, the age, two of the numbers), and what to send back when the pump runs (a recording of a minute and what the unit's front shows). `python plan/build.py` without a warning, registry and `plan/out` regenerated.
- E9 **No existing PV is renamed or removed.** The internal records (`$(P):int:*`) may change. List the new PVs in your report.

# Deliver (R)
- R1 The protocol and database, the simulator with its unit tests, the device case `turbo` with the cases of E2 and E4 as tests (each property seen failing once by a changed line; say which line and what the test said), the device case `vacuum_opta` and the system tests still passing.
- R2 The GUI of E4 with its check; the plan, registry, `plan/out`; the documents of E8.
- R3 The list of new PVs; what your parser does with a wider or negative number; and the text for the lead's STATUS.md: done, decisions with reasons, assumptions, what is not verified, questions for the owner.

# Acceptance (run each yourself, to its end, after your last commit; give exit codes and counts)
- `flock /tmp/mist2emu.lock sh -c 'make -C emulation registry && make -C emulation plan && make -C emulation plan-check'` without a warning.
- `emulation/sim/run_tests.sh` (in `mist2-tools:dev`).
- `emulation/devtest/run.sh emulation/devtest/turbo` and `emulation/devtest/run.sh emulation/devtest/vacuum_opta`; the other device cases if you touched anything they read.
- `flock /tmp/mist2emu.lock make -C emulation test` (give the count before your change, on your branch's starting commit, from the lead's message, and after; say where a difference comes from).
- The GUI check as in T34's brief (the same: count before and after).
- The rack IOC's start with the real port file (`--network none`, as in T36's brief): "iocRun: All initialization complete", exit 124 from `timeout 35`; give the lines asyn prints for `NT20_1` and `NT20_2`.

# Rules
- Do not invent facts: a field's meaning, a unit or a time you did not see is not in the documents. Mark what is ASSUMED.
- Do not rename existing PVs.
- Verify yourself; a claim without the command and its result does not count. Do not end your work with a run still going: wait for it, read it, then report.
- The first line of the report is the model line. Then: BRANCH (commits), BUILT, NEW PVS, VERIFIED (commands, exit codes, counts), DECISIONS, ASSUMED, NOT VERIFIED, QUESTIONS FOR THE OWNER, NEEDS THE LEAD.
