# VacuumOpta

Firmware for the vacuum's Opta: an **Arduino Opta Lite (AFX00003)** with one relay expansion
**Opta Ext D1608E (AFX00005)**, in a DIN enclosure with its own 24 V, 2.5 A supply. In your words
(2026-12-08): "I would like to switch out the existing Arduino-based 8-relay board for the OPTA
with the relay extension (AFX00005). That OPTA could also read the valve state", and "I think
Turbo control can go on the valve OPTA, they are even thematically close-ish".

So this one box takes the place of the valve box (`AVR/devices/SolenoidValveBox`, an Arduino Mega
with eight relays), reads the valves' position switches, and starts, stops and reads the big
turbopump's controller (NT 20). The IOC talks to it with libcom1 protocol 2 over the Opta's USB
port, as to the other Optas.

**Status: compiled for the Opta, tested on a PC. It has never run on an Opta or an expansion.**
No board and no Windows computer were available. The first run is on your bench (section
"First check on the bench"); what it must show is written there step by step.

## What the box does

- **Plain channels.** The firmware knows nothing of valves or pumps. Every relay and every input
  is one channel; which relay is a valve and which input a switch is written in the IOC's
  database. An added valve is wiring and a database line, no new firmware.
- **37 channels**, in this order (the `A` reply):

  | Index | Channel | Access | Terminal | Reads |
  |---|---|---|---|---|
  | 0 to 7 | `s1` .. `s8` | read, set | D1608E relays 1 to 8 | 1 relay on (contact closed), 0 off |
  | 8 to 11 | `r1` .. `r4` | read, set | Opta relays 1 to 4 | 1 on, 0 off |
  | 12 to 19 | `i1` .. `i8` | read | Opta inputs I1 to I8 | 1 high, 0 low |
  | 20 to 27 | `x1` .. `x8` | read | D1608E inputs I1 to I8 | 1 high, 0 low |
  | 28 to 35 | `y1` .. `y8` | read | D1608E inputs I9 to I16 | 1 high, 0 low |
  | 36 | `e1` | read | none | 1 while the expansion is in use (below), else 0 |

  `s1` to `s8` come first, so that the valve box's database (`solenoidbox.db`), which reads the
  first eight values, works as with the old box. Identity: `VacuumOpta`.
- **A set** of a relay channel: exactly 1 switches the relay on, any other number off (as the old
  valve box). `S...` is answered `ok` only after it was carried out: for `s1`..`s8` after the
  expansion has acknowledged its new outputs. Refused, with `ERR7` (libcom1: "not writable") for
  `s` as for `S`, and nothing changes:
  - a set of `s1`..`s8` while `e1` is 0;
  - a set of `s1`..`s8` the expansion did not acknowledge (the old state is sent to it again in
    the next pass, and the relays that set was about read 0 until the expansion acknowledges a
    write again: the module may or may not have carried it out);
  - a set of a read-only channel (`i`, `x`, `y`, `e`).
- **What a relay channel reads**: the state the firmware last commanded and the expansion
  acknowledged. The expansion cannot be asked what its outputs are: its protocol has no such
  message (`OptaDigitalProtocol.h` of the library), so this is all that can be read. Whether
  the contact really closed, only a meter or the device on it can tell.
