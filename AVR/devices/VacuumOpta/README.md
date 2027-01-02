# VacuumOpta

Firmware for the vacuum's Opta: an **Arduino Opta Lite (AFX00003)** with one relay expansion
**Opta Ext D1608E (AFX00005)**, in a DIN enclosure with its own 24 V, 2.5 A supply. In your words
(2026-12-08): "I would like to switch out the existing Arduino-based 8-relay board for the OPTA
with the relay extension (AFX00005). That OPTA could also read the valve state", and "I think
Turbo control can go on the valve OPTA, they are even thematically close-ish".

So this one box takes the place of the valve box (`AVR/devices/SolenoidValveBox`, an Arduino Mega
with eight relays), reads the valves' position switches, and starts, stops and reads the big
turbopump's controller (NT 20). The IOC talks to it with libcom1 protocol 2 over the Opta's USB
port, as to the other Optas, or over Ethernet (TCP) with the same lines: section "Ethernet".

**Status: compiled for the Opta (with and without Ethernet), tested on a PC. The USB build
runs on the board since 2026-12-08 (you flashed it): RESET lamp and the expansion's power lamp
green, the identity and the first `A` as steps 2 and 3 of the bench check say, `e1` = 1, so the
Opta Lite finds the expansion. The same day, by your word, the bench check below came as
expected for seven input terminals (the Opta's I1 and I8, the expansion's I1, I2, I8, I9,
I16), all twelve relays, a restart by the RESET button and a power cycle. Later that day you
flashed the build with Ethernet: its identity over USB ends in ` tcp`, and from the lab computer
it answered a ping and the probe's reading over TCP as expected (steps 1 to 3 of the bench test
of Ethernet). Not yet checked on the board: the other input terminals, the plug pulled under
power (steps 9 to 11, held back: no statement of the maker that it may be pulled under power),
and steps 4 to 13 of the bench test of Ethernet (a set over TCP, two clients, a pulled cable,
a restart with a client connected).**
What follows was written before that first run:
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
  This holds for the interlock's input I8 as well (task T37): the firmware has no hold time, so
  an opening of IBA's contact shorter than one poll of the IOC (0.5 s) can go unseen by the IOC
  (the interlock sketch InterlockOpta reported a low for at least 1 s; this one does not).
- **Lamps (D7):** STATUS 1 to 4 light with relays `r1` to `r4`. The lamp of the RESET button is
  green while the expansion is in use (`e1` = 1) and red while it is not.
