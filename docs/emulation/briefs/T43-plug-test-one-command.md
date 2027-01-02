# T43: the plug test's readings on the rack server in one command

Read first: `CLAUDE.md` (the owner's rules), `docs/emulation/LAB-SETUP.md`, section "A USB plug
pulled and put back (T41)", `docs/emulation/DESIGN.md`, section "The serial ports after a USB
dropout (T41)", `emulation/devtest/usb_dropout/` (the test bed), `EPICS/ioc/host/README.md`.

## Why

T41's test on hardware (the owner pulls a USB plug and puts it back, with the rack IOC
running) asks for five readings per adapter on the rack server at set moments: `ls -l` of the
device names, the IOC's process number, its CPU ticks twice, its open descriptors, its log.
The text says the lab session reads them. **It cannot** (the lab session, 2026-12-12): it has no
access to the rack server; from the lab computer it reads `caget` and `camonitor` only. So the
five readings are the owner's pastes, in the right minute, while he also has the plug in his
hand. A test that depends on that gives a result nobody can trust.

## What to build

**E1. `EPICS/ioc/host/plug-watch.sh`**: one command the owner starts on the rack server before
the first pull and stops with Ctrl-C after the last return.

- POSIX `sh` (the rack server's `sh` is dash; test with `dash`), coreutils and `/proc` only. No
  Python, no `sudo`. **It only reads**: it opens no device, writes no file (the owner sends its
  output into a file outside the repository with `tee`), sends nothing anywhere.
- Arguments: one or more device names as the IOC opens them (the names in
  `ports.real.cmd`). **No device path, serial number, host name or address stands in the
  script or in a document: the repository is public.** The IOC's process: the one process named
  `mist2` (`run-ioc.sh` ends in `exec .../mist2 st.cmd`), or a process number given as an
  option. None or more than one found: say so in one line and go on without the process's
  numbers.
- While it runs: a line with the time when a name goes away, and when it is back and on which
  device node; the resolution of those times 0.5 s or better, stated in the script's header.
  The times are the rack server's clock, printed so that they can be compared with
  `camonitor`'s time stamps by eye (date and time of day).
- Every 30 s one line: the IOC's CPU ticks spent in those 30 s and its number of open
  descriptors.
- On Ctrl-C (and TERM) a summary short enough for one paste (25 lines or fewer): per name the
  node at the start, when it went, when it came back, for how long it was away, the node
  after; the IOC's process number at the start and at the end (a different number means it was
  restarted, say so); the descriptor count at the start and at the end; the CPU ticks per 30 s
  with every name there and with a name away. A name that never went away: said in so many
  words.
- Exit code 0 after a summary; a usage line and a code other than 0 without arguments.

**E2. Its test, in the emulation.** The device case `emulation/devtest/usb_dropout` has what is
needed: the IOC container with `sh`, the pseudo-terminal bridge (`away`, `back`, `state`) and a
running IOC. Add tests that start the script there against the test bed's names, let a device go
away and come back, stop the script with INT, and check the summary: the two times within one
second of the bridge's own, the node before and after, the process number, the descriptor
counts, the exit code; and the case of a name that never goes. The case takes eight minutes
today: do not add more than about a minute. Show yourself that the test can fail (one mutation
of the script that it must catch; say which and what failed).

**E3. Can the port's state be read over Channel Access?** `nt20_monitor.db` has the asyn record
`$(P):int:port`. Its source (`asynRecord.c`: `exceptCallback` calls `monitorStatus`) suggests
that its field `CNCT` posts a monitor when the port disconnects and connects. **Read from the
source by the lead, not seen.** See it in the test bed with `camonitor` from the tools
container: what does `TURBO1:int:port.CNCT` show when the device goes away, at each closing by
the database, and when it is back? If it shows the port's state, the lab session can read it
from the lab computer, and the section's watch line for the NT 20 gets it. If not, say what it
showed and leave it out.

**E4. The section in `LAB-SETUP.md` written again by who reads what.** Its title stays (the
lab's handover names it). Keep the rules paragraph (nothing pumping, nothing under voltage, each
pull and each return the owner's hand and his word each time), the step "not back after two
minutes" and the list of what is needed back.

- **The lab session, from the lab computer:** `camonitor` and `caget` only. The lab computer has
  no EPICS of its own; the document's way is `docker exec mist2ras-pvserver-1
  /epics/base/bin/linux-x86_64/camonitor ...` (search the document for it and say it the same
  way). It notes the time stamps: when the values turned INVALID, when the first valid one came.
- **The owner, on the rack server:** before the first pull, the watch in a second window of
  `tmux`, one command in a fenced `bash` block (with `tee` into a file in his lab folder
  outside the repository; write the name as a placeholder he fills in). Then his hands: pull,
  60 s, return. After the last return and two minutes: Ctrl-C and the summary pasted to the lab
  session, and the lines of the IOC's own window since the first pull, copied at leisure.
- **The seconds from the return to the first valid reading** are then the first valid time
  stamp in `camonitor` minus the watch's "back" time. Both would be the rack server's clock if
  the records' time stamps are the IOC's, so that the lab computer's clock does not enter.
  **Check that in the emulation before you write it** (the time stamp `camonitor` prints
  against the IOC container's clock and the tools container's); write only what you saw.
- Nothing in the text may read as if the lab session could log in to the rack server.

**E5. `EPICS/ioc/host/README.md`:** a paragraph for the script, in the style of the others.

## What not to do

- No PV new, renamed or removed; no change to a database, a protocol file or a port file. If
  E3 seems to need one, stop and say so.
- `docs/emulation/STATUS.md` and `PLAN.md` are the lead's: hand back what should stand there.
- No `make -C emulation test` and no GUI check: nothing they cover changes. Device cases run on
  their own network without the lock (`emulation/devtest/run.sh emulation/devtest/usb_dropout`).
- No push, no pull request, nothing on `master`, no `sudo`. Small commits on your branch, each
  message ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Do not invent: what you did not see, say that you did not see.

## Acceptance (run each yourself; the lead runs them again)

1. `emulation/devtest/run.sh emulation/devtest/usb_dropout`: the six tests of T41 and yours pass,
   twice. The time the case takes, before and after.
2. `dash -n EPICS/ioc/host/plug-watch.sh`, and the script run by `dash` in the test.
3. The mutation of E2: which, and what failed.
4. The summary of one run in the test bed, pasted into your report (not into the repository).
5. What E3 showed, with the `camonitor` lines in your report.
6. `python plan/build.py` (through `make -C emulation plan-check`, under the lock:
   `flock /tmp/mist2emu.lock make -C emulation plan-check`) still without a warning, if you
   touched anything it reads.
7. `git status` clean on your branch; the list of commits.

## Where

Worktree `.claude/worktrees/t43`, branch `emu/t43-plug-watch`, made by the lead from the work
branch's head. The Docker images exist (`mist2-ioc:dev`, `mist2-tools:dev`). Another engineer
(T42) uses the lock for long runs today: a wait for it is not a fault.