- **The expansion is in use (`e1` = 1)** when the library found exactly one digital expansion,
  it is the kind with electromechanical relays (the library's type "DIGITAL [Mechanical]"), it
  has acknowledged "all relays off" and has answered a read of its inputs. Analog expansions
  (your two AFX00007, later) do not count and do not disturb it. Two digital expansions, a
  solid-state one (D1608S) or a digital one whose kind is not written in its flash: `e1` = 0,
  and the firmware never writes to it.
- **Restart and power-on (D1):** every relay off, on the Opta and on the expansion, before the
  first command is read. The Opta's relay pins are written low first thing in `setup()`; the
  expansion is sent "all off" by the firmware itself once the library has given it its address
  (and also by the library's own start-up messages). After a restart `A` reads all relays 0.
- **No communication timeout towards the IOC (D2), as built:** the relays keep their state when
  the IOC stops or the USB cable is pulled, so that an IOC restart does not close the foreline
  valve or stop the turbopump. Your question 30 c is open; if you want a time after which the box
  releases every relay, it is the constant `IOC_TIMEOUT_MS` in `vacuum_device.hpp` (0 = off),
  a one-line change, and the code behind it is tested.
- **The expansion without its controller (D3):** the expansion has a timeout of its own. Its
  firmware counts the milliseconds since the last message it received from the Opta and, when
  the count reaches the timeout, sets its eight relays to their default state. This firmware
  sends "default: all off, timeout: 2000 ms" (`EXPANSION_TIMEOUT_MS`) to the expansion at every
  start-up of it. So **when the Opta hangs or the plug between the two modules is pulled, the
  expansion releases its relays after 2 s** by itself. While the Opta runs it talks to the
  expansion in every pass of its loop, every few milliseconds. Details and what is not known:
  section "The expansion, from the library's source".
- **Watchdog (D4):** the processor's watchdog restarts the sketch when it hangs for 8 s
  (`WATCHDOG_MS`); a restart releases every relay (D1). It is started after the library's
  start-up of the expansion (about 5.7 s, below), which it must not cut short.
- **The expansion missing, wrong, or lost while running (D5):** `e1` = 0; `s`, `x` and `y` read
  0; sets of `s` are refused. When the Opta has had no answer from the expansion for 1 s
  (`EXPANSION_LOST_MS`, half the expansion's own timeout, so that the Opta always gives the relays
  up before the expansion may drop them by itself), it counts the expansion as lost and every
  relay of it as off, and sends it "all off" in case it still listens. Then it looks for it again
  every second (`EXPANSION_RETRY_MS`). When it comes back, **its relays are off and stay off until
  the IOC sets them again**; the firmware never switches a relay on by itself. When the module
  restarts (power off and on, or a reset), it asks for a new address; the firmware counts that
  as a loss, lets the library give it the address (about 3.7 s, the box does not answer
  meanwhile) and takes it back with all relays off. The Opta's own relays `r1`..`r4` are not
  touched by any of this: the turbopump's run contact stays as it was.
- **Inputs (D6)** are read as digital, in every pass of the loop, without latch and without hold
  time. A value in the `A` reply is at most one pass old, or, after failed reads of the
  expansion, at most 1 s (`EXPANSION_LOST_MS`) old; after that `e1` and `x`, `y` go to 0.
- **Lamps (D7):** STATUS 1 to 4 light with relays `r1` to `r4`. The lamp of the RESET button is
  green while the expansion is in use (`e1` = 1) and red while it is not.
- **Transport (D8):** USB serial. The two functions that read and write a line are the only part
  that knows the USB port (`VacuumOpta.ino`); Ethernet later changes only those.
- **Not in it (D9):** nothing of the door interlock, no logic between channels, no sequence. A
  valve and the turbopump are independent channels; the order of a pump-down is the IOC's and
  the operator's.

The box is not a safety device. It holds no interlock; what has to stop on a fault must be
wired so that it stops without this box.

## Terminals and wiring

### Where to wire what: a PROPOSAL

This is the lab session's proposal of 2026-12-08 (STATUS.md, "the big turbopump's control goes
on the valve Opta"), not a decision, **except one line you confirmed on 2026-12-08: the valve
with the two position switches is the foreline valve, on relay 1 of the D1608E (`s1`)**. It keeps the valve box's order (`s1` to `s4`) and the
turbopump database's meaning of the first relay and inputs. The firmware does not depend on it:
any other wiring is a change of the IOC's database only.

| Module | Terminal | Signal (PROPOSAL) | Channel |
|---|---|---|---|
| Opta | relay 1 | run turbopump 1 (closed = run) | `r1` |
| Opta | relay 2 | run turbopump 2, later | `r2` |
| Opta | relays 3, 4 | free | `r3`, `r4` |
| Opta | I1, I2, I3 | turbopump 1 NORMAL, ACCEL, FAILURE contacts | `i1`, `i2`, `i3` |
| Opta | I4, I5, I6 | turbopump 2, later | `i4` .. `i6` |
| Opta | I7, I8 | free | `i7`, `i8` |
| D1608E | relay 1 | **foreline valve (CONFIRMED by you, 2026-12-08)** | `s1` |
| D1608E | relays 2 to 4 | MFC shutoff valve, vent valve, Faraday cup | `s2` .. `s4` |
| D1608E | relays 5 to 8 | free, for the valves to come | `s5` .. `s8` |
| D1608E | I1, I2 | the foreline valve's two microswitches: closed, open (the valve is confirmed, the terminals are the proposal) | `x1`, `x2` |
| D1608E | I3 to I16 | free, for further position switches | `x3` .. `y8` |
| Opta | USB-C | the computer that runs the IOC | |

That "the roughing valve" with the two switches is the foreline valve on `s1` you confirmed
(2026-12-08, relayed by the lab session; A55, question 30 a). Which contact of each switch is
wired (question 30 b) is still open.

**ASSUMED: the expansion's terminal numbers follow the library's numbering.** The library numbers
the expansion's relays 0 to 7 and its inputs 0 to 15; this firmware takes relay number k as the
terminal "relay k+1" and input k as "I(k+1)". The library's source does not name the terminals.
The first bench check shows it (steps 4 and 6).

### Supply

- Both modules need 12 to 24 V DC on their own supply terminals (Opta data sheet 4.2; D1608E data
  sheet 3.1 and 4.2, terminal 3a "Power Supply Terminals 12...24 VDC"). Power: the Opta up to
  2.2 W at 24 V, the D1608E up to 3 W. Your 24 V, 2.5 A supply has room for both and for the
  valve coils (3 W each, answer 57).
- **NOT KNOWN: whether the two modules must share one supply** (a common minus). Neither data
  sheet says it. With one supply for both, as your DIN box has it, the question does not arise.
- USB alone does not power the relays (answer 55). With the 24 V off and USB in, the Opta
  answers but no relay switches.

### A switch on an input

- Wire each switch with the contact that **closes when the switch is pressed**: one side to the
  supply's `+`, the other to the input. Pressed = high = 1. A broken wire, a switch off its
  terminal or no supply all read 0, which is "not at this end", never a false "at this end"
  (the lab session's recommendation, A55; the IOC can turn any input round with a macro).
- The input reads its voltage against the supply's `-` terminal: ASSUMED (A49), the data sheets
  give the thresholds and name no reference terminal in words.
- Thresholds (data sheets): Opta inputs low at most 4.46 V, high at least 6.6 V (1.12 mA at
  10 V); D1608E inputs low at most 4 V, high at least 5.9 V, 4.12 mA at 24 V, 5.85 kOhm.
- The NT 20's status contacts (NORMAL, ACCEL, FAILURE) on I1 to I3 are wired the same way, the
  supply's `+` through the contact to the input. NOT KNOWN: whether those contacts can carry the
  input's current (about 4 mA at 24 V) reliably (P79).

### What the relays can switch

| Relays | Least load the maker gives | Your loads |
|---|---|---|
| Opta relays 1 to 4 | 300 mW: at 24 V at least 12.5 mA (Opta data sheet 5.9: "300 mW / 5 V / 5 mA") | `r1`: the NT 20's remote (run) input: **its current is NOT KNOWN** (P79, question 30 e). Below 12.5 mA at 24 V the contact may not switch reliably; then a small signal relay goes between |
| D1608E relays 1 to 8 | 500 mW: at 24 V at least 21 mA (D1608E data sheet 3.3: "500 mW (12 V/10 mA)") | the valve coils, 125 mA at 24 V each (answer 57): well above it |

Both kinds are normally open, single pole. D1608E: 6 A per relay, DC1 6 A at 24 V, no
short-circuit protection ("external fuse required", data sheet 3.3). The valve coils are
inductive: whether they have a diode across them is not known (answer 57's open point).

## The expansion, from the library's source

What the firmware relies on, read in the source of Arduino's library
**Arduino_Opta_Blueprint 0.2.9** (the version the Library Manager offered on 2026-12-08; the
source files named in brackets), and what could not be known from it.

- **How the Opta finds it.** `OptaController.begin()` sends a reset message to the expansions,
  waits 2 s, then gives each expansion an address in turn (`Controller::begin()`,
  `Controller::checkForExpansions()`). An expansion without an address pulls the DETECT line low
  (`Module::reset()`); the firmware checks that line in every pass and runs the address
  assignment again when it is low (a module restarted or was plugged in). By the library's
  delays, `begin()` takes about 5.7 s with one expansion (2 s + 2 s + 0.3 s + 1 s plus the
  messages), an assignment in the loop about 3.7 s.
- **The expansion's timeout (D3).** `DigitalExpansion::setDefault(controller, device, mask,
  timeout)` stores a default state and a timeout per expansion position and sends them;
  `DigitalExpansion::startUp()` sends them again after every address assignment, followed by
  the outputs the library last sent (which are "all off" after a restart of the Opta). In the
  expansion's firmware (the same library, `OptaDigital.cpp`): a timer runs at 1000 Hz
  (`timer.begin(..., 1000, ...)`), counts up once per call, the count is set to 0 by every
  message the expansion receives (`parse_rx()`), and when it reaches the timeout the outputs are
  set to the default state (`timer_callback()`, `_resetOutputs()`). The variable is named
  `timer_elapsed_ms`, and `0xFFFF` means "never" (`_timeIsNotForever()`). **The unit is the
  millisecond** by that frequency and that name; the timer class itself (`FspTimer`, in
  Arduino's core for the expansion's processor) is not in the library and was not read.
  After the expansion's own power-on there is no timeout (`OPTA_DIGITAL_WATCHTDOG_TIME_ms`
  = 0xFFFF) until the library sends one; a reset message does not clear it.
- **Time chosen: 2000 ms.** Long against the Opta's normal pause between two messages (one pass
  of the loop, a few milliseconds), short against the watchdog's 8 s, so that the expansion
  releases its relays 2 s after the Opta stops talking. The Opta counts the expansion as lost
  after 1 s without an answer, before the expansion can have dropped anything by itself.
- **No read-back of the outputs.** The protocol has messages to set the outputs, read the
  digital inputs, read analog values and set default and timeout (`OptaDigitalProtocol.h`); none
  reads the outputs. `DigitalExpansion::digitalOutRead()` returns the library's own copy.
- **Two faults of the library, worked around.** `updateDigitalOutputs()` throws away the result
  of its transfer, so the firmware calls the transfer itself and checks the result; and a
  transfer whose answer arrives but does not parse is still reported as success
  (`Expansion::i2c_transaction()` sets `EXECUTE_ERR_PROTOCOL` and then `EXECUTE_OK`), so the
  firmware checks the answer in the controller's receive buffer once more
  (`checkAnsSetReceived()`, `checkAnsGetReceived()`).
- **The library sends the last outputs again after an address assignment.** It keeps the last
  outputs it tried to send (`last_expansion_output`, stored before the transfer in
  `msg_set_di()`) and sends them after every assignment. So when the expansion is lost, the
  firmware writes "all off" before anything else: the library then has "all off" to send, and a
  module that comes back does not switch on what was on before.

NOT KNOWN without the board:

- **Which firmware the expansion runs.** The library contains the expansion's firmware source of
  version 0.1.5 (`OptaDigitalCfg.h`); what is on your module is not known. Everything above about
  the expansion's own behaviour (timeout, default state, relays off at its power-on,
  `OptaDigital::begin()`) is read in that source.
- What the expansion's relays do **at the moment it is reset by a message** of the library: the
  reset (`Module::reset()`) does not touch the outputs; the outputs then stay as they were until
  the library's start-up messages arrive (about 1.3 s later) or the timeout runs out. A comment
  in `OptaDigital::reset()` says the outputs are reset first, but the code does not do it.
- What the Opta's own relays do during the bootloader (an upload), as for InterlockOpta.
- Whether the Opta Lite carries the expansion at all (A56): the data sheet describes the
  expansion port for the family and names the Lite and the expansion together nowhere. `e1` = 1
  at the first power-on answers it.
- **An expansion that pulls DETECT low and never takes an address** (for example a module whose
  supply is off while the plug is in, if its pin then pulls the line low): the library's address
  assignment then loops without end (`Controller::checkForExpansions()`, its first `while`),
  the watchdog restarts the Opta, and the next `begin()` loops again, without the watchdog
  (it is started after `begin()`). The box then does not answer, with every relay off (written
  before `begin()`). Step 8 of the bench check tries it.
- How long a pass of the loop takes on the board. By the bus speed (400 kHz) one read of the
  inputs is a few hundred microseconds of transfer; the library waits up to 50 ms for an answer
  that does not come. Not measured.

The IOC's polls (two `A` per second) and ten sets in a row do not starve the loop: each pass
handles at most one received line and reads the inputs once; a set of `s` adds one transfer to
the expansion. Ten sets take ten passes.

## Flashing with the Arduino IDE on Windows

Your way (2026-12-08): "I cloned the repo and opened the sketch from there in the IDE. Let's do
that. Dev session gets updated, writes the sketch. I flash from my laptop." So: the Arduino IDE 2
on the Windows 11 laptop, and your clone of this repository. **I could try none of these steps
here** (no board, no Windows); the versions are those this repository compiles with in its
container (`AVR/tools/arduino.Dockerfile`), and the menu names those of the IDE 2 and of the
core's `boards.txt`.

1. **Update the clone.** In the clone, on the branch `emulated-iocs`:

       git pull

2. **The repository's two libraries into the IDE.** Copy these two folders of the clone into
   the `libraries` folder of the IDE's sketchbook (its place: File > Preferences > Sketchbook
   location, then the folder `libraries` in it):
   - `AVR\libcom1` (the line protocol), as a folder named `libcom1`;
   - `AVR\libutil` (needed by libcom1), as a folder named `libutil`.

   **Replace** the copies from an earlier flashing (the valve box's, answers 46 to 49): delete
   the old `libcom1` and `libutil` folders in the sketchbook first, then copy. Do not keep an
   old copy beside the new one under another name: the IDE would pick one of the two. Restart
   the IDE afterwards. If it then says "directories symlink loop detected" or
   `libcom1.hpp: No such file or directory`, an old `libcom1` is still there.
3. **The board package and the expansions' library, at the versions of the compile image.**
   - Tools > Board > Boards Manager, search `opta`: **Arduino Mbed OS Opta Boards, version
     4.6.0**.
   - Tools > Manage Libraries (Library Manager), search `Arduino_Opta_Blueprint`:
     **Arduino_Opta_Blueprint, version 0.2.9**. It needs no other library.
   If the IDE offers newer versions, choose these two in its version list: they are the ones
   compiled and tested here.
4. **Open the sketch from the clone and upload.** File > Open, the clone's
   `AVR\devices\VacuumOpta\VacuumOpta.ino`. The header `vacuum_device.hpp` beside it opens as a
   second tab. Tools > Board > Arduino Mbed OS Opta Boards > **Opta** (the same entry for the
   Lite; leave the menus below it at their defaults: Target core "Main Core", Flash split
   "2MB M7", Security setting "None"). Plug in the Opta's USB-C cable, Tools > Port: the port
   the IDE names "Opta". Upload. The compile says "Sketch uses 177104 bytes ... of program
   storage space" (the size here; another build date changes it by a few bytes at most); the
   core uploads with `dfu-util` (its `platform.txt`), whose output ends with the download at
   100 %, and the IDE then says "Done uploading". The exact wording of `dfu-util` on Windows I
   have not seen.

   Opening from the clone works as it is: everything the sketch needs from its own folder is
   in `AVR\devices\VacuumOpta` (`VacuumOpta.ino`, `vacuum_device.hpp`), with no relative path
   out of it; the rest are the three libraries of steps 2 and 3, included by name. The folder
   `tests` and the files `README.md` and `vacuum_opta_probe.py` beside the sketch are not
   compiled by the IDE (it compiles the sketch folder's own sources and a `src` folder only;
   the compile here ran on this very folder with them in it).
5. **Is the right program running?** Tools > Serial Monitor, line ending **Newline**, baud rate
   **115200** (the USB port ignores it; never 1200, which restarts the Opta into its
   bootloader). Type

       I

   and press Enter. The reply must be exactly this line, with `Dec  8 2026` replaced by the day
   you compiled (the IDE's `__DATE__`: month, day padded to two places with a space, year):

       oID=VacuumOpta;FW=Dec  8 2026;PROTO=2;CH=s1,s2,s3,s4,s5,s6,s7,s8,r1,r2,r3,r4,i1,i2,i3,i4,i5,i6,i7,i8,x1,x2,x3,x4,x5,x6,x7,x8,y1,y2,y3,y4,y5,y6,y7,y8,e1

   Close the serial monitor afterwards: the IOC and the monitor cannot have the port at once.

During the upload the sketch stops: count on every relay being off from that moment until the
new sketch has started and the IOC sets them again; the expansion releases its relays 2 s after
the Opta stopped talking to it. The watchdog and an upload: as InterlockOpta's README describes
it (not known whether it survives into the bootloader; if an upload fails, unplug USB and 24 V,
plug USB in again, retry).

## First check on the bench

**With NOTHING wired to the relays.** The Opta and the D1608E on the DIN rail, joined by their
plug, the 24 V supply on both, USB to a computer. No IOC on the port (only one program may open
it). Serial monitor of the IDE (or any serial terminal): line ending **Newline**, any baud rate
**except 1200** (1200 restarts the Opta into its bootloader).

The repository's read-only probe does steps 1 to 3 and 5 in one go and changes nothing:

    python3 AVR/devices/VacuumOpta/vacuum_opta_probe.py /dev/ttyACM0      (Linux)
    python AVR\devices\VacuumOpta\vacuum_opta_probe.py COM5               (Windows, needs pyserial)

It sends only `I`, `A` and `ge1` and prints every channel by name. Send its output back.

"Send back" here and in the table means: to the development session, through the lab session
or pasted into it. Lines with a serial number or an address of the lab stay out of the
repository.

| Step | Do | Send / type | Must come back, must be seen | Send back |
|---|---|---|---|---|
| 1 | Power on (24 V, then USB). Wait 6 s | | RESET lamp green after about 6 s (red until then). STATUS 1 to 4 dark. No relay clicks | the colour of the RESET lamp, and the lamps on the D1608E |
| 2 | | `I` | `oID=VacuumOpta;FW=<build date>;PROTO=2;CH=s1,...,e1` (37 names) | the line |
| 3 | | `A` | 37 values, all 0 except the last, `e1` = 1 | the line. If `e1` is 0: steps 1 and 2 only, and the lamps |
| 4 | a wire from the supply's `+` to the Opta's I1, then to I2 ... I8, one at a time | `A` each time | the 1 moves along places 13 to 20 (`i1`..`i8`) | which place showed 1 for which terminal |
| 5 | the same wire on the D1608E's I1, then I2, ... I16 | `A` each time | the 1 moves along places 21 to 36 (`x1`..`y8`) | which place for which terminal; this checks the ASSUMED numbering |
| 6 | | `Ss11`, then `Ss10`; the same for `Ss2` .. `Ss8` | `ok` each time; the D1608E's relay k clicks on and off (and its lamp, if it has one per relay). `gs1` gives `o1` while on | which terminal pair clicked (a meter across it: closed while on) for each `s` |
| 7 | | `Sr11`, `Sr10`; the same for `r2` .. `r4` | `ok`; the Opta's relay clicks, STATUS lamp k on, then off | as step 6 |
| 8 | **D1, restart:** `Ss11`, `Ss21`, `Sr11`, then press the Opta's RESET button once | `A` after the RESET lamp is green again | all relays click off at the reset or within 2 s; after it `A` reads all relays 0 | what you heard and saw, and the time to green |
| 9 | **D3, the plug:** `Ss11`, `Ss21`, then pull the plug between the two modules (24 V stays on both) | `A` after 2 s | the D1608E's relays 1 and 2 click off about 2 s after the plug was pulled (its own timeout); `A` shows `e1` = 0 and `s1`, `s2` = 0; the RESET lamp red | the time until the click, and the `A` line |
| 10 | plug it back in | `A` after 2 s | `e1` = 1, all `s` 0, no relay clicks on; the RESET lamp green | the `A` line |
| 11 | **D5, the module's power:** `Ss11`, then take the 24 V off the D1608E only (if it has its own wire) for 2 s and back | `A` after 6 s | the relay off; `e1` back to 1 after a few seconds with all `s` 0. If the box stops answering altogether: the case of "an expansion that pulls DETECT low" above; send that back | what came back, and how long the box did not answer |
| 12 | **power-off:** `Ss11`, `Sr11`, then the 24 V off and on (USB stays) | `A` after 6 s | everything off, `e1` = 1 | the `A` line |

Wrong answers to look out for: `ERR7` to `Ss11` means the expansion is not in use (`e1` = 0);
`ERR4` a channel name typed wrong; `ERR0` an unknown command or a line too long.

## Constants

| Constant | File | Value | Meaning |
|---|---|---|---|
| `IOC_TIMEOUT_MS` | `vacuum_device.hpp` | 0 | D2: no valid command for this long switches every relay off; 0 = never (as built) |
| `EXPANSION_TIMEOUT_MS` | `vacuum_device.hpp` | 2000 | D3: sent to the expansion: it releases its relays when the Opta has been silent this long |
| `EXPANSION_LOST_MS` | `vacuum_device.hpp` | 1000 | D5: no answer from the expansion for this long counts it as lost (half the above) |
| `EXPANSION_RETRY_MS` | `vacuum_device.hpp` | 1000 | D5: how often a lost or missing expansion is looked for |
| `WATCHDOG_MS` | `VacuumOpta.ino` | 8000 | D4: watchdog time, 0 = none; limited to `Watchdog::get_max_timeout()` |
| `IDENTITY` | `vacuum_device.hpp` | `VacuumOpta` | reported by `I`; the firmware version is `__DATE__` |
| `OUT_BUFFER`, `IN_BUFFER` | `vacuum_device.hpp` | 537, 128 | libcom1's output buffer (the least for 37 channels with streaming) and the longest line |

### libcom1 and 37 channels

Limits I looked for in `AVR/libcom1`, and what 37 channels meet:

- **Channel names:** one letter and one digit (`libcom1_com.hpp`, `i16u_iden()`), so at most 9
  channels per letter; here 8 `s`, 4 `r`, 8 `i`, 8 `x`, 8 `y`, 1 `e`. The expansion's 16 inputs
  need two letters for that reason (`x`, `y`).
- **Output buffer:** `SerialDevice` refuses to compile with less than `min_out_buffer_size(37)` =
  37 x 14 + 2 = **520** bytes; streaming (`P`) needs `min_stream_buffer_size(37)` = **537**.
  `OUT_BUFFER` is 537. With values of 0 and 1 the real `A` reply is 74 characters.
- **Identity reply:** `oID=VacuumOpta;FW=Dec  8 2026;PROTO=2;CH=s1,...,e1` is **151**
  characters (seen in the tests), in the output buffer and within the IOC's 255 characters for
  the channel list (`EPICS/Db/libcom1.proto`, `com1_channels`: 3 bytes per channel cover 85).
- **Input line:** 127 characters (`LineBuffer<128>`); the longest command here is a set with a
  float as the IOC sends it, `Ss11.000000`.
- **Channel lookup and the compile-time checks** (`ChannelMap::at()`, `check_unique`) are
  recursive over the channels; they compile for 37 on the Opta's compiler and on the PC's.

## The code

- `vacuum_device.hpp`: the channels, the expansion's state (found, lost, back), the refusals, the
  timeout towards the IOC. No pins, no `millis()`, no library: it talks to the hardware through
  the interface `Board`.
- `VacuumOpta.ino`: `Board` for the Opta (pins from `variants/OPTA/pins_arduino.h` of the core
  4.6.0: `I1`..`I8`, `RELAY1`..`RELAY4`, `LED_RELAY1`..`LED_RELAY4`, `LEDG`, `LEDR`) and for the
  expansion (the library's `OptaController`, `DigitalExpansion`), the USB transport, the
  watchdog.
- `tests/`: `make` runs the tests on a PC against a fake Opta and a fake expansion that behaves
  as the library's source describes (`tests/box.hpp`), and replays `tests/conversation.txt`.
- `vacuum_opta_probe.py`: the read-only probe of the bench check.

Compile without the IDE (Docker): `AVR/tools/compile.sh AVR/devices/VacuumOpta arduino:mbed_opta:opta`.
Tests (Docker): from the repository's root,
`docker run --rm -u "$(id -u):$(id -g)" -v "$PWD:/repo" -w /repo/AVR/devices/VacuumOpta/tests mist2-tools:dev make`.

## Verified here / not verified

| Verified here (PC and container) | Not verified |
|---|---|
| Compiles for the Opta (core 4.6.0, arduino-cli 1.5.1, Arduino_Opta_Blueprint 0.2.9) with `-Wall -Wextra`, no warning at all: 177104 bytes of flash, 65720 bytes of RAM | anything on an Opta or an expansion: none was available |
| The channel map, its order, the identity; every set and read; the refusals; D1, D2 with the timeout off and on; the expansion found, missing, of the wrong kind, lost, back and restarted; unacknowledged writes; 30 000 random and overlong lines; 200 000 passes of random faults with the read-back checked after each (`make`, part a) | that the expansion's firmware behaves as the library's source of it (version 0.1.5) |
| A conversation as the IOC holds it, with the faults in between (`make`, part b) | the terminal numbering of the expansion (ASSUMED) |
| Each property of the tests fails when the line that makes it is changed (24 changes, task T33's report) | how long a pass of the loop takes; that the address assignment ends with a module whose supply is off |
| | the probe against the board (it was run against a fake device only) |

## Open questions

- Question 30 of STATUS.md: b (which contact of each switch; a is answered: the foreline
  valve, `s1`), c (a timeout towards the IOC?), d (USB cable length), e (the NT 20's remote input
  current).
- Is the D1608E fed from the same 24 V supply as the Opta in your DIN box?
- Should the expansion's firmware be brought to the library's version (the library has an
  example `updateExpansionFw` for it)? Not needed for this sketch as far as I know; it would be
  a flash of the expansion, your step.
