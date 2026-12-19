# T35: Ethernet for the vacuum Opta, a TCP server beside USB

You are an implementation engineer on the MIST-2 ion source control system. First line of your
final report: `MODEL: <the exact model ID you are running as>`.

# Setup
- Worktree `/home/daniel/code/rfq-dip-epics/.claude/worktrees/t35`, branch `emu/t35-vacuum-opta-tcp`
  (created by the lead from `emulated-iocs` with T33 merged). Work only there. Commit early and
  often; trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never push.
- You may edit `AVR/devices/VacuumOpta/`, `AVR/tools/` (only if the compile needs it) and
  `.gitignore`. Not `docs/emulation/STATUS.md`, `CLAUDE.md`, `plan/`, `EPICS/`, `emulation/`,
  `RAS/` (another engineer works there), and not `AVR/libcom1` (if you think it must change,
  stop and report).
- No sudo. Do not start the emulation. Containers of your own with `--rm`; leave none running.
- The repository is public. **Nothing of the lab's network goes into a tracked file: no
  address, no host name.** Examples use the documentation range `192.0.2.x`.
- The owner's name, e-mail address and the project's name go into no request to an outside
  service.

# The owner's word
2026-12-08, relayed by the lab session: "Ethernet in prod with USB to bring up." The firmware
of T33 (USB only, merged, never run on a board) is what he flashes first. This task adds the
TCP side to the same firmware. It will be flashed later, and it will then hold the foreline
valve and the turbopump's run contact for weeks: a fault here closes valves or, worse, makes
the box stop answering.

# Read first
- `AVR/devices/VacuumOpta/` as merged (README, `vacuum_device.hpp`, `VacuumOpta.ino`, `tests/`).
- `AVR/libcom1/README.md` (the transport is two functions; over TCP a reply and its line feed
  go out in ONE write) and `AVR/libcom1/examples/EthernetExample` (compiled, never run).
- The core's source in the image `mist2-arduino:dev` (arduino:mbed_opta 4.6.0): `libraries/Ethernet`,
  `libraries/SocketWrapper`. You reported on 2026-12-08: `Ethernet.begin()` waits for the link
  up to a timeout of 60 s by default; `EthernetClient::write()` waits up to the socket timeout,
  1.5 s by default; reads come from a buffer filled by a thread; `accept()` does not wait.
- `docs/emulation/STATUS.md`: answer 80, question 30 f, the decisions of T33, P82.

# Decisions (D)
- E1 **Both transports in one firmware, at the same time.** USB exactly as today. A line is
  answered on the transport, and the client, it came from. The rules of the device
  (`vacuum_device.hpp`: channels, refusals, the expansion, D1 to D9 of T33) do not change, and
  the channel map does not change by one character. A valid command on any transport counts
  for `IOC_TIMEOUT_MS`.
- E2 **The network's settings come from a file that git ignores**, beside the sketch
  (`network_local.h`), with a tracked example (`network_local.h.example`, addresses from
  `192.0.2.x`). Fixed address, mask, optional gateway, port (default 5025). No DHCP. The MAC
  address is the board's own. **Without the file (`__has_include`), the build starts no network
  code at all** and behaves as T33's firmware; say how one sees from outside which build runs
  without changing the identity line's format or the channel list (the IOC parses both).
- E3 **Nothing in the loop may wait.** While the Opta holds relays, no call of the network
  side may keep a pass of `loop()` longer than a bound you name and justify from the source,
  well under `EXPANSION_LOST_MS` (1 s), and far under the watchdog. That covers: the start
  with no cable, a cable plugged in later (it must then work without a restart of the Opta),
  a cable pulled while a client is connected, a client that stops reading, a client that
  vanishes without closing. Give file and line of the core for each call you rely on; what
  the source cannot show (the precompiled mbed part) is NOT KNOWN and gets a step of the bench
  test. If bounded calls turn out impossible in the loop, do not build a second thread on
  your own: stop and report the finding with the options.
- E4 **Clients:** `TCP_CLIENTS = 2` at a time (the IOC and one probe), each with its own line
  buffer. A new connection while both places are taken replaces the client that has been
  silent longest (the IOC polls twice a second, so a dead IOC socket is the one replaced).
  A reply that cannot be written is dropped and that client is closed; the relays are not
  touched by any of this.
- E5 A lost link, a closed client, a pulled cable: **no relay changes** (D2 of T33).
- E6 Lines end with LF; a CR before it is ignored (as on USB today, check). A reply and its LF
  in one write.
- E7 No password, by the protocol: say so in the README in one plain sentence, with what
  follows (whoever reaches the port can switch the relays; a private network).
- E8 Keep what is board-specific small. The part that decides (which transport and client a
  line came from, the client places, the replacement rule, the line buffers, dropped replies)
  goes into a header without Arduino types, tested on a PC against fakes, as
  `vacuum_device.hpp` is.

# Deliver (R)
- R1 The sketch with both transports; `network_local.h.example`; `.gitignore` entry.
- R2 PC tests for E1, E4, E5, E6 and the bounds of E3 as far as a fake can show them (a write
  that fails, a client that never reads, 3 and more connections, lines split over many reads,
  two clients' lines interleaved byte by byte, USB and TCP at once), the replayed conversation
  over each transport with the same replies, random input on all at once. Each property seen
  failing once by a changed line (name the line and the test). The existing tests still pass
  unchanged in what they check.
- R3 Compiles in the container, without warning of the sketch's own files: without
  `network_local.h` and with it (use a copy of the sketch folder outside the tree for the
  second, so that no address file is left in the worktree). Flash and RAM of both.
- R4 README: a section "Ethernet": making the address file from the example and why it is not
  in the repository; flashing as before; **the bench test, with nothing wired to the relays
  and USB still plugged in**: the address answers a ping, the identity over TCP, relays on
  (unloaded) then the cable pulled for 10 s (the relays must stay, `e1` must stay 1: this is
  P82), the cable back, a client closed and opened again, two clients, a third, a client that
  is killed. Each step: what to do, what must be seen, what to send back. The probe
  `vacuum_opta_probe.py` learns a `host:port` argument and stays read-only.
- R5 For the IOC's side (not yours to edit): the one line of the port file as it would read
  with a host name, and anything asyn needs for a reconnect after the Opta restarts.
- R6 The text for the lead's STATUS.md: done, assumptions, NOT KNOWN, questions.

# Rules
Do not invent facts: every statement on the core's behaviour has file and line, or is NOT
KNOWN. Verify each claim yourself (command, exit code, the line that shows it), finish every
run before you report. Report format as T33's: BRANCH, BUILT, VERIFIED, ASSUMED, NOT KNOWN,
NOT VERIFIED, QUESTIONS FOR THE OWNER, NEEDS THE LEAD.
