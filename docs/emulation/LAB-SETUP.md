# MIST-2: first installation on the real computers

Written on 2026-11-24 for the first day with hardware. **Nothing here was run on hardware.**
What was run: the build script (step 2) in fresh containers of Ubuntu 20.04, 22.04, 24.04 and
26.04, and of 32-bit Ubuntu 16.04 and 18.04, and both IOCs started there in `real` mode with
no device connected. Everything else rests on
the emulation. Open assumptions (A..) and points (P..) are in [STATUS.md](STATUS.md).

## 1. Before you start

The plan of 2026-11-24 (yours): nothing runs in the lab, the rack computer's data is copied,
the computer is wiped and gets a fresh Ubuntu, and the devices come back one by one.

**Before the rack computer is wiped**

1. **Save the lab IOC's whole folder** (`st.cmd`, databases, protocol files), beside your own
   data, and the same folder of the mini PC. Together they settle A1, A4 and A7 to A12, and
   the COM numbers in `st.cmd` name the device behind each adapter.
2. **Save the list of the adapters Windows remembers,** also those not plugged in. In
   PowerShell on the rack computer (it reads only):

   ```powershell
   Get-PnpDevice | Where-Object { $_.Class -eq 'Ports' -or $_.InstanceId -match 'VID_' } | Sort-Object Class, FriendlyName | Format-Table -AutoSize Status, Class, FriendlyName, InstanceId | Out-File -Width 300 rack-usb-devices.txt
   ```

   A COM port's name holds its COM number, its instance ID the USB ID and the serial number
   of its adapter: with the lab's `st.cmd` that is the device name of every serial line, and
   the answer to A29 and P34. Run on the development PC, which has no serial adapter: the
   command works and lists devices that are not plugged in; I have not seen a COM port line.
3. **Check the CO-U32 under Linux before Windows is gone.** That Linux drives the adapter is
   read from the driver files and never tried, and this Windows is the one place where the
   adapter is known to work. The main lab computer runs Ubuntu (your word of 2026-11-24), so
   do it there, with the rule file itself:

   ```bash
   git clone -b emulated-iocs https://github.com/DanielWinklehner/rfq-dip-epics.git
   ```

   ```bash
   sudo cp rfq-dip-epics/EPICS/ioc/host/99-mist2-matsusada.rules /etc/udev/rules.d/ && sudo udevadm control --reload
   ```

   Plug the adapter in, then:

   ```bash
   lsusb -d 1192: ; ls -l /dev/mist2/ /dev/serial/by-id/ ; sudo dmesg | tail -5
   ```

   Expected: `1192:1000` and "FTDI USB Serial Device converter now attached to ttyUSB0". If
   so, wipe. If not, keep Windows (or its disk) and send me the output.
   `/dev/mist2/co-u32` will probably **not** appear: the list of devices Windows remembers
   (2026-11-24) shows the Matsusada adapters without a serial number over USB, three times
   under names made from the USB socket. Then the rule file's name by serial number cannot
   work, and the adapter is named by its socket: `ls -l /dev/serial/by-path/`. Send me that
   line and `udevadm info -q property -n /dev/ttyUSB0`. This shows that the adapter gets its serial port. That the supplies answer through
   it needs a powered supply on the fiber, outputs off, and the probe of section 3, which
   runs there as well (Python 3, no IOC).
4. **The computers as installed** (your word of 2026-11-24): Ubuntu 26.04.1, the desktop
   installation, on the rack server and on the lab computer; the platform computer stays on
   its older 32-bit Linux. On a desktop installation three things are not as a computer
   without screen needs them:

   ```bash
   sudo apt install openssh-server tmux
   ```

   ```bash
   sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target
   ```

   ```bash
   sudo systemctl disable --now ModemManager
   ```

   The first gives SSH and `tmux` (step 4). The second stops the computer from going to
   sleep when nobody uses it: do it on the rack server (the IOC) and on the lab computer (the
   logger). The third: ModemManager, installed with the desktop, is known to send modem
   commands to Arduino serial ports when they appear; I have not checked that on 26.04, and
   neither computer has a modem. Then:

   ```bash
   modinfo ftdi_sio | head -1
   ```

   It must print a file name. On 26.04 the USB serial drivers are in the kernel's standard
   package (`linux-modules`), read from the package, not from an installed computer.
   Both rule files pass the syntax check of its udev (systemd 259).

**On the day**

- **One IOC per computer.** The new IOCs serve the same PV names as the lab's, and a serial
  line takes one master. If the mini PC still holds the lab's IOC, see that it does not
  start at boot.
- **Outputs off** at all supplies. The interlock open is fine: it keeps the permit away (with
  the wire that bridges the vacuum Opta's I8 since 2026-12-09 it reads closed).
- **The vacuum Opta comes before any high voltage** (since T37 it reads the interlock: IBA's
  contact on its input I8). Without its readings `interlock_open` is INVALID and no AU or REK
  output can be switched on. While I8 is bridged to the Opta's supply plus by a wire (since
  2026-12-09, 11:34), `interlock_open` reads 0 and says nothing about IBA's interlock system:
  the wire has to give way to IBA's contact before an output of a supply is cabled.
- **Current limits first.** `EPICS/ioc/iocBoot/iocRack/limits.defaults` and
  `iocHV/limits.defaults` hold the full scales (15, 7.5, 7.5, 7.5 mA, 24 A). At its first
  contact the IOC sends each Matsusada supply `REN` and this limit. Put your limits in before
  the first start.
- What an IOC start does by itself: it reads, it sends `REN` and the current limit to each
  Matsusada supply (AU and REK), and it takes over the state it finds. It switches nothing
  on. A Matsusada supply that is on is switched off while `interlock_open` is 1 or INVALID
  (the vacuum Opta not answering counts).
- Both computers need the internet for step 2, and the same subnet afterwards.

## 2. Build, on each of the two IOC computers

As the user that will run the IOC. On Ubuntu 26.04 take the script of 2026-11-24 evening or
later (`git pull`): before that it stopped in StreamDevice, which the compiler of 26.04 does
not accept without a flag. On the 32-bit platform computer the same commands build for
`linux-x86`; `run-ioc.sh` finds that build by itself. If its `apt` no longer finds the
packages (an old release), send me what it says.

```bash
sudo apt install build-essential perl git ca-certificates libreadline-dev libtirpc-dev
```

```bash
git clone -b emulated-iocs https://github.com/DanielWinklehner/rfq-dip-epics.git
```

```bash
sudo mkdir -p /opt/epics && sudo chown "$USER": /opt/epics
```

```bash
rfq-dip-epics/EPICS/ioc/host/build-epics.sh
```

```bash
sudo usermod -aG dialout "$USER"
```

Log in again after the last one. The script builds EPICS base R7.0.10, asyn, StreamDevice,
autosave and the IOC: about 2 minutes on the 28-core development PC, so expect a quarter of an
hour or more on a small PC. A second run goes on where the first stopped. Then, in every
terminal you use:

```bash
export PATH=/opt/epics/base/bin/linux-x86_64:$PATH
```

(`linux-x86` in place of `linux-x86_64` on the 32-bit computer: the script prints the line.)

Send me `lsb_release -a`, `uname -m`, `gcc --version` and `python3 --version` of the platform
computer (A22).

## 3. Rack computer: the device names

`EPICS/ioc/iocBoot/iocRack/ports.real.cmd` names `/dev/mist2/...` and `opta-turbo`. Four of
those names come from a rule file by serial number (step 3); replace every other one with the
real name before the device is used.

1. **Matsusada adapters.** They get no serial port without the rule file. Seen on the rack
   server on 2026-11-24: both report `1192:1000`, the kernel's driver takes them, and neither
   reports a serial number, so the rule file names them by their USB socket. Copy the rule
   file again (it changed that day), then pull both adapters and plug them into the same
   sockets:

   ```bash
   sudo cp rfq-dip-epics/EPICS/ioc/host/99-mist2-matsusada.rules /etc/udev/rules.d/ && sudo udevadm control --reload
   ```

   ```bash
   ls -l /dev/mist2/
   ```

   Expected: `co-u32` (the line on which units 3 and 4 answered, socket 1.2) and `usb-opt`
   (units 1 and 2, socket 1.1). `ports.real.cmd` opens these two names, so it needs no edit
   for them. Seen to work on the rack server on 2026-11-24. If one is missing (an adapter in
   another socket), send me `udevadm info -q property -n /dev/ttyUSB0 | grep ID_PATH`.
