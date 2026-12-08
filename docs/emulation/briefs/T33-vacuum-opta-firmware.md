You are an implementation engineer on the MIST-2 ion source control system (EPICS). You have one task, T33: the firmware of "the vacuum Opta", an Arduino Opta Lite (AFX00003) with one relay expansion Opta Ext D1608E (AFX00005), which takes the place of the lab's valve box and also reads the valves' position switches and starts, stops and reads the big turbopump's controller. Another engineer builds the IOC's side at the same time (T34) from the channel map below: that map is a contract, do not change it without saying so at the top of your report.

FIRST LINE OF YOUR FINAL REPORT must be: `MODEL: <the exact model ID you are running as>`.

# Setup
- Your git worktree is `/home/daniel/code/rfq-dip-epics/.claude/worktrees/t33`, on branch `emu/t33-vacuum-opta-fw`, already created from `emulated-iocs`. Work ONLY there: start every command with `cd /home/daniel/code/rfq-dip-epics/.claude/worktrees/t33 && ...` (your shell's directory may reset).
- Commit on that branch only, early and often: small commits with clear messages, each ending with the trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never push, never open a pull request.
- Host: WSL2 Ubuntu 22.04. `sudo` needs a password: install nothing on the host. Docker works without sudo. Sketches compile in the image `mist2-arduino:dev` (`AVR/tools`), Python runs in `mist2-tools:dev`.
- You do not need the emulation (Compose project `mist2emu`); do not start it. Another engineer uses it.
- Long commands exceed your tool's time limit: run them in the background, write output and exit code to files in a scratch directory of your own, look at the files in short steps. Never run `rm` with a shell variable in its path. Leave no container and no process running.
- The owner's name, e-mail address and project name go into no request to an outside service. Do not edit `docs/emulation/STATUS.md`, `CLAUDE.md`, `plan/`, `EPICS/` or `emulation/`.
- The repository is public: no serial numbers or network details of the lab beyond what is already in it.

# The owner's words (2026-12-08, through the lab session)
- "I would like to switch out the existing Arduino-based 8-relay board for the OPTA with the relay extension (AFX00005). That OPTA could also read the valve state."
- "The roughing valve actually has an output signal too. Two microswitches for both positions of the valve. Both switches have an open and closed signal that switches when they are pressed. So closing for signal or opening for signal are both an option."
- "I think Turbo control can go on the valve OPTA, they are even thematically close-ish", and "OK, let's get started on the setup for the Valves and Turbo OPTA+Expansion. I have it set up in a DIN enclosure with the 2.5 A power supply."
- He flashes with the Arduino IDE on a Windows 11 laptop, as he did for the valve box (STATUS.md, answers 46 to 49).

# Read first
1. `AVR/devices/InterlockOpta` (sketch, headers, `tests/`, README): your model for structure, style, tests on a PC, the README's sections. It is libcom1 protocol 2 on the Opta's USB serial port. It has never run on a board (P61), so check what you copy against the core's sources.
2. `AVR/libcom1` (README, `libcom1_com.hpp`, `libcom1_eval.hpp`, tests): channel names are one letter and one digit; the output buffer needs 14 bytes per channel. Find every limit that 37 channels meet (buffers, the length of the query-all reply, of the channel list in the identity) and say what you found.
3. `AVR/devices/SolenoidValveBox` (the box being replaced) and `EPICS/Db/solenoidbox.db`, `EPICS/Db/turbo.db`, `turbo_pump.db` (read `.db` files with `cat`): what the IOC expects of a relay channel and of a contact.
4. `AVR/tools/README.md`, `compile.sh`, `arduino.Dockerfile`: how sketches compile here, with pinned and checked downloads.
5. `docs/emulation/STATUS.md`: the lab session's entries of 2026-12-08 (its terminal table), answers 46 to 49 (how the valve box was flashed), answers 55 to 57 and A48, A49 (the 24 V supply, how an input reads a switch).
6. The expansion's library, `Arduino_Opta_Blueprint` (github.com/arduino-libraries; version 0.2.9 on 2026-12-08 by its `library.properties`): read its SOURCE once it is in the image, not summaries: `OptaController`, `DigitalExpansion`/`DigitalMechExpansion`, the examples for a digital expansion, and what `DigitalExpansion::setDefault(Controller&, device, bit_mask, timeout)` and `DigitalExpansionSetup` (`default_digital_out`, `default_timeouts = 0xFFFF // disable timeout`) do.

# Facts from the maker's data sheets (read by the lead on 2026-12-08; the text extracts are in `/tmp/claude-1000/-home-daniel-code-rfq-dip-epics/2922b8dd-456c-4cea-8389-b7ee279f7457/scratchpad/t33/datasheet/opta.txt` and `afx00005.txt`)
- Opta (all three variants in one data sheet; the Lite differs by having no RS-485, Wi-Fi, Bluetooth): 8 inputs I1 to I8, low at most 4.46 V, high at least 6.6 V; 4 relays, normally open, least switching load 300 mW (12.5 mA at 24 V); an expansion port for up to 5 modules. No sentence names the Lite together with the expansion (assumption A56).
- D1608E: 16 inputs, digital 0 to 24 V (low at most 4 V, high at least 5.9 V, 4.12 mA at 24 V) or analog; 8 electromechanical relays, normally open, 6 A, least switching load 500 mW (21 mA at 24 V); supply 12 to 24 V.
- Not found in them: what the relays of the Opta and of the expansion do at a reset, and what the expansion does when the controller stops talking. The library's source and your reading of it must answer what can be answered; the rest goes into the README as NOT KNOWN with the bench check that shows it.

# The channel map (the contract with T34)
libcom1 protocol 2, identity `VacuumOpta`, on the Opta's USB serial port. Query-all returns the channels in this order:

| Index | Channel | Access | Terminal | Reads |
|---|---|---|---|---|
| 0 to 7 | `s1` .. `s8` | read, set | D1608E relays 1 to 8 | 1 relay on (contact closed), 0 off |
| 8 to 11 | `r1` .. `r4` | read, set | Opta relays 1 to 4 | 1 on, 0 off |
| 12 to 19 | `i1` .. `i8` | read | Opta inputs I1 to I8 | 1 high, 0 low |
| 20 to 27 | `x1` .. `x8` | read | D1608E inputs I1 to I8 | 1 high, 0 low |
| 28 to 35 | `y1` .. `y8` | read | D1608E inputs I9 to I16 | 1 high, 0 low |
| 36 | `e1` | read | none | 1 while exactly one digital expansion with relays is found and answers, else 0 |

- `s1` to `s8` first, so that `solenoidbox.db`, which reads the first eight values, works as with the old box.
- **Plain channels:** the firmware knows nothing of valves or pumps. Which relay is a valve and which input a switch is the IOC's database's business, so that an added valve needs wiring and a database line and no new firmware.
- A set of a relay channel: exactly 1 switches on, any other number off (as the old box and InterlockOpta's spare relays), acknowledged `ok` only when it was carried out. A set of `s1`..`s8` while `e1` is 0, and a set of any read-only channel, is answered with an error and changes nothing (choose the error by libcom1's conventions; say which).
- A relay channel reads what the firmware last commanded and, where the library can read it back from the expansion, what the expansion reports; say which it is.

# Decisions (D)
- D1 **Restart and power-on:** every relay off, on the Opta and on the expansion, before the first command is accepted; the firmware writes the expansion's outputs off itself at start-up and does not rely on the expansion having reset.
- D2 **No communication timeout towards the IOC** as built: the relays keep their state when the IOC stops or the USB cable is pulled, so that an IOC restart does not close the foreline valve or stop the turbopump (the owner has decided nothing else; question 30 c). Build the timeout as one named constant (0 = off, the default), with its code path under test, so that his answer is a one-line change.
- D3 **The expansion without its controller:** if the library's default-and-timeout feature does what its name says, use it so that the expansion releases its eight relays when the Opta stops talking to it (a hang, a pulled plug between the modules). State from the source what it does, its time unit, and the time you chose and why. If it cannot be made sure from the source, leave it off and say so.
- D4 **Watchdog** as in InterlockOpta: a hang restarts the sketch, and a restart releases all relays (D1). The time the expansion's start-up takes must not trip it.
- D5 **The expansion missing, the wrong kind, or lost while running:** `e1` reads 0, `x`, `y` and `s` read 0, sets of `s` are refused. If the library lets you see a lost expansion while running, show it within a few seconds; if it comes back, its relays are off and stay off until set again (never switch a relay on by yourself). Say what the library offers and what you could not do.
- D6 **Inputs** are read as digital, in every pass of the loop, without latch and without hold time (these are position switches and status contacts, not door switches). A value in the query-all is at most one loop pass old; say how long a pass takes with the expansion (its bus) and that the IOC's two polls per second and ten sets in a row do not starve it.
- D7 **Lamps:** STATUS 1 to 4 with relays `r1` to `r4`, as InterlockOpta. Whatever else is cheap and clear for a person at the box (the reset button's lamp green while `e1` is 1, red while 0).
- D8 **Transport:** USB serial now. Keep the line handling apart from the device logic (as InterlockOpta does), so that Ethernet can be added later; do not build Ethernet.
- D9 Nothing of the door interlock, no logic between channels, no sequence.

# Deliver (R)
- R1 `AVR/devices/VacuumOpta/`: the sketch and its headers, the device logic apart from the hardware so that it runs on a PC against a fake of the Opta and of the expansion (as `InterlockOpta/tests`).
- R2 Tests on a PC (`make` in its `tests/`, in a container as InterlockOpta's): the channel map and order, the identity and channel list, every set and read, the refusals of D5 and of read-only channels, D1, D2 with the constant on and off, the expansion found, missing, wrong and lost, a recorded conversation replayed, random and overlong lines. Each property seen failing once by a changed line (name the line and the test).
- R3 The compile in the container: `AVR/tools/compile.sh AVR/devices/VacuumOpta arduino:mbed_opta:opta` passes without a warning of the sketch's own files. The expansion's library goes into `arduino.Dockerfile` pinned by version and checked by checksum, as the cores are; `compile.sh` and its README follow; the other sketches still compile (`InterlockOpta`, `InterlockBox`, `SolenoidValveBox`). Give the sketch's flash and RAM sizes.
- R4 `AVR/devices/VacuumOpta/README.md`, for the owner at the bench:
  - what the box does and does not (D1 to D9), in his words where they exist;
  - **terminals and wiring**: the table of the lab session's proposal (STATUS.md, 2026-12-08: `r1` run turbopump 1, `i1` to `i3` its NORMAL, ACCEL, FAILURE contacts, `s1` to `s4` foreline valve, MFC shutoff valve, vent valve, Faraday cup, `x1`, `x2` the foreline valve's closed and open switches) marked as a PROPOSAL of where to wire what; the supply (both modules need 12 to 24 V; whether they must share it: from the data sheets or NOT KNOWN); how a switch is wired to an input (A48, A49); the relays' least loads above, with the open point that the NT 20's remote input current is not known;
  - **flashing with the Arduino IDE on Windows**: the board package and its version, the expansion's library and its version from the Library Manager, the repository's two libraries and how they get into the IDE (as answers 46 to 49 did it), the sketch folder, the board and port to choose, what a successful upload prints. Say plainly which of these steps you could not try (you have no board and no Windows);
  - **the first check on the bench, with NOTHING wired to the relays**: reading first (identity, channel list, `e1`, the inputs with a wire from + to an input), then each relay by a set with its lamp and click, then the restart and power-off behaviour of D1 and D3 by eye. Each step: the command, what he should see, what to send back. The commands for a serial terminal and for the repository's own tools if one fits (`EPICS/ioc/host` has probes; a read-only one for this box is welcome if small).
- R5 The text for the lead's STATUS.md: done, assumptions, what is NOT KNOWN, questions for the owner.

# Rules
- Do not invent facts. A terminal number, a pin name, an API call, a time: from the core's or the library's source, a data sheet, or marked ASSUMED or NOT KNOWN where it stands.
- Verify yourself: run every command you report and give its exit code and the line that shows the result. Nothing of this can run on the real board: say so; "compiled and tested on a PC" is the most you can claim.
- The first line of the report is the model line. Then: BRANCH (commits), BUILT, THE CHANNEL MAP AS BUILT (any difference to the contract first), VERIFIED (commands, exit codes), ASSUMED, NOT KNOWN, NOT VERIFIED, QUESTIONS FOR THE OWNER, NEEDS THE LEAD.