- **Transport (D8):** USB serial. The two functions that read and write a line are the only part
  that knows the USB port (`VacuumOpta.ino`). With `network_local.h` beside the sketch, also a
  TCP server at the same time (task T35, section "Ethernet").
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
| Opta | I7 | free | `i7` |
| Opta | I8 | **the interlock contact of IBA's interlock system: closed while good, fed from this Opta's supply plus, high = good (DECIDED by you, 2026-12-09, "Yes, I8"; IBA's contact is not wired). Since 2026-12-09, 11:34 I8 is bridged to the supply plus by a wire (yours, to mimic a closed interlock, with the outputs of the HV supplies not cabled): while it is there, `interlock_open` says nothing about IBA's system; the wire has to give way to IBA's contact before an output of a supply is cabled.** The IOC reads it with `interlock_input.db` (task T37) | `i8` |
| D1608E | relay 1 | **foreline valve (CONFIRMED by you, 2026-12-08)** | `s1` |
| D1608E | relays 2, 3 | MFC shutoff valve, vent valve (not wired) | `s2`, `s3` |
| D1608E | relay 4 | **the Faraday cup's valve (wired; seen on 2026-12-09: switched through the IOC, the cup moved, by your word). Relay off = cup in, relay on = cup out, as you plumbed it: a restart of this board, which releases every relay, drives the cup in** | `s4` |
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
   100 %, and the IDE then says "Done uploading". Seen on the first flash (owner, 2026-12-08),
   the last lines on Windows: "File downloaded successfully", "Warning: Invalid DFU suffix
   signature", "A valid DFU suffix will be required in a future dfu-util release",
   "Transitioning to dfuMANIFEST state". The warning is the upload tool's, about the file's
   format; the upload was good (the board then answered `I` and `A` as steps 2 and 3 below
   say).

   Opening from the clone works as it is: everything the sketch needs from its own folder is
   in `AVR\devices\VacuumOpta` (`VacuumOpta.ino`, `vacuum_device.hpp`, `net_lines.hpp`, and
   `network_local.h` if you made one for Ethernet), with no relative path out of it; the rest are the three libraries of steps 2 and 3, included by name. The folder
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

## Ethernet

Your word (2026-12-08): "Ethernet in prod with USB to bring up." The same sketch has a TCP
server beside USB. **It is on the board since 2026-12-08** (step 1 of the bench test below: the
identity over USB ends in ` tcp`), and steps 2 and 3 were seen the same evening from the lab
computer: 5 of 5 pings, and the probe over TCP with exit code 0, `build: USB and TCP`, 37
values, `e1` = 1, answers in 0.111 s (`I`) and 0.002 s (`A`, `ge1`). What it still must show
is the rest of the bench test, steps 4 to 13.

### Two builds from one sketch

| | Without `network_local.h` | With `network_local.h` beside `VacuumOpta.ino` |
|---|---|---|
| Transports | USB only | USB and TCP, both at the same time |
| Network code | none at all (the sketch includes no network library) | fixed address, a TCP server on port 5025 |
| Identity (`I`) | `oID=VacuumOpta;FW=Dec  8 2026;PROTO=2;CH=s1,...,e1` | `oID=VacuumOpta;FW=Dec  8 2026 tcp;PROTO=2;CH=s1,...,e1` |
| Flash, RAM (compiled here) | 177104, 65720 bytes (T33's firmware, byte for byte the same size) | 241464, 68832 bytes |

Which build runs is seen from outside by the `FW` field of the identity: it ends in ` tcp` in
the build with the TCP server. The format of the identity line and the channel list are the
same in both (the IOC parses them). The probe prints `build: USB only` or `build: USB and TCP`.

### The address file

The Opta's address is not in the repository: the repository is public, and the lab's addresses
stay out of it. It goes into a file of your clone that git ignores (`.gitignore`):

1. In the clone, copy `AVR\devices\VacuumOpta\network_local.h.example` to
   `AVR\devices\VacuumOpta\network_local.h` (same folder; Windows: `copy network_local.h.example
   network_local.h`).
2. Edit the copy: `VACUUM_OPTA_ADDRESS` (the Opta's address, four numbers with commas),
   `VACUUM_OPTA_MASK`; `VACUUM_OPTA_GATEWAY` only if the network has one the Opta needs (not
   when the IOC's computer is on the same network); `VACUUM_OPTA_PORT` only if not 5025.
   No DHCP; the MAC address is the board's own.
3. `git status` must not list `network_local.h` (it is ignored). Do not commit it, and do not
   paste it into a request to an outside service.

Flashing: as in "Flashing with the Arduino IDE on Windows"; the IDE compiles `network_local.h`
along with the sketch because it is in the sketch's folder. The compile then says about
241 kB ("Sketch uses 241464 bytes" here). Step 5 there must then show `FW=<date> tcp`. To go
back to USB only: delete (or rename) `network_local.h` and flash again.

The sketch includes `Ethernet.h`, and it must be the core's own library (in the core's folder,
`...\packages\arduino\hardware\mbed_opta\4.6.0\libraries\Ethernet`; its properties name
`mbed_opta`). A laptop's IDE can also have the general Arduino library called "Ethernet" (for
other boards). If the compile prints "Multiple libraries were found for "Ethernet.h"", its
"Used:" line must name the core's folder. By the IDE's rule as I know it, a library that names
the board's architecture is taken before a general one; NOT TRIED on Windows (the container
here has only the core's). A size far from 241 kB, or a compile error in a file that is not of
this repository, points to the wrong library: send the output.

### What the TCP side does

- **Same protocol, same lines as on USB.** A line ends with LF; a CR before it is ignored (the
  same line buffer as on USB). Over TCP a reply ends with LF only (USB: CR LF, as before), and a
  reply and its LF go out in one write. Every line is answered on the transport and the client
  it came from. A stream (`P<ms>`) goes to the transport and client that sent the `P`.
- **USB and TCP at the same time.** USB stays as it is: the serial monitor and the probe work on
  USB while the IOC is connected over TCP. A valid command on either counts for the timeout
  towards the IOC (`IOC_TIMEOUT_MS`, 0 = off as built). One line per pass, the sources in turn.
- **Two TCP clients at a time** (the IOC and one probe). A new connection while both places are
  taken replaces the client that has been silent longest. The IOC asks twice a second, so when
  the IOC restarts and connects again, its old dead connection is the one replaced. A third
  client while two are asking pushes one of them out (the one that asked least recently).
  Two and not more because the network stack has four sockets: the listening one, two clients,
  and a new connection while it replaces one.
- **A reply that cannot be written** (the client stopped reading and the Opta's send buffer is
  full) is dropped, and that client is closed.
- **No relay changes because of the network.** A lost link, a pulled cable, a closed or vanished
  client, a dropped reply: the relays stay as they are (D2 of the firmware: the relays keep their
  state when the IOC is gone; `IOC_TIMEOUT_MS` is 0).
- **No password.** The protocol has none. Whoever can reach port 5025 of the Opta can switch its
  relays, the foreline valve and the turbopump among them, so the Opta belongs on a private
  network that only the control system's computers reach.
- **Starting without a cable** is fine: the Opta starts, USB works, and the TCP server opens as
  soon as the link is up with the address, without a restart.

What the core's network library (arduino:mbed_opta 4.6.0, `libraries/SocketWrapper`) does that
matters here:

- A client that closes its end is not noticed by the library: on a read of 0 bytes the
  connection's reader thread goes back to waiting and keeps the connection "connected"
  (`MbedClient.cpp:36-39`, `:46`; only an error ends it, `:33-34`, `:48-49`). So a closed client
  keeps its place until a new connection replaces it (it is then the silent one) or a reply to
  it fails. With two places, the third connection always gets in.
- Each connection has a reader thread of the library (`MbedClient.cpp:74-75`). After its first
  wake-up (at most 100 ms, `:21`) it polls its socket in a loop with `yield()` instead of going
  back to sleep: on "would block" the do-while repeats (`:22-46`). This
  costs time of the loop; the bench test measures the answer times over USB while TCP clients
  come and go.
- The network stack has 4 sockets (`MBED_CONF_LWIP_SOCKET_MAX`, `variants/OPTA/mbed_config.h`
  line 230): the listening one, two clients and one new connection while it replaces a client.
  The sketch checks this at compile time.

### What may wait in the loop, and how long (E3 of T35)

No call of the network side may keep a pass of the loop long: the expansion counts as lost after
1 s without an answer (`EXPANSION_LOST_MS`), the watchdog fires after 8 s. Each call, with the
line of the core's source (core 4.6.0) it relies on:

| Call | When | Why it does not wait | Bound |
|---|---|---|---|
| `Ethernet.begin(..., timeout 0)` | `setup()`, all relays off, before the watchdog | the loop that waits for the link is not entered with timeout 0 (`Ethernet.cpp:20-22`); the interface connects non-blocking (`Ethernet.cpp:17-18`; `NetworkInterface.h:216-222`: "In asynchronous mode this starts the connection sequence and returns immediately") | NOT KNOWN in the precompiled part; in `setup()` only |
| `Ethernet.linkStatus()` | each pass until the server is open | reads the interface's state (`Ethernet.cpp:72-77`) | NOT KNOWN (precompiled), a state read |
| `server.begin()` | once, when the link is up | opens, binds, listens, sets non-blocking (`MbedServer.cpp:13-24`) | NOT KNOWN (precompiled network stack) |
| `server.accept()` | each pass with a free place, at most once | the listening socket is non-blocking (`MbedServer.cpp:23`); accept then returns `NSAPI_ERROR_WOULD_BLOCK` (`TCPSocket.h:202-207`); a new connection starts a reader thread (`MbedClient.cpp:62-80`) | NOT KNOWN (precompiled), no wait by the documentation |
| `client.connected()` | each pass, per client | `MbedClient.cpp:292-294`, `:12-14`: a flag and the interface's state | as `linkStatus()` |
| `client.read()` | at most 256 bytes per client per pass (`READ_LIMIT`) | from the library's ring buffer, under a mutex the reader thread holds only around a non-blocking `recv` (`MbedClient.cpp:215-227`, `:24-44`) | the mutex: NOT KNOWN |
| `client.write()` | at most 2 per pass (a reply, a stream frame) | the sketch sets the client's timeout to 0, so `write()` calls `set_timeout(0)` (`MbedClient.cpp:204`), which is `set_blocking(false)` (`Socket.h:237-241`); a non-blocking `send` writes what fits and returns (`TCPSocket.h:70-72`) | NOT KNOWN (precompiled), no wait by the documentation |
| `client.stop()` | at most one per pass | closes the socket non-blocking (`MbedClient.cpp:267-268`), then waits for the reader thread to end (`:275-276`); that thread sees the socket gone at its next lock (`:24`, `:29-30`), at the latest after its wait of 100 ms (`:21`; `EventFlags.h:130`: the time is in ms) | about 100 ms plus `close()`, which is NOT KNOWN (precompiled) |

So one pass waits at most for one `stop()` (about 100 ms), one `accept()`, 3 x 256 byte reads
and two writes: far below 1 s, if the precompiled network stack does what its headers say.
That part cannot be read here; the bench test measures it (steps 6 to 10: the answer times
over USB and `e1`, which falls to 0 if a pass ever stood still for 1 s).

### Bench test of Ethernet

**With NOTHING wired to the relays, and USB still plugged in.** The firmware with
`network_local.h` flashed; the Opta's Ethernet port on the network of the lab computer. Below,
`OPTA` stands for the Opta's address (from `network_local.h`): when you send output back,
**write `OPTA` in place of the address**, as here.

Tools: the probe (`AVR/devices/VacuumOpta/vacuum_opta_probe.py`, Python 3, read-only),
`ping`, and `nc` (netcat) for the two sets of step 4. Each probe below runs in its own terminal.
`... --stay 120` keeps a probe connected for 120 s, asking `ge1` twice a second as the IOC does
and printing each answer with its time.

| Step | Do | Must be seen | Send back |
|---|---|---|---|
| 1 | Serial monitor on USB: `I` | `FW=<date> tcp` | the line |
| 2 | `ping -c 5 OPTA` | 5 answers, 0 % loss | the last two lines |
| 3 | `python3 vacuum_opta_probe.py OPTA:5025` | exit 0, `build: USB and TCP`, 37 values with `e1` = 1, each answer well under 1 s | the output |
| 4 | Serial monitor: `Ss11`, `Sr11` (relays on, nothing wired). Then `nc OPTA 5025`, type `Ss21` and Enter, then `gs1` and Enter, then Ctrl+C | `ok` for each set, the relays click; `gs1` over TCP gives `o1` | what clicked, the `nc` lines |
| 5 | Close the serial monitor. Start the USB watch: `python3 vacuum_opta_probe.py /dev/ttyACM0 --stay 600` (its port; it stays on for steps 6 to 10) | `ge1 -> o1` twice a second, each in a few ms | nothing yet |
| 6 | **Cable pulled for 10 s (P82):** `python3 vacuum_opta_probe.py OPTA:5025 --stay 60`, then pull the Opta's Ethernet cable for 10 s, then put it back | no relay clicks, the STATUS lamp of relay 1 stays on; the USB watch shows `o1` without a gap (`e1` stays 1) and its times stay as before; the TCP probe gets no answers while the cable is out (`None`); after it, it either answers again or stays without answers (if the library reported the link down, the Opta closed that connection: which of the two is NOT KNOWN, both are right) | the USB watch's lines during the 10 s, the TCP probe's output |
| 7 | **Cable back:** 5 s after the cable is back, `python3 vacuum_opta_probe.py OPTA:5025` | exit 0; `A` shows `s1`, `s2`, `r1` = 1 (still on) and `e1` = 1 | the output, and how long after the cable it first answered |
| 8 | **A client closed and opened again:** run the probe 5 times in a row (`python3 vacuum_opta_probe.py OPTA:5025`) | exit 0 each time | the exit codes and the answer times |
| 9 | **Two clients, then a third:** two probes with `--stay 120` (A, then B), then 10 s later a third probe once (C) | A and B both answer until C comes; C answers (exit 0); from then on exactly one of A and B gets `None` (it was replaced), the other goes on | the three outputs |
| 10 | **A killed client:** one probe with `--stay 120`, kill it (`kill -9 <its PID>`, or close its terminal), then run two probes once, one after the other | both exit 0 | the outputs |
| 11 | Stop the USB watch (Ctrl+C) | it says `result: as expected`: every `ge1` during steps 6 to 10 was answered | its last 20 lines, and the longest answer time it printed |
| 12 | **The Opta restarts with a client connected** (relays click off: D1, nothing wired): a probe with `--stay 60`, press the Opta's RESET once | the probe gets `None` from the reset on; 10 s later a new probe answers (exit 0), all relays 0 | both outputs, the time until the new probe answered |
| 13 | **Start without a cable:** Ethernet cable out, 24 V off and on, wait 10 s; USB `I` answers. Plug the cable in, wait 10 s, then the probe over TCP | exit 0 without another restart | the output, and how long after plugging it answered |

Step 12 is also what the IOC sees when the Opta restarts: its connection is gone, it must
connect again (section "For the IOC" below). The relays then are all off (D1), as after every
restart.

### For the IOC

The board's asyn port in the rack IOC is `VACOPTA` (task T34). Since 2026-12-08
`EPICS/ioc/iocBoot/iocRack/ports.real.cmd` opens it over Ethernet with the two lines below (you
asked to test Ethernet right away and had no USB-A to USB-C cable for the rack server); the USB
serial lines stay in the port file as comments, with a sentence on how to change over. The
board's host name `opta-0` (you numbered this board OPTA-0 on 2026-12-08) stands in place of
its address; the address is written in `docs/emulation/LAB-SETUP.md`, not here. **The rack IOC reads
the board through these lines since 2026-12-08** (identity, firmware, channel order, expansion,
read-backs; one free relay, `s5`, switched on and off through it). Task T36 measures, against the simulator, what the paragraph
below says from asyn's source:

    drvAsynIPPortConfigure("VACOPTA","opta-0:5025")
    asynSetOption("VACOPTA",0,"disconnectOnReadTimeout","Y")

What asyn does when the Opta restarts (asyn 4-46 as in the IOC image, `drvAsynIPPort.c`,
`asynManager.c`): the IOC's next read gets the connection reset or closed, asyn closes the
socket (`drvAsynIPPort.c:851-875`) and, with auto-connect on (the default: the fourth argument
of `drvAsynIPPortConfigure`, `noAutoConnect`, is 0), tries to connect again after 0.01 s
(`asynManager.c:2182-2184`). While the Opta is still starting (about 6 s) that attempt fails,
and asyn then tries again every 20 s (`asynManager.c:48`, `:3299-3314`): count on up to about
26 s without readings after a restart of the Opta. `disconnectOnReadTimeout` = `Y`
(`drvAsynIPPort.c:853`, `:978-983`) makes a read timeout close the connection too, so that a
connection the Opta no longer knows (a restart, a long cable pull) is given up at the first
missed answer instead of being kept. The new connection takes a free place on the Opta or
replaces the dead one (silent longest). Nothing on the Opta needs the old connection.

Seen on the board on 2026-12-08, one run (RESET pressed with the rack IOC connected, every
relay off): the IOC's readings were INVALID for 21.0 s and came back by themselves, which fits
the 20 s between asyn's attempts. Not seen: a restart with a relay on, a pulled cable, a power
cut.

Seen against the simulator on 2026-12-08 (the device case `emulation/devtest/vacuum_opta` with
the option switched on in a copy, 13 tests passed): one connection through 46 s of polling
twice a second; after an answer that did not come, asyn closed the connection and had a new one
10 ms later (twice). StreamDevice reads with timeout 0 before each write to drop old input;
asyn 4-46 does not take that for a timeout (`drvAsynIPPort.c:853`: only with
`pasynUser->timeout > 0`), so the option does not close the connection at every write. Not
seen: any of this with the board.

## Constants

| Constant | File | Value | Meaning |
|---|---|---|---|
| `IOC_TIMEOUT_MS` | `vacuum_device.hpp` | 0 | D2: no valid command for this long switches every relay off; 0 = never (as built) |
| `EXPANSION_TIMEOUT_MS` | `vacuum_device.hpp` | 2000 | D3: sent to the expansion: it releases its relays when the Opta has been silent this long |
| `EXPANSION_LOST_MS` | `vacuum_device.hpp` | 1000 | D5: no answer from the expansion for this long counts it as lost (half the above) |
| `EXPANSION_RETRY_MS` | `vacuum_device.hpp` | 1000 | D5: how often a lost or missing expansion is looked for |
| `WATCHDOG_MS` | `VacuumOpta.ino` | 8000 | D4: watchdog time, 0 = none; limited to `Watchdog::get_max_timeout()` |
| `IDENTITY` | `vacuum_device.hpp` | `VacuumOpta` | reported by `I`; the firmware version is `__DATE__` (with ` tcp` after it in the build with Ethernet) |
| `TCP_CLIENTS` | `net_lines.hpp` | 2 | TCP clients at a time; a new one replaces the one silent longest |
| `READ_LIMIT` | `net_lines.hpp` | 256 | bytes read from one source in one pass at most |
| `VACUUM_OPTA_ADDRESS`, `_MASK`, `_GATEWAY`, `_PORT` | `network_local.h` (not in the repository) | port 5025 | the Opta's network settings; without the file no network code |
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
- `net_lines.hpp`: the lines when there is more than one transport (USB and TCP clients):
  which source a line came from, where its reply goes, the client places, dropped replies. No
  Arduino types; the sketch gives it the bytes through the interface `Wire`.
- `network_local.h.example`: the network settings to copy to `network_local.h` (section
  "Ethernet").
- `tests/`: `make` runs the tests on a PC against a fake Opta and a fake expansion that behaves
  as the library's source describes (`tests/box.hpp`), the lines of `net_lines.hpp` against a
  fake network (`tests/wire.hpp`, `tests/test_lines.cpp`), and replays `tests/conversation.txt`
  over the T33 transport, over USB and over a TCP client.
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
| T35, Ethernet: compiles without `network_local.h` (177104 / 65720 bytes, the same as T33's) and with it (241464 / 68832 bytes), no warning of the sketch's own files (the remaining warnings are in the core's `SocketWrapper` library) | anything of the TCP side on an Opta: the bench test of section "Ethernet" |
| T35: `net_lines.hpp` against a fake network: replies to their source, one write with LF, CR ignored, lines split and interleaved byte by byte over USB and two clients, turns, places and replacement, failed writes, clients gone, link lost (relays and `e1` unchanged for 10 s), the bound of every pass, streams; 60 000 passes of random input on USB and up to five connections, compared pass by pass with T33's transport; the conversation over T33's transport, over USB and over TCP (`make`) | how long the precompiled network calls take (`close()`, `send()`, `accept()`), and whether a closed socket's slot is freed |
| T35: each property of these tests fails when the line that makes it is changed (task T35's report) | the reader threads' cost in loop time (they poll instead of sleeping) |

## Open questions

- Question 30 of STATUS.md: b (which contact of each switch; a is answered: the foreline
  valve, `s1`), c (a timeout towards the IOC?), d (USB cable length), e (the NT 20's remote input
  current).
- Is the D1608E fed from the same 24 V supply as the Opta in your DIN box?
- Should the expansion's firmware be brought to the library's version (the library has an
  example `updateExpansionFw` for it)? Not needed for this sketch as far as I know; it would be
  a flash of the expansion, your step.