2. **First contact without an IOC**, outputs off. Read-only:

   ```bash
   rfq-dip-epics/EPICS/ioc/host/matsusada_probe.py /dev/mist2/co-u32 3 4
   ```

   and the same with `/dev/mist2/usb-opt 1 2`. Seen on 2026-11-24, with the supplies under
   local control: the status reply has the form the protocol files check (`#3 CF LO`), the
   monitors answer, a reply is complete after 31 to 35 ms, and the settings (`SW?`, `CH0?`,
   `CH1?`) are **not** answered. Under remote control, as the IOC uses the supplies:

   ```bash
   rfq-dip-epics/EPICS/ioc/host/matsusada_probe.py /dev/mist2/co-u32 3 4 --remote
   ```

   This sends `REN` to each unit, asks the same six queries, sends `GTL` (back to the front
   panel) and asks the status once more. Neither command sets a voltage, a current or the
   output. All six must answer now; the IOC needs the three settings. Seen on 2026-11-24:
   all four supplies answer all six under remote control and are back under local control
   after `GTL`. Their stored current limit was 0 (`CH1=0000H`): the IOC sends the limit of
   `limits.defaults` at its first contact.
3. **The devices with a serial number** (Windows' list of 2026-11-24 with the lab's `st.cmd`,
   `reference/lab-2026`): valve box and MFC get their names
   from `99-mist2-serial.rules` (the interlock box's line is still in it, marked as not used
   since T37: the box was lost and the interlock is read on the vacuum Opta):

   ```bash
   sudo cp rfq-dip-epics/EPICS/ioc/host/99-mist2-serial.rules /etc/udev/rules.d/ && sudo udevadm control --reload
   ```

   Plug them in, then `ls -l /dev/mist2/`: `valves`, `mfc` (and `vgc401`). The
   homemade gauge controller is out of the system (owner, 2026-11-25): it has no line any more
   and is not connected. A missing
   one: `udevadm info -q property -n /dev/ttyACM0` (or `ttyUSB0`) shows the serial number
   Linux reads; send it to me. Table and sources: `EPICS/ioc/host/README.md`.
4. **Every other serial device** (the Faraday cup Opta, the flow meter Opta, the NT 20 lines,
   the TIC station; Windows saw no serial number for the first two). The nAIM is deferred
   (owner, 2026-11-25): not connected; its records are loaded and INVALID: plug in one at a time,
   `ls -l /dev/serial/by-path/`, put that name into its line of `ports.real.cmd`, and keep the
   device in that socket. The turbopump Opta: its IP address in place of the host name.

### The NT 20's data output (T38)

**The lead, as it was made and seen working (2026-12-09):** the NT 20 sends on pin 2 of its
25-pin RS-232 socket (pin 2 read -8.6 V idle, pin 3 read 0, the owner's meter). Socket pin 2 to
pin 2 of the 9-pin USB adapter (its receive line), socket pin 7 to pin 5 (signal ground); the
adapter's pin 3 is not connected, and no handshake pin is used. 9600 baud, 8 data bits, no
parity, 1 stop bit, no handshake: `ports.real.cmd` sets exactly that for `NT20_1` and `NT20_2`.
Seen on it: records of 11 lines, 436 bytes, every 8 to 10 s (mostly 9), with the pump off, running
and running down.

**What the record can and cannot tell (seen 2026-12-09, the run-down).** The NT 20's data output
gives the speed only while its drive runs (`TMP_ZU` 3, 4, 5). From STOP on it sends its
standstill record (`TMP_ZU` 0, `f_STATOR` 597) while the rotor still coasts for minutes, so
`TURBO1:speed:get` INVALID there means "not told by the unit", not a fault. A record comes every
8 to 10 s, mostly 9.

#### Connecting the real unit to the IOC, step by step (for 2026-12-15)

Open points, not facts yet: the `NT20_1` port in `ports.real.cmd` holds no device (only the
placeholder `/dev/mist2/nt20-1`); the adapter is named by its place on the rack server
(`/dev/serial/by-path/...`), as the TIC's adapter is, and that name may stand in the port file
(the owner's word of 2026-12-09: "assume fixed for now"), but the name itself is not known today
(the rack server is off) and is read at the next start; only one program can read a serial
port, so the owner's recording by hand ends when the IOC reads the adapter; the IOC reads the
new database only after a pull and a restart. Naming the ports independently of the socket is an
open question to the owner (his "sore point"), not part of this step. Steps marked **[owner's word]** switch or change
something and wait for the owner; the others only read. None needs `sudo`.

1. **The adapter's name** (reading only), with the adapter in the socket it keeps from now on:

   ```bash
   ls -l /dev/serial/by-path/
   ```

   The line that points at the NT 20's adapter (`../../ttyUSB<n>`). Do not write it into any file
   yet.
2. **[owner's word] End the recording by hand.** Close the program that records the NT 20 now;
   then check that nothing holds the adapter any more (no output = free):

   ```bash
   fuser -v /dev/ttyUSB0
   ```

   (with the `ttyUSB<n>` of step 1).
3. **Pull** the work into the clone on the rack server; no build is needed for this, the IOC
   reads the database and the protocol file at its start:

   ```bash
   git -C rfq-dip-epics pull --rebase origin emulated-iocs
   ```

4. **The name into the port file** (the lab session; the owner allowed the name by place on
   2026-12-09). In `EPICS/ioc/iocBoot/iocRack/ports.real.cmd`, in the line
   `drvAsynSerialPortConfigure("NT20_1","/dev/mist2/nt20-1")`, the `/dev/serial/by-path/...` name
   of step 1 in place of `/dev/mist2/nt20-1`, as for the TIC. The adapter keeps that socket.
5. **[owner's word] Restart the rack IOC** (`exit` in its shell, then section 4's
   `run-ioc.sh iocRack real` in `tmux`). Only with nothing pumping or switched that a restart
   could touch (`CLAUDE.md`). Its log must show `drvAsynSerialPortConfigure("NT20_1", ...)` with
   the new name and no `could not connect` for `NT20_1`.
6. **Checks, reading only**, after about 20 s:

   ```bash
   caget -S TURBO1:raw:get.VAL$
   ```

   ```bash
   caget -a TURBO1:age:get TURBO1:nt20:TMP_ZU:get TURBO1:nt20:f_STATOR:get TURBO1:speed:get TURBO1:nt20:Izwk:get TURBO1:load:get
   ```

   The first prints the last record with its line ends (11 lines, `CRC      =18591    ;     V2.6`
   first). The age stays under about 11 s. With the pump standing or coasting `TMP_ZU` is 0,
   `f_STATOR` reads 597 and `speed:get` is INVALID, as built; while the drive runs,
   `speed:get` equals `f_STATOR`. `load:get` is (`Izwk` - 7) / (193 - 7) * 100 % in every state
   (the owner's decision): 0 % with the drive off, about 7 % at speed. If the numbers are INVALID while the age is low, the records do
   not match the layout seen: send me the first command's output. The GUI's window of
   turbopump 1 shows the 20 numbers in its expert view.

**What I need back from the next run:** what the NT 20's front can give beside a record of the
same minute (`caget -S TURBO1:raw:get.VAL$` then, or the recording, outside the repository): which
LED of the green LOAD chain is lit during the run-up, and how many are lit at speed. The front
shows no number, so neither gives a unit: the unit of `f_STATOR` stays assumed (Hz, A65: 597 at
speed beside the pump's 600 Hz) until the maker's description of the data output is had (the
manual: "more details on request").

**Open question to the owner (the lead's, `STATUS.md` question 33 b), not a step:** a STOP during
the run-up would tell whether `f_STATOR` keeps its last value or shows 597 whenever the drive is
off. It has not been done. It switches the pump at the unit, so it is the owner's decision and
his hand alone.

### The vacuum Opta on Ethernet: its name and its address (T35)

For the network build of the vacuum Opta's firmware (`AVR/devices/VacuumOpta/README.md`,
section "Ethernet"). **Since 2026-12-08 the rack IOC's port file opens the board over Ethernet**
(`opta-0:5025`; the USB serial lines stay there as comments), so the rack server needs the
hosts line below before the IOC can reach the board. Seen on hardware by 2026-12-08: the USB
build's bench check, the network build's identity over USB (`FW=Dec  8 2026 tcp`), a ping and the
probe's reading over the network from the lab computer; the rack IOC reads the board over
Ethernet since 2026-12-08 and switches relays through it; the foreline valve's relay and its
two position switches are wired and seen working; since 2026-12-09 the Faraday cup's valve is
wired on the expansion's relay 4 (`VALVE:s4`), was switched through the IOC, and the cup moved
(your word). **`VALVE:s4` 0 = cup in, 1 = cup out**, as you plumbed it: the cup is the beam
stop, and every release of the relays (a restart of the board, its power off) drives it in. The
MFC shutoff valve, the vent valve and the turbopump are not wired yet. The current state: `docs/emulation/STATUS.md`, P84, P86, P89, P90 and answer 89.

- **The address.** By your scheme (answers 80 to 82) OPTA-X has 10.77.0.2X. The vacuum Opta
  is OPTA-0: **10.77.0.20**.
- **The sketch's address file,** on the laptop you flash from, in your clone: copy
  `AVR/devices/VacuumOpta/network_local.h.example` to `network_local.h` in the same folder and
  set these two lines in the copy (the mask as seen on the lab computer on 2026-12-08; no
  gateway line):

      #define VACUUM_OPTA_ADDRESS 10, 77, 0, 20
      #define VACUUM_OPTA_MASK 255, 255, 255, 0

  git ignores the file, so it never reaches the repository. Without the file the sketch
  builds as the USB-only firmware.
- **The name on the rack server.** The IOC's port file names the host `opta-0`
  (`EPICS/ioc/iocBoot/iocRack/ports.real.cmd`, the block of the vacuum Opta). One line in the
  rack server's hosts file gives it the address (yours to run, once):

  ```bash
  echo "10.77.0.20 opta-0" | sudo tee -a /etc/hosts
  ```

  Then, reading only, on the rack server: the name must give the address, and the board must
  answer.

  ```bash
  getent hosts opta-0
  ```

  ```bash
  ping -c 3 opta-0
  ```

- **The first look over the network** (reading only, from the lab computer or the rack server,
  after the flash and with the Opta's Ethernet cable in): the probe asks for the identity and
  all 37 values and sets nothing.

  ```bash
  python3 AVR/devices/VacuumOpta/vacuum_opta_probe.py 10.77.0.20:5025
  ```

  Expected: exit 0, `build: USB and TCP`, 37 values with `e1` = 1, each answer well under 1 s.

- **Flashing the network build restarts the Opta and releases every relay.** Then the bench
  test of the README, 13 steps, with nothing wired to the relays.

## 4. Start and look

Rack computer:

```bash
rfq-dip-epics/EPICS/ioc/iocBoot/run-ioc.sh iocRack real
```

Platform computer, after `ports.real.cmd` of `iocHV` has its three names:

```bash
rfq-dip-epics/EPICS/ioc/iocBoot/run-ioc.sh iocHV real
```

Over SSH, start each IOC inside `tmux`, or it ends with the connection:

```bash
tmux new -s ioc
```

Ctrl-b d leaves it running, `tmux attach -t ioc` comes back to it.

The terminal is the IOC shell and the log; `exit` stops the IOC. A device that is missing
costs log lines only, its PVs are INVALID and the IOC runs. After a device was connected for
the first time, or a port file changed, restart the IOC. Read with alarm state from a second
terminal:

```bash
caget -a IOC-RACK:heartbeat interlock_open AU-20P7-3:status:read AU-20P7-3:voltage:read AU-20P15-1:status:read
```

| Device (port) | Line as configured | Read first | Known gap |
|---|---|---|---|
| AU 3, 4 on CO-U32 (`mat_co`); AU 1, 2 on USB-OPT (`mat_opt`) | 9600 8N1 | `AU-20P15-1:` (the source supply, the lab's name) and `AU-20P7-<n>:` (2, 3, 4) `status:read`, `:voltage:read`, `:current:limit` | A41 reply format; A24 behaviour in local control; the lab's `st.cmd` puts units 2, 3, 4 on one line and 1, 5 on the other (question 18) |
| The interlock (since T37): IBA's contact on the vacuum Opta's own input I8, read with the vacuum Opta (`VACOPTA`); no port of its own (the interlock box, `AVR11`, is out) | the vacuum Opta's | `INTLK:good:get`, `interlock_open` | decided, IBA's contact not wired; I8 bridged to the supply plus by a wire since 2026-12-09, 11:34: "The interlock: IBA's contact on the vacuum Opta's I8", below |
| The vacuum Opta (`VACOPTA`): valves, the foreline valve's switches, turbopump 1's relay and contacts; in place of the valve box (`AVR12`) since T34 | Ethernet (`opta-0:5025`) since 2026-12-08; the USB serial lines are comments in the port file | `VALVE:id` (VacuumOpta), `VACOPTA:expansion:get`, `VALVE:s1:get` | the USB build on the board since 2026-12-08, its bench check passed by the owner's word; the network build on the board the same day (its identity seen over USB; a ping and the probe's reading over the network from the lab computer); the rack IOC reads the board over Ethernet since 2026-12-08 and switches relays through it; the foreline valve's relay and its two position switches are wired and seen working; the Faraday cup's valve on the expansion's relay 4 since 2026-12-09 (0 = cup in, 1 = cup out); the rest is not wired yet (the current state: `STATUS.md`, P84, P86, P89, P90, answer 89): "The vacuum Opta", below |
| Flow meter Opta (`AVR23`, the lab's COM23) | 115200 8N1 | `FLOW:f1:getflow` to `FLOW:f5:getflow` (l/min) | which circuit each is (question 18 c); no identity records (protocol 1) |
| nAIM (`AIM`) | 9600 8N1 | deferred (owner, 2026-11-25): not connected, its PVs INVALID | protocol from INFICON's description (A15, A40) |
| Foreline gauge, INFICON VGC401 (`VGC`) | 9600 8N1, the controller's default | `PRESSURE:foreline:getpressure`, `:getstate`, `:getgauge`, `:getunit` | never run on the controller (A51): "The foreline gauge and the TIC", below |
| Edwards TIC station (`TIC`): the six-way cross's APG (socket 1) and AIM (socket 2), socket 3 empty | 9600 8N1, Xon/Xoff | `TIC:variant:get`, `TIC:gauge1:getpressure` (APG), `TIC:gauge2:getpressure` and `TIC:gauge2:state:get` (AIM), `TIC:turbo:state:get` | read by the rack IOC since 2026-11-25; who switches the AIM on is not seen (the owner's rule: not above 1e-2 torr on the APG) |
| MFC (`MFC`) | 9600 8N1, address 254 | `MFC:getFlow`, `MFC:setSP` | written from a draft (A11, P11) |
| Faraday cup Opta (`AVR16`, the lab's COM16) | 115200 8N1 | `FC1:i1:getcurrent`, `FC1:i2:getcurrent` | what i1 and i2 are and their unit, the sketch (question 18 b); no identity records (protocol 1) |
| NT 20 (`NT20_1`) | 9600 8N1, no handshake, listen only (seen on hardware 2026-12-09) | `TURBO1:raw:get.VAL$`, `TURBO1:age:get`, `TURBO1:nt20:TMP_ZU:get`, `TURBO1:nt20:f_STATOR:get` | the port holds no device yet; the names' meaning and units; INVALID speed after STOP is the unit's silence, not a fault: "The NT 20's data output", below |
| TDK (`TDK`), platform | 19200 8N1, address 6 | `TDK:voltage:read`, `TDK:status:get` | A8 |
| REK (`REK`), platform | 9600 8N1, unit 1 | `matsusada_probe.py <its device> 1` first, then `REK-1:status:read` | A7, A41 |
| Thermocouples (`thermo`), platform | 19200 8N1; the lab's `st.cmd` said 9600 (A9) | `THM:id`, `THM:t1:get` | firmware |

**Firmware of the Arduino boxes.** The boards as last flashed speak libcom1 **protocol 1**: the
Arduino library on the rack computer had no protocol 2 (`reference/lab-2026/README.md`). They
give their readings (query `A`), but answer identity and acknowledged sets with `ERR0`. So
`<DEVICE>:id` is INVALID and every valve or relay command is refused and not executed
(`AVR/libcom1/README.md`) until a box is flashed with protocol 2. The sketches of this branch
are in `AVR/devices/` (InterlockOpta, SolenoidValveBox; InterlockBox is the lost box's,
SensorBox and IonGaugeController_Teensy, the gauge box's, are no longer used) and `AVR/Thermocouple`, with the rack computer's
local changes (same pins). The valve box sketch and the old interlock box sketch compile for the
Arduino Mega 2560, the new interlock sketch for the Opta, all with one command in a container
(`AVR/tools/compile.sh`, fixed versions of Arduino's tools); the others I have not compiled, and
none is flashed by me. The two Optas in use need only `A` and get no identity records:
the flow meter sketch, protocol 1, is in `reference/lab-2026/AVR/devices/FlowMeters`; the
Faraday cup Opta's sketch is not known.

**Flashing a box with the Arduino IDE** (the valve box as the example):

1. No program may have the box's serial port open: stop the IOC on that computer first.
2. The IDE needs two libraries of this repository in its sketchbook:

   ```bash
   mkdir -p ~/Arduino/libraries && cp -r rfq-dip-epics/AVR/libcom1 rfq-dip-epics/AVR/libutil ~/Arduino/libraries/
   ```

3. Open `rfq-dip-epics/AVR/devices/SolenoidValveBox/SolenoidValveBox/SolenoidValveBox.ino`,
   board "Arduino Mega or Mega 2560", the box's port, then Verify and Upload.
4. In the IDE's serial monitor (115200 baud, line ending "Newline"): `I` must answer with
   `oID=SolenoidValveBox;FW=...;PROTO=2;CH=s1,...,s8`, `A` with eight values, and `Ss51` with
   `ok` while relay 5 switches (`Ss50` switches it back). Channels 5 to 8 are unused; 1 to 4
   are the foreline valve, the MFC shut-off, the vent valve and the Faraday cup.
5. Close the serial monitor, start the IOC, then `caget -a VALVE:id VALVE:firmware VALVE:s1:get`
   and, for the first set through the IOC, `caput VALVE:s5:set 1` and `caput VALVE:s5:set 0`.

The sketch sets no communication timeout: the valves keep their state when the IOC stops, and
the IOC sends nothing at its start (it takes over the state it reads). What can release all
eight relays is a restart of the Arduino Mega itself, which happens when the DTR line of its
port goes from off to on:

- **The first IOC start after the box was plugged in or the rack server booted:** the box
  restarts, all relays released.
- **Every later IOC restart:** no restart of the box expected. The IOC's serial driver leaves
  DTR on when it closes the port, so the next start makes no edge. Seen for the driver's
  setting on a pseudo-terminal, not yet on the box: switch relay 5 on, restart the IOC, and the
  relay should stay on with `VALVE:s5:set` and `VALVE:s5:get` both 1.
- **The Arduino IDE or its serial monitor on this port:** restarts the box.

To keep the relays through a warm reboot of the server as well, the Mega's automatic reset has
to be disabled on the board (the solder bridge RESET-EN cut); flashing then needs the reset
button. Not done, not needed for IOC restarts.

The relays are SRD-05VDC-SL-C (5 V coil), and the relay board has its own supply cable: USB
feeds only the Arduino. The firmware before this one is `AVR/devices/SolenoidValveBox` at
commit `3790bda` of `master`.

**The interlock box is an Opta: NOT NEEDED ANY MORE** (task T37; your decision of 2026-12-09:
IBA has taken over the interlock system, and its one contact is read on the vacuum Opta's input
I8, "The interlock: IBA's contact on the vacuum Opta's I8", below). The rack IOC no longer opens
a port for an interlock box (`AVR11`) and no longer has the PVs `INTLK:id`,
`INTLK:i1:get_interlock`, `INTLK:i2:get_interlock`; do not flash an Opta with this sketch for
the IOC. The steps below are kept as they were, for the record and in case a separate interlock
Opta comes back ("We may go more complex on the software interface in the future").

(As it stood before T37:) your third Opta; the old box was not found. The sketch is
`AVR/devices/InterlockOpta`, and its `README.md` has the wiring table, the limits from the data
sheet and the full check list. The IOC needs no change: same port, same PVs. **The sketch is
compiled and tested on a PC and has never run on an Opta**, so the bench comes first.

It is not personnel protection: it reports the doors to the IOC and gives a contact that
follows them.

1. **Wiring.** The Opta's supply terminals on the +24 V rail of the NIM crate, as the other
   two Optas, and USB to the rack computer (owner, 2026-11-25). Both are needed: USB alone
   does not power the relays. Each door switch between that same +24 V and one input: door 1
   on I1, door 2 on I2. An input reads "closed" from 6.6 V and takes up to 24 V. On the bench
   a wire from plus to I1 and I2 stands in for the switches.
   The crate is part of the interlock from then on: with the crate off no input is high and
   no relay has power, so the doors read as open (or the box does not answer at all) and the
   IOC keeps the AU supplies and the REK off. Expected from the wiring, not seen.
2. **Flash** with the Arduino IDE 2, as the valve box, with these differences: in the Boards
   Manager install "Arduino Mbed OS Opta Boards" (this repository compiles with 4.6.0), board
   "Opta". Copy `AVR/libcom1` and `AVR/libutil` again from a fresh `git pull` into the
   sketchbook's `libraries` folder, the old `libcom1` there deleted first. Open
   `AVR/devices/InterlockOpta/InterlockOpta.ino`; its two headers must stay beside it.
3. **Serial monitor** (line ending "Newline", any baud rate except 1200, which sends the Opta
   into its bootloader): `I` must answer `oID=InterlockOpta;FW=...;PROTO=2;CH=i1,i2,s1,s2`.
   `A` answers `o0:0:0:0` with nothing on the inputs, and `o1:1:0:0` once both inputs have been
   at plus for a second: relays 1 and 2 click, their lamps and the green lamp come on. Take one
   wire off: `A` shows that door as 0 at once and the relays drop; put it back and it takes a
   second.
4. **Three things only the bench can show.** Tell me each result.
   - **24 V alone:** unplug USB, then take the plus wire off the Opta's supply terminal and
     put it back, with both inputs at plus (not the crate's switch: the other Optas hang on
     it). Relays 1 and 2 must come on after about a second, without a computer.
   - **A second flash:** upload the sketch once more while it runs. If the upload fails or the
     board restarts in the middle, that is the watchdog (the sketch's README says what to do).
   - **USB pulled while the IOC reads:** with the IOC running and both inputs at plus, pull the
     USB cable, then take one wire off an input. Relay 1 must drop at once. If it takes seconds,
     tell me: the sketch then needs a change before its contacts are used for anything (P62).
5. **The name for the IOC.** With the Opta plugged into the rack server, send me the output of

   ```bash
   for d in /dev/ttyACM*; do echo "$d"; udevadm info -q property -n "$d" | grep -E "ID_VENDOR_ID|ID_MODEL_ID|ID_SERIAL_SHORT|ID_PATH="; done
   ```

   and I add its line to `99-mist2-serial.rules` (the line there is still the lost box's).
   Until then the name under `/dev/serial/by-path/` in the `AVR11` line of `ports.real.cmd`
   works as well.
6. **With the IOC:**

   ```bash
   caget -a INTLK:id INTLK:i1:get_interlock INTLK:i2:get_interlock interlock_open
   ```

   `interlock_open` must be 0 without alarm while both inputs are at plus, and 1 with a wire off.

**If a reply does not match,** the IOC log prints the bytes it got and what it expected. That
line is what I need. A Matsusada status reply in another form means changing the same input
line in eight places of `EPICS/Db/matsusada_co_ctrl.proto` and of `rek.proto`.

**The platform IOC reads `interlock_open` from the rack IOC.** On the platform computer
`caget interlock_open` must answer. If not: `export EPICS_CA_ADDR_LIST=<rack IP>` before
`run-ioc.sh` (Channel Access: UDP 5064 and 5065, TCP 5064).

### The interlock: IBA's contact on the vacuum Opta's I8 (T37)

Your decision of 2026-12-09 (answers 90 to 92, A63): IBA's interlock system is the protection;
it gives one relay contact, closed while good, wired between the vacuum Opta's supply plus and
the Opta's own input I8. High = good; a broken wire, an open contact or a missing supply read
low = not good. **Decided, not wired: IBA's contact is not connected.** **Since 2026-12-09, 11:34
I8 is bridged to the supply plus by a wire** (yours, to mimic a closed interlock; the outputs of
the HV supplies are not cabled). While that wire is there, `interlock_open` reads 0 whatever
IBA's system says: it says nothing about IBA's interlock system. **The wire has to give way to
IBA's contact before an output of a supply is cabled.**

The rack IOC reads the input with the board's array every 0.5 s (`interlock_input.db`):
`INTLK:good:get` ("good" or "not good") and `interlock_open` (0 good, 1 open), the permit of the
AU supplies and the REK as before. No firmware of its own and no port of its own: what holds for
the vacuum Opta's link holds for the interlock. Not personnel protection: the IOC's switching
off is software.

**No hold time.** The interlock sketch held a low for at least 1 s; the vacuum Opta reports the
level of the moment and the IOC reads it every 0.5 s, so an opening of the contact shorter than
that can go unseen by the IOC. An opening longer than one poll is always seen (against the
simulator). Whether IBA's contact stays open until a reset is your question 32 b.

Reading only, nothing switched:

1. **The probe** (as in "The vacuum Opta on Ethernet" above, IOC running or not): its line for
   the input is

   ```text
      i8  1    Opta input I8
   ```

   1 with the contact closed (and with the wire there now), 0 with it open. With the board off
   the probe gets no answer.
2. **The IOC:**

   ```bash
   caget -a interlock_open INTLK:good:get
   ```

   | State | `interlock_open` | `INTLK:good:get` |
   |---|---|---|
   | contact closed (or the wire) | 0, no alarm | good, no alarm |
   | contact open, a broken wire, no supply at the Opta | 1, MAJOR | not good, MAJOR |
   | the board off, not answering, restarting | INVALID (the value says nothing) | INVALID |
   | the IOC just started, before the board's first answer | INVALID (UDF) | INVALID (UDF) |

   While it is INVALID the AU supplies and the REK are switched off and their requests
   cleared; when the board answers again nothing is switched on by itself. A restart of the
   vacuum Opta costs about 21 s without readings (P86), and so 21 s of an INVALID permit.
   The relay expansion lost (`VACOPTA:expansion:get` "not found") does not touch the input:
   it is on the Opta itself.
3. **On the platform computer** `caget -a interlock_open` reads the same as on the rack server.

### The foreline gauge and the TIC

Both are read by the IOC (tasks T29 and T30, `docs/emulation/VGC401.md`,
`docs/emulation/TIC.md`), which sends them no setting. The VGC401 gets no command; the TIC gets
one only when an operator starts or stops one of its pumps or switches the AIM (T32, the next
section). Each has a probe that runs without an IOC; run it first and send me its output.

1. **Probe**, with the controller's serial socket on a USB to RS-232 adapter (a straight cable
   for both, by their manuals), on whichever computer the adapter is plugged into. Two things
   first, both seen on the lab computer on 2026-11-25: the user must be in the group `dialout`
   (`sudo usermod -aG dialout "$USER"`, then log in again), or the port cannot be opened; and
   the desktop's ModemManager must keep off the port, because any character it sends ends the
   VGC401's own sending. The rule file does that for the VGC401's adapter (step 2); otherwise
   `sudo systemctl disable --now ModemManager`.

   ```bash
   python3 EPICS/ioc/host/inficon_vgc401_probe.py /dev/ttyUSB0
   ```

   ```bash
   python3 EPICS/ioc/host/edwards_tic_probe.py /dev/ttyUSB0
   ```

   The VGC401's probe listens for 3 s first: a controller that was just switched on sends its
   reading every second by itself, and those lines prove cable and baud rate. Its first request
   ends that sending until the controller is switched off and on, and reading the error word
   clears it (both from the manual). The TIC's probe tells which TIC variant it is, what is on
   its three gauge sockets and which pumps it knows.
2. **For the IOC the adapter must be on the rack server.** The VGC401's adapter (FTDI, serial
   number FTE7S80M) gets the name `/dev/mist2/vgc401` from `99-mist2-serial.rules` on any
   computer that has the rule file (copy it again as in section 3, then pull the adapter and
   plug it in; the line is new and not tested). The TIC's adapter has no rule yet: plug it in
   alone, `ls -l /dev/serial/by-path/`, and put that name into the `TIC` line of
   `EPICS/ioc/iocBoot/iocRack/ports.real.cmd` in place of `/dev/mist2/tic_station`.
   A baud rate other than 9600 on the VGC401 goes into its block of the same file.
   The TIC's adapter hangs behind a USB extension that is a hub (owner, 2026-11-25): its
   socket name contains the hub's port, so take the name on the rack server with the extension
   in place, and keep the adapter on that port of the hub.
3. **Read**, after an IOC restart:

   ```bash
   caget -a PRESSURE:foreline:getpressure PRESSURE:foreline:getstate PRESSURE:foreline:getgauge PRESSURE:foreline:getunit
   ```

   ```bash
   caget -a TIC:variant:get TIC:gauge1:getpressure TIC:gauge1:state:get TIC:gauge2:getpressure TIC:gauge2:state:get TIC:turbo:state:get TIC:turbo:speed:get TIC:backing:state:get
   ```

   Pressures are in torr. Below its range the VGC401's value stays, with a MINOR alarm and the
   state "Underrange". A TIC socket without a gauge, and a pump the TIC does not have, are
   INVALID, and the state PV says why. The AIM (socket 2) is "Off" with its pressure INVALID
   until it is switched on; the GUI's tag shows the state's word beside it.
4. **A gauge newly plugged into the TIC must be accepted at the TIC's front panel** before
   anything reads it: until then its state is "New Gauge Id" and its pressure INVALID (seen
   on 2026-11-25: more than two minutes, until the gauge was selected at the panel). The TIC
   sends pascal on its serial line whatever its display shows; the IOC converts to torr.

### The TIC cart's pumps and the AIM from the IOC: the first start (T32)

Since T32 the rack IOC can start and stop the cart's two pumps and switch the AIM on socket 2
(`tic_control.db`, `docs/emulation/TIC.md`, "Control"). The pump commands are those sent by hand
on 2026-11-25 (`!C910`, `!C904`); **the AIM's command (`!C914 1`) has never been sent to the
TIC**: it is from the manual only. **Nothing of it has met the real TIC through the IOC.** Do
the steps in this order, each on its own, with the cart in view. Pull on the rack server first
(the probe of step 1 knows `--query` only since T32). Keep a log running from before step 2
to the end, into a file in a folder outside the repository (the repository is public), and
send it back. On the rack server, where EPICS is built:

```bash
camonitor TIC:backing:start:set TIC:backing:start:get TIC:backing:state:get TIC:backing:start:reason TIC:turbo:start:set TIC:turbo:start:get TIC:turbo:state:get TIC:turbo:speed:get TIC:turbo:atspeed:get TIC:turbo:start:reason TIC:gauge1:getpressure TIC:gauge2:on:set TIC:gauge2:on:get TIC:gauge2:state:get TIC:gauge2:getpressure TIC:gauge2:on:reason VALVE:s1:get
```

The lab computer has no EPICS of its own: there `camonitor`, `caget` and `caput` are in the
GUI's pvServer container, so each of them in this section is written with this in front, and
its time stamps are UTC (seen on the lab computer, lab session, 2026-11-25; the tools are at
that path in the image built here):

```bash
docker exec mist2ras-pvserver-1 /epics/base/bin/linux-x86_64/camonitor TIC:backing:start:set TIC:backing:start:get TIC:backing:state:get TIC:backing:start:reason TIC:turbo:start:set TIC:turbo:start:get TIC:turbo:state:get TIC:turbo:speed:get TIC:turbo:atspeed:get TIC:turbo:start:reason TIC:gauge1:getpressure TIC:gauge2:on:set TIC:gauge2:on:get TIC:gauge2:state:get TIC:gauge2:getpressure TIC:gauge2:on:reason VALVE:s1:get
```

**A `camonitor` started this way outlives its `docker exec`** when that is ended from outside
(seen on the lab computer, lab session, 2026-12-12, and in the same image on the development
PC: ended by `timeout` with TERM or INT, with and without `-t`, the `camonitor` was still
running in the container each time). Ctrl-C typed in a terminal with `docker exec -it` was not
tried. So a `camonitor` that is to run for a while is started under `timeout <seconds>` **in
the container**, which ends it at the latest then, whatever became of the `docker exec` (seen
on the development PC: gone after its seconds, also when the `docker exec` had been ended
before):

```bash
docker exec mist2ras-pvserver-1 timeout 3600 /epics/base/bin/linux-x86_64/camonitor <PVs>
```

One that is left over is found in the container's `/proc` (the image has no `ps` and no
`pkill`) and stopped by its number; stop only those you started:

```bash
docker exec mist2ras-pvserver-1 sh -c 'for p in /proc/[0-9]*; do [ "$(cat $p/comm 2>/dev/null)" = camonitor ] && echo "${p#/proc/} $(tr "\0" " " < $p/cmdline)"; done; true'
```

```bash
docker exec mist2ras-pvserver-1 sh -c 'kill <number>'
```

1. **The AIM's slave setup, IOC stopped** (on the rack server, the rack IOC stopped, the
   adapter's name from `ports.real.cmd`): queries only, the probe refuses anything else.

   ```bash
   python3 EPICS/ioc/host/edwards_tic_probe.py <the TIC's device> --query "?S913 4" --query "?S914 4"
   ```

   You should see the ten lines as before and two more, `?S913 4` and `?S914 4`, each with a
   reply. **Send back** both lines as printed: their form decides whether the IOC reads them
   (`=S914 4;...`, the form seen for the turbopump, or another one).
2. **The IOC takes over, sending nothing.** Start the rack IOC, both pumps off at the
   panel. `caget -a TIC:backing:start:set TIC:turbo:start:set TIC:gauge2:on:set
   TIC:gauge2:slave:get TIC:gauge2:slave:raw`: you should see `stop`, `stop`, `off` without
   alarm (taken over from the TIC, nothing sent: the cart does not move), "not linked" or
   "linked", and the text of the reply of step 1. **Send back** the output; if
   `TIC:gauge2:slave:get` is INVALID ("No valid reply"), the reply had another form: that is
   expected possible and changes nothing else.
3. **A refusal, nothing sent.** With the backing pump off, press the turbopump's RUN in the GUI
   (or `caput TIC:turbo:start:set 1`). You should see the request go back to `stop` at once,
   `TIC:turbo:start:reason` "Refused: backing not on", and the cart does nothing.
4. **The backing pump on.** Its RUN in the GUI, confirm (or `caput TIC:backing:start:set 1`).
   You should hear it start, and see `TIC:backing:start:reason` "Acknowledged" without alarm,
   `TIC:backing:state:get` "On" within 2 s, `TIC:backing:start:get` "run". **If the reason is
   another word** (a code of the TIC, "No reply"), stop here and send it back; the request
   stays INVALID and the pump keeps its state.
5. **The turbopump on**, when the pressure is low enough for you (the EXT75DX's manual: critical
   backing pressure 8 mbar for nitrogen). Its RUN, confirm. You should see "Acknowledged", the
   state "Accelerating" within about 5 s, "Running" from about 50 %, and
   `TIC:turbo:atspeed:get` "at speed" from 95 % (about two minutes, as by hand on 2026-11-25).
6. **The second refusal.** With the turbopump running, press the backing pump's STOP, confirm.
   You should see the request back at `run` at once, the reason "Refused: turbopump runs", and
   the backing pump keeps running.
7. **The AIM on, the first `!C914 1` ever** (from the manual only), when the APG reads 1e-2
   torr or lower (the IOC refuses it above: "Refused: APG > 1e-2 torr", or "Refused: APG not
   valid"). Its switch in the GUI (or `caput TIC:gauge2:on:set 1`). You should see
   "Acknowledged", `TIC:gauge2:state:get` "On" (perhaps "Striking" first), and its pressure:
   on 2026-11-25 the first value stood still for 146 s before it followed the pressure (P74),
   so do not trust it in that time. **Send back** what the reason says and what the TIC's
   panel shows; if the reason is a code of the TIC ("Invalid cmd for object ID" and the like),
   the command is not the TIC's: switch the AIM at the panel as before.
8. **The AIM off** (`caput TIC:gauge2:on:set 0`): "Acknowledged", the state "Off", the pressure
   INVALID. Then on again if you need it.
9. **The shut-down**, in the order of 2026-11-25: close the foreline valve (the turbopump's STOP
   in the GUI warns while it is open or not known: the pump vents itself from its stop on, into
   the big turbopump), the turbopump's STOP, confirm, then the backing pump's STOP. The IOC
   allows the backing pump's stop only once the TIC's state of the turbopump reads "Braking":
   the TIC shows a new state some seconds after the command and the IOC reads it every 2 s. So
   for the first seconds after the turbopump's stop you will see the backing pump's request
   go back to `run` with "Refused: turbopump runs"; wait until `TIC:turbo:state:get` (the
   turbopump's "state" in the GUI) reads "Braking", then press the backing pump's STOP again.
   You should then see the backing pump "Off" at once. With the backing pump left on the
   run-down took more than five minutes. Likewise, right after the backing pump's start (step 4)
   or stop, and right after the turbopump's start, the other pump's request is refused for up
   to 10 s (the IOC holds the acknowledged command until the TIC's state can show it).
10. **Send back** the `camonitor` log of all steps, and anything the cart did that the GUI did
    not show.

### The vacuum Opta: the first start of the IOC against the board (T34)

Since T34 the rack IOC talks to one board for the valves and the big turbopump: the Opta Lite
with the relay expansion D1608E (`EPICS/Db/vacuum_opta.db`), asyn port `VACOPTA`, in place of
the valve box (`AVR12`). Its firmware is `AVR/devices/VacuumOpta` (T33): **flashed for the first
time on 2026-12-08 (the USB build; identity and first query as expected, the expansion found),
and its bench check passed the same day by the owner's word (inputs, relays, restart, power
cycle; `STATUS.md`, answers 85 and 86).** The rack IOC reads the board over Ethernet since
2026-12-08 and switches relays through it. **Seen that evening: steps 1 to 4 and 6 below for
the foreline valve** (the first contact, the switches at both ends, the valve opened and closed
with its travel of about 0.1 s, a reset with 21.0 s without readings, two power-offs after which
the IOC found the board again). Not yet: the other valves, turbopump 1 (step 5), a restart with
a relay on (`STATUS.md`, P84, P86, P89, P90, answer 89).
These steps, each on
its own, reading first. **After a pull of T34 the rack IOC no longer opens
the valve box** (`/dev/mist2/valves`): until the vacuum Opta hangs on the rack server, every
`VALVE:*` and `TURBO1:*` PV is INVALID there. The last commit with the valve box in the IOC is
`e17e7cc`. **Since 2026-12-08 the port file opens the board over Ethernet** (`opta-0:5025`): the
board needs the network build (`FW=... tcp`) and the rack server the hosts line of section 3.
The firmware serves USB and TCP at once, so the Arduino IDE's Serial Monitor may stay open on
the laptop (by the firmware's tests on a PC, not seen on the board). If the port file is changed
back to USB: only one program can hold the board's USB port, close the Serial Monitor before
the IOC starts. **Every relay is switched
only on the owner's word, each time** (`CLAUDE.md`): a `caput` to `VALVE:s<n>:set` or
`TURBO<n>:start:set` moves a valve or starts a pump once things are wired.

1. **The way to the board** (reading only). **On Ethernet, as the port file stands:** the checks
   at the end of section 3, on the rack server: `getent hosts opta-0`, `ping -c 3 opta-0`, and
   the probe with `opta-0:5025`. All three must be right before the IOC starts. Without the hosts
   line the IOC still starts, its log says `VACOPTA -1 autoConnect could not connect: Unknown
   host "opta-0"` (seen here), and every `VALVE:*` and `TURBO1:*` PV stays INVALID.
   **On USB, if the port file is changed back** (its comment says which lines), with the board
   on a USB socket of the rack server:

   ```bash
   ls -l /dev/serial/by-id/
   ```

   One new line for the Opta. Put its `/dev/serial/by-id/...` name into
   `EPICS/ioc/iocBoot/iocRack/ports.real.cmd`, in the line
   `drvAsynSerialPortConfigure("VACOPTA","/dev/mist2/vacuum-opta")`, until a udev line by the
   board's serial number exists (`EPICS/ioc/host/99-mist2-serial.rules` has a comment where it
   goes). **Send back** that line and `udevadm info` of the device (`udevadm info -q property -n
   <the device>`), for the serial number.
2. **The IOC starts and sends nothing.** Start the rack IOC (an IOC start sends nothing to the
   board: each request takes over its relay's state at the board's first answer,
   `first_contact.db`). Then, reading only:

   ```bash
   caget -a VALVE:id VALVE:firmware VACOPTA:channels:check VACOPTA:expansion:get VALVE:s1:set VALVE:s1:get TURBO1:start:set TURBO1:start:get
   ```

   You should see `VacuumOpta`, the firmware's date, `as expected` without alarm (the board's 37
   channels in the order the IOC reads them), `found` without alarm, and the requests equal to
   their read-backs (all off after the board's power-on). **If** `VACOPTA:channels:check` is
   INVALID while `VALVE:id` reads `VacuumOpta`, the firmware's channel order is not the IOC's:
   stop and send back `caget -S VALVE:channels.VAL$`. **If** `VACOPTA:expansion:get` reads
   `not found` (MAJOR), the Opta does not see its expansion (A56): the valves cannot be switched
   and their read-backs are INVALID; send it back. **If the board does not answer at all** (no
   power, no network), every line is INVALID and the values under it say nothing:
   `VACOPTA:channels:check` then reads `not checked` (an IOC started from a pull before
   2026-12-09 reads `as expected` under INVALID there: seen on hardware that morning; the
   words were changed for it). When the board comes, the IOC finds it by itself within about
   20 s, and the identity and the check follow within 10 s more.
3. **The switches** (reading only), once the foreline valve's switches are wired to the
   expansion's inputs I1 (closed end) and I2 (open end), the contact that closes when pressed
   (the database's default; ASSUMED until the owner says which contact is wired):

   ```bash
   caget -a VALVE:s1:closed:get VALVE:s1:open:get VALVE:s1:position:get VALVE:s1:agree:get
   ```

   With the valve closed you should see `closed`, `no`, `closed`, `agrees`, all without alarm.
   `moving` with the valve closed means the closed switch reads low: the other contact is wired
   (`CLOSED_ACTIVE=0` in the `valve_position.db` line of `st.cmd`) or its wire is open. `fault`
   (MAJOR) means both switches read high.
4. **A valve, on the owner's word only.** Keep a log running in a second terminal into a file in
   a folder outside the repository:

   ```bash
   camonitor VALVE:s1:set VALVE:s1:get VALVE:s1:closed:get VALVE:s1:open:get VALVE:s1:position:get VALVE:s1:agree:get VACOPTA:expansion:get
   ```

   Then the foreline valve's OPEN in the GUI (or `caput VALVE:s1:set 1`). You should hear the
   relay, see `VALVE:s1:get` 1, the position `moving` and the agreement `travelling`, then
   `open` and `agrees`. **Send back** the time from the request to `open` (the `camonitor` time
   stamps): it is the valve's travel time, which the IOC assumes to be at most 5 s (`TRAVEL=5`
   in `st.cmd`) before it calls the position a disagreement (MAJOR).
5. **Turbopump 1, on the owner's word only**, once its run contact (the Opta's relay 1) and its
   NORMAL, ACCEL, FAILURE contacts (the Opta's inputs I1 to I3) are wired, and the current of the
   NT 20's remote input is known against the relay's least load (P79):
   `caget -a TURBO1:start:get TURBO1:atspeed:get TURBO1:accel:get TURBO1:failure:get TURBO1:state:get`
   first; with the pump off you should see `stop`, `no`, `no`, `ok`, `stopped` (the FAILURE
   contact is open while the controller has no power and while it has no failure, GA 05.208/8,
   so a dead controller also reads `ok`). Anything else: send it back before the first start.
6. **The board restarted** (its reset button, or its power), on the owner's word, with nothing
   that matters on: every relay is released (the firmware's rule), the read-backs show 0, the
   requests keep what was asked, `VALVE:s1:agree:get` reads `disagrees` (MAJOR) for an open
   foreline valve, and the IOC sends nothing by itself. Set each request again by hand.
   Over Ethernet the IOC has to connect again: the PVs are INVALID meanwhile. asyn connects
   again at once, and after a connect that fails (the board still starting) every 20 s; against
   the simulator (T36) a board gone for 5 s left the IOC 21 s without readings, gone for 30 s
   41 s. Seen on the board on 2026-12-08, one run: 21.0 s after a reset (`STATUS.md`, P86).
   **Send back** how long it took until
   `VACOPTA:expansion:get` was valid again (`camonitor` time stamps).
7. **Changing over to Ethernet** (or back to USB). The port file opens the board over Ethernet
   since 2026-12-08; a pull of T34 or later needs no build on the rack server (nothing the build
   compiles changed since 2026-11-21, the databases are read from `EPICS/Db`; seen on the rack
   server on 2026-12-08: no build after the pull), only the hosts line. The board's address file and
   the hosts line: section 3, "The vacuum Opta on Ethernet: its name and its address". Before the
   IOC starts, reading only, on the rack server:

   ```bash
   ping -c 3 opta-0
   ```

   3 answers. Then start the IOC and run the `caget` line of step 2: the same values as there.
   Over Ethernet, after a board that was gone (a connect refused) is back, the IOC reads it
   again within asyn's next attempt, at most about 21 s later (20 s between attempts and a poll;
   step 6, measured against the simulator); after a board that only stayed silent, within a
   second of its first answer. To go back to USB, the port file's comment says which lines
   change; step 1 then holds for the device name.
8. **Send back** the `camonitor` log and anything the board's lamps showed that the GUI did not.

### The vacuum start sequence (T39): the first run, one Start for four requests

Since T39 the rack IOC holds the records of a sequence that starts the vacuum system
(`SEQ-VACSTART:*`, `sequence.db`), run by the service `mist2seq` (`sequences/README.md`,
`docs/emulation/SEQUENCE.md`). **The sequence has never run on hardware**: it was tested
against the simulators only. What was seen on hardware is what it builds on: on 2026-12-09
every request of the cart was acknowledged by the real TIC, on and off (the start by hand in
the sequence's order, and the shut-down the same day); **the IOC's three refusals ("Refused:
backing not on", "Refused: turbopump runs", "Refused: APG > 1e-2 torr") have not been seen on
hardware.** Every pressure and time limit of the steps is ASSUMED (SEQUENCE.md section 4).
**It is not protection**: it presses the same buttons as the operator; when it stops it
switches nothing, and what runs keeps running.

The procedure has three steps (install, a start refused, the run). **The run is one press of
Start, after which the sequence writes all its requests by itself**, each when the condition
before it holds; only Abort stands between the operator and the next request. There is no mode
in which it waits for the operator before each request. **The owner's word for the run covers
four requests to real equipment:** the backing pump's start (`TIC:backing:start:set`), the foreline valve's opening (`VALVE:s1:set`), the cart turbopump's start (`TIC:turbo:start:set`) and, after the operator's Done, the AIM's switch-on (`TIC:gauge2:on:set`). Steps 2 and 3 each need the owner's word. Reading is free. The cart in view, someone at
the cart who can stop a pump by hand. Pull first (`git pull --rebase origin emulated-iocs`).

1. **Install the service, nothing switched** (the commands of `sequences/README.md`, "On the
   rack server"; they need `sudo`: the owner runs them). Its unit tests run there as part of it.
   Then, reading only:

   ```bash
   caget SEQ-VACSTART:service:get SEQ-VACSTART:state:get SEQ-VACSTART:steps:get SEQ-VACSTART:s1:name SEQ-VACSTART:s9:name
   ```

   You should see `1`, `idle`, `9`, "Backing pump on", "AIM on". **Send back** the output and
   the service's first lines (`journalctl -u mist2seq -n 30`). The IOC must have been started
   after the pull (the records are new in `st.cmd`): with the pumps running that restart needs
   the owner's word (section 4).
2. **A start refused, nothing sent** (needs the owner's word, though nothing should switch:
   it is the first write to the sequence on hardware). With the cart running, press Start on the
   card "Vacuum start" of the page "Vacuum and gas" and confirm. You should see the state stay
   as it was and the reason "start refused: backing pump not off (TIC:backing:start:get reads
   run)", and nothing on the cart change. **Send back** the reason as shown.
3. **The run**, from rest (both cart pumps off, the AIM off, the foreline valve closed, the vent
   valve closed), only when the owner says so. Keep a log from before the start:

   ```bash
   camonitor SEQ-VACSTART:state:get SEQ-VACSTART:step:get SEQ-VACSTART:step:name SEQ-VACSTART:reason:get TIC:backing:start:set TIC:backing:state:get TIC:turbo:start:set TIC:turbo:start:reason TIC:turbo:state:get TIC:turbo:atspeed:get VALVE:s1:set VALVE:s1:position:get PRESSURE:foreline:getpressure TIC:gauge1:getpressure TIC:gauge2:on:set TIC:gauge2:on:get TIC:gauge2:on:reason
   ```

   and the service's log (`journalctl -u mist2seq -f`), each into a file in a folder outside the
   repository (the repository is public). Press Start, confirm: **the owner's word for this
   press covers all four requests** (backing pump, foreline valve, cart turbopump, and after
   Done the AIM). The sequence then goes on by itself from step to step, each request only when
   the condition before it holds, without asking again: watch each one, and **press Abort (or stop a pump by hand) at the first thing that looks wrong**; an
   abort switches nothing, so what is to be stopped is stopped by hand after it. At step 7 it
   waits for the operator: start the big turbopump at its controller, as on 2026-12-09, then
   press Done. A step that runs past its time limit stops the sequence ("stopped", MAJOR, with
   the step and the values read): that is expected possible on the first run, since the limits
   are ASSUMED. **Send back** both logs, how long each step took, and anything the cart did
   that the GUI did not show.
4. **After a stop or an abort** the sequence stays "stopped" (MAJOR) or "aborted" and the page
   "Vacuum and gas" shows the alarm. First stop by hand what is to be stopped; then press
   **Clear** on the card (it asks nothing and switches nothing): the sequence reads idle and the
   alarm is gone. A clear after "done" puts the finished run away the same way.
5. **After the run** nothing is undone by the sequence: the shut-down is by hand, in the order
   of 2026-12-09 (section 4, "The TIC cart's pumps and the AIM from the IOC", step 9). There is
   no shut-down sequence.

### A USB plug pulled and put back (T41)

**What it shows:** whether the running rack IOC reads a serial device again by itself after its
USB adapter dropped off the bus and came back, as a spark can make it (`STATUS.md`, P94). In the
emulation (`emulation/devtest/usb_dropout`, a pseudo-terminal in place of the adapter) the TIC,
which the IOC asks every second, was valid again 0.8 to 16.4 s after its return; the NT 20, which
the IOC only listens to, came back 17.6 to 26.1 s after its return since T41 (the database closes
and opens a silent port), and never before. That a pulled USB adapter behaves as the
pseudo-terminal did is the assumption this test checks.

**Rules for this test.** Nothing pumping and nothing under voltage (the TIC's pumps stopped, the
NT 20's pump standing). **Each pull and each return of a plug is the owner's step and needs his
word each time.** Everybody else only reads. The IOC must be the one with T41's database (a
pull and a restart before, the restart on the owner's word as always). Pull the **USB plug** of
the adapter (the computer's side), not the RS-232 side: that is the case a spark makes. Put it
back into the **same socket** (the names are by socket). Two adapters, one after the other: the
TIC's (a port the IOC asks) and the NT 20's (a port it only listens to). Nothing is written
into the repository but the summary in `STATUS.md`; the logs stay in the lab's folder outside
it.

**Who reads what.** The lab session works on the lab computer and has no access to the rack
server: it reads Channel Access only, `camonitor` and `caget`. What is read on the rack server
(the device names, the IOC's process, its CPU and descriptors, the IOC's own window) is the
owner's, and it is one command before the first pull and one paste after the last return:
`EPICS/ioc/host/plug-watch.sh` (since T43; `EPICS/ioc/host/README.md`).

**Whose clock.** `camonitor` prints with each value the time stamp the IOC gave it when it
processed the record: the rack server's clock, not the lab computer's. Seen in the emulation
(2026-12-12, `emulation/devtest/usb_dropout/measure_cnct.py`): with `-t sc` camonitor prints the
IOC's stamp and, in brackets, the time it received the value, and a value processed before
camonitor connected shows its own older stamp. The watch prints the rack server's clock as
well, and both print UTC (camonitor in the pvServer container prints UTC, seen 2026-11-25). So
**the seconds from a return to the first valid reading are the first valid time stamp in
`camonitor` minus the watch's "back" time**, and the lab computer's clock does not enter. Not
seen: two computers with different clocks (in the emulation all containers read one clock).
Two values do not date their own change (seen in the emulation): the NT 20's numbers keep the
stamp of their last record when they turn INVALID (the time of that is the stamp of
`TURBO1:int:reopens` counting up, or of `TURBO1:age:get` reaching 21), and
`TURBO1:int:port.CNCT` has no stamp (`<undefined>`): only the time in brackets, the lab
computer's, dates it.

1. **Before, the owner, on the rack server** (reading only). Pull first (`git pull`; a pull
   alone changes nothing that runs). In the IOC's `tmux` session open a second window
   (Ctrl-b c; Ctrl-b 0 is the IOC's window again, Ctrl-b 1 this one) and start the watch, as the
   user that runs the IOC, with the two names the IOC opens (the lines `TIC` and `NT20_1` of
   `EPICS/ioc/iocBoot/iocRack/ports.real.cmd`) and a file in your lab folder outside the
   repository:

   ```bash
   rfq-dip-epics/EPICS/ioc/host/plug-watch.sh <the TIC's device> <the NT 20's device> | tee -i <your lab folder>/plug-watch.txt
   ```

   It prints the node each name points to (`/dev/ttyUSB<n>`), the IOC's process number and
   open descriptors, then every 30 s the IOC's CPU ticks of those 30 s (100 ticks are one
   second of CPU), and a line with the time whenever a name goes away or is back. Leave it
   running to the end.
2. **Before, the lab session, on the lab computer:** one `camonitor` per adapter, each in a
   window of its own and kept to the end, each into a file in the lab's folder outside the
   repository. Each under `timeout 3600` in the container, so that none outlives the test by
   more than the hour (a `camonitor` outlives its `docker exec`: the note in "The TIC cart's
   pumps and the AIM from the IOC: the first start (T32)" above); after the test look for one
   left over there and stop it. For the TIC:

   ```bash
   docker exec mist2ras-pvserver-1 timeout 3600 /epics/base/bin/linux-x86_64/camonitor TIC:gauge1:getpressure TIC:turbo:state:get
   ```

   for the NT 20 (`-t sc`: the time in brackets dates `TURBO1:int:port.CNCT`, the asyn port's
   state, "Disconnect" when the database closes it and "Connect" when asyn has opened the name
   again):

   ```bash
   docker exec mist2ras-pvserver-1 timeout 3600 /epics/base/bin/linux-x86_64/camonitor -t sc TURBO1:age:get TURBO1:nt20:CRC:get TURBO1:int:reopens TURBO1:int:port.CNCT
   ```

3. **[owner's word] The owner pulls the TIC's USB plug** and leaves it out for 60 s. The watch
   prints the time the name went. Expected in `camonitor`: the TIC's values turn INVALID within
   a second or two, with a new stamp (in the emulation 0.6 s; up to 6 s when requests were
   queued, T41). The IOC's window shows a few lines (`Can't open`, `not connected`).
4. **[owner's word] The owner puts the plug back** into the same socket. The watch prints the
   time the name is back and its node, possibly another `ttyUSB<n>`. The lab session notes the
   first time stamp without INVALID in `camonitor`. Expected: within about 21 s.
5. **Two minutes later, the NT 20's adapter**, steps 3 and 4 again with its plug. Expected while
   it is out: `TURBO1:age:get` rises second by second and is never reset (HIGH MAJOR from 20),
   the NT 20's numbers turn INVALID at about 20 s (in the emulation at 21 s, with the first
   closing), `TURBO1:int:reopens` counts up by one at 21 s and then every 30 s, and
   `TURBO1:int:port.CNCT` reads "Disconnect" from the first closing on (with the device there a
   closing is "Disconnect" and "Connect" within a second; away it stays "Disconnect"). After the
   return: "Connect" when asyn opens the name again (every 20 s), then `TURBO1:age:get` back
   near 0 and a valid `TURBO1:nt20:CRC:get`; the lab session notes that time stamp. Expected:
   within about 40 s (asyn's next opening and the next record, every 8 to 10 s).
6. **After, the owner:** two minutes after the last return, Ctrl-C in the watch's window. It
   prints a summary of 25 lines or fewer (per name the node before and after, when it went,
   when it came back, how long it was away; the IOC's process number and descriptors at the
   start and at the end; the CPU ticks per 30 s with both there and with one away): **paste it
   to the lab session.** The lines of the IOC's own window since the first pull follow at
   leisure, into the lab folder:

   ```bash
   tmux capture-pane -p -S - -t ioc:0 > <your lab folder>/ioc-window.txt
   ```

7. **The lab session** works out, per adapter, the seconds from the watch's "back" time to the
   first valid time stamp in its `camonitor`, and writes the result into `STATUS.md`.
8. **If a device is not back after two minutes:** do not restart the IOC without the owner's
   word. The lab session reads `caget TURBO1:age:get TURBO1:int:reopens TURBO1:int:port.CNCT`
   or the TIC's values (with the `docker exec` above), the owner looks at the watch's window
   (is the name there, on which node) and the IOC's last lines; report them, that is the result.

**What I need back, in `STATUS.md` with the date and "seen on hardware":** per adapter the
`ttyUSB` number before and after, the seconds from the plug's return to the first valid
reading (or that it did not come), the IOC's log lines while the plug was out and after (the
number, and the text of the kinds that came), `TURBO1:age:get`, `TURBO1:int:reopens` and
`TURBO1:int:port.CNCT` over the time, the IOC's CPU ticks over 30 s with the device there and
away, and the descriptor count before and after. The watch's summary holds the first, the CPU
and the descriptors; `camonitor` the times of the values; the IOC's window the log lines.

## 5. First high voltage

Only when `caget -a interlock_open` shows 0 without alarm and the limits are yours, and only
with IBA's contact on the vacuum Opta's I8 in place of the wire that bridges it to the supply
plus since 2026-12-09 (while the wire is there, the 0 says nothing about IBA's interlock system;
"The interlock: IBA's contact on the vacuum Opta's I8", section 4). One supply at a time, wait 5 s
after its first answer (P29):

```bash
caput AU-20P7-3:voltage:setpoint 100
```

```bash
caput AU-20P7-3:SetToggleOutput 1
```

Compare `AU-20P7-3:voltage:read` and `:current:read` with the front panel, then
`caput AU-20P7-3:SetToggleOutput 0`. Open the interlock with an output on (IBA's contact on
the vacuum Opta's I8, once it is wired in place of the bridging wire): the output must go off
and stay off after the interlock is good again. All four AU off at once: `caput AU:alloff:set 1`.

## 6. Loop service, GUI, logger

- **Loop service:** it needs Python 3.8 or later, which an old 32-bit Linux will not have
  (`python3 --version`). Then run it on the rack server instead: the commands of
  `loops/README.md`, "On the platform computer", there, with the platform computer's address
  in place of `127.0.0.1` in `loops/systemd/mist2loop.service` (`EPICS_CA_ADDR_LIST`). It
  only talks to the platform IOC over the network, and the IOC holds the loop in MANUAL by
  itself while it does not hear the service. Its unit tests pass on the Python 3.14 of 26.04;
  the installation is not tried on a real computer. Check `caget LOOP-DIS:service:get` (1). A start is always MANUAL. Leave
  `LOOP-DIS:mode:setpoint` there until TDK and REK are checked by hand: the gains come from
  the model (A32), tuning is `LOOP.md` section 7.
- **GUI**, on any Linux or WSL2 with Docker Engine. On Ubuntu 26.04 Docker comes from Ubuntu's
  own packages: `sudo apt install docker.io docker-compose-v2 docker-buildx make`, then
  `sudo usermod -aG docker "$USER"` and log in again (not tried on 26.04):

  ```bash
  cd rfq-dip-epics && git submodule update --init && cp RAS/mist2/env.template RAS/mist2/.env
  ```

  In `RAS/mist2/.env` set `EPICS_CA_ADDR_LIST="<rack IP> <platform IP>"`, then
  `make -C RAS/mist2 dev-up` (15 minutes the first time) and open <http://localhost:3000/>.
  Seen on 26.04.1 by the lab session (2026-11-25): `docker-buildx` is only suggested by
  `docker.io`, and the GUI's Compose file builds with `additional_contexts`, so it is in the
  command above (whether the build works without it was not tried); and a new group takes
  effect only after a new login.
  Not tried with IOCs on another computer.
- **Logger:** not needed on the first day. Its home is the main lab computer (Ubuntu, the
  largest disk), as long as that computer stays on whenever the IOCs are on: switch its
  automatic suspend off. `make -C logger up` there, with the same address list and new
  passwords in `logger/.env` (`LOGGER.md` sections 9 and 10).

## 7. What I need back

The probe's output with reply times, `ls -l /dev/serial/by-id/` of both computers,
`lsb_release -a`, both IOC logs, the NT 20's record (`TURBO1:raw:get.VAL$`), your `ports.real.cmd` files, and
every reply that did not match.

Not there yet: udev names for the devices without a serial number (they are named by socket), a start of the IOCs at boot
(systemd), and the one-hour acceptance run of the CO-U32 (`plan/CO-U32_driver_brief.md`).
