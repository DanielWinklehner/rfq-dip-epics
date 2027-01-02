# Sequences: the start of the vacuum system (T39)

**The sequence has never run on hardware.** It was built and tested against the simulators of
the emulation only. Every step of it switches real equipment in the lab (the TIC cart's backing
pump and turbopump, the foreline valve, the AIM). Its first run there is in
[`LAB-SETUP.md`](LAB-SETUP.md), "The vacuum start sequence (T39)": three steps of the procedure (install, a
start refused, the run). In the run there is ONE press of Start, after which the sequence writes
all its requests by itself, each when the condition before it holds, with only Abort between
the operator and the next request. There is no mode in which it waits for the operator before
each request: one word of the owner for the run covers four requests to real equipment,
the backing pump's start (`TIC:backing:start:set`), the foreline valve's opening (`VALVE:s1:set`), the cart turbopump's start (`TIC:turbo:start:set`) and, after the operator's Done, the AIM's switch-on (`TIC:gauge2:on:set`).

**A sequence is not protection.** It is a convenience that presses the operator's buttons in
order: it writes the same request records as the GUI's buttons, so every refusal of the IOC
stays in force (no turbopump start without the backing pump On, no AIM above 1e-2 torr,
`tic_control.db`), and it adds none of its own beyond its conditions. When it stops it switches
nothing. Nothing in it replaces the interlock or the operator's eyes on the cart.

## 1. What it is, and what it is not

The owner, 2026-12-09 (answer 94): "I would like to have an automated start (except for the big
TP, of course, there you can tell me to start it manually when it is time), but the roughing,
the cart TP, the valve, the gauges, that should all be one sequence in the CS". His order of
2026-11-25 (answer 69): "Backing on - Foreline valve open - little turbo on - big turbo on",
because "Otherwise the inrush from opening the foreline valve will overwhelm the little turbo".

| It is | It is not |
|---|---|
| A list of steps in a file (`sequences/config/mist2.yaml`), run by a small Python service (`sequences/mist2seq`) | A program in the IOC: the IOC holds only the records (`EPICS/Db/sequence.db`) |
| A start from step 1, only from rest (both cart pumps off, the AIM off, the foreline valve closed and agreeing, the vent valve's request closed, the relay expansion found) | A resume, a skip of steps already done, or a start of a system partly running (question 35 c: refused, the lead's assumption) |
| A stop where it is, with the reason, switching nothing | An automatic shut-down or a way back (question 35 b: the lead's assumption) |
| The prompt "Start big turbopump at its controller", ended by the operator's done | A start of the big turbopump: no step writes `TURBO1:start:set` (the owner starts it at its controller; a unit test checks the file) |
| The start only | A shut-down sequence (question 35 d; not asked for) |

**What has been seen on hardware** (the lab session, 2026-12-09; the IOC's time stamps): every
request of the cart has been acknowledged by the real TIC, on and off. The start was run by hand
through the rack IOC in the order of this sequence (the table in section 4). In the shut-down the
same day: `TIC:gauge2:on:set` off at 14:39:05, "Acknowledged", the state Off 0.6 s later; the big
turbopump off by the owner's hand at its controller; `VALVE:s1:set` 0, closed-end switch, position
closed and "agrees" after 0.26 s; `TIC:turbo:start:set` stop, sent after the valve read closed,
"Acknowledged", Braking after 1.8 s, Stopped after 12 min 4 s; `TIC:backing:start:set` stop
11 min 30 s after the turbopump's, "Acknowledged", Off after 1.7 s. **The IOC's three refusals
have not been seen on hardware**, and **the sequence itself has never run there.**

## 2. How it runs

```
 GUI (card "Vacuum start", its window) ──CA──►  rack IOC: SEQ-VACSTART:*  (sequence.db)
                                                    ▲ requests, state, steps
                                                    │ CA (monitors, writes)
                       sequences/mist2seq  ─────────┘
                       (systemd on the rack server; Compose service seq .41 in the emulation)
                                │ CA: the requests of its steps (put with completion)
                                ▼
            TIC:backing:start:set  VALVE:s1:set  TIC:turbo:start:set  TIC:gauge2:on:set
```

- **One process**, a Channel Access client of the rack IOC, which waits for nobody at its start.
  It may hold several sequences (one today). Every PV it names and its own records are watched
  by monitors; it decides every 0.2 s (`period_s`).
- **A start** is taken only from idle, done, stopped or aborted, only when every PV the sequence
  names is connected and not INVALID and every precondition holds. Otherwise the request is
  cleared and `reason:get` names the first thing that fails ("start refused: backing pump not
  off (TIC:backing:start:get reads run)"). A start always begins at step 1.
- **A step** may write one request (`put`, written once, with completion: the same record the
  GUI's button writes), then wait for conditions (`until`), or for the operator's done
  (`confirm`), or both (whichever first), within its time limit (`limit`, from the step's
  beginning). A condition holds only on a PV that is connected and not INVALID. After a `put`
  the request must read the written value without alarm within `accept_s` (2 s): that is how a
  refusal of the IOC shows (the request falls back at once and its `:reason` says why), and
  how an unanswered command shows (the request INVALID).
- **keep**: once a step is done its kept conditions (`keep: true` = its `until`; or a list of
  its own) must hold until the sequence ends; failing for longer than `keep_grace_s` (5 s, so
  that one INVALID sample of a gauge does not stop it) stops it.
- **What stops it:** a step's time limit; a kept condition lost for longer than 5 s; a request
  not accepted (with the PV and the words of the request's reason record where the step names
  one); a request that could not be sent; its own records lost; and the operator's abort. In
  every case the service **switches nothing**: it stops sending, the state is "stopped"
  (MAJOR) or "aborted", the reason says which step and why, and what runs keeps running.
  After "done" the service watches nothing.
- **What a stop leaves, and how it is put away:** "stopped" stays MAJOR, with its reason, until
  the operator acts, and the page "Vacuum and gas" and the Overview show the alarm meanwhile.
  What runs is stopped by hand if needed; then **Clear** (`:clear:set`) puts the ended run away:
  taken only from done, stopped or aborted (also after a service restart that stopped a run),
  the state becomes idle without alarm, the step 0, the steps pending, the wait "nothing", the
  time and limit 0, the reason "none", and the log says "cleared by the operator (was stopped:
  <the reason>)". It switches nothing and writes to no device. While the sequence runs or waits
  a clear is not taken and changes nothing. A start from done, stopped or aborted needs no
  clear before it.
- **The service writes** only the `put`s of its steps and its own records, never a request a
  second time, never again after a stop. Every write and every decision is a line in its log
  with the time, the step, the PV, the value and the outcome (journald on the rack server,
  `docker logs mist2emu-seq-1` in the emulation). P93 is the reason: until now a write left no
  trace; the sequence's own writes now do (a write from the GUI still does not).
- **SIGTERM** (`systemctl stop`, `docker stop`) ends a running sequence as an abort does
  ("aborted", reason "service stopped at step N ..."). A **killed** service: the IOC shows
  "no service" (MAJOR) within the watchdog time (3 s; seen 3.0 s in the device case) and clears
  every request; a new service then marks the sequence "stopped" ("service restarted while step
  N ran") and does not go on by itself.

## 3. The configuration file

`sequences/config/mist2.yaml`, the same file for the emulation and the rack server. Every key
is known: an unknown key, a missing one or a value of the wrong kind refuses the whole file at
the service's start, with its place ("sequences[0].steps[2]: unknown key 'untill'"), before
anything connects (`python -m mist2seq --check --config config/mist2.yaml` checks a file and
prints the steps).

| Key | Meaning |
|---|---|
| `period_s` | the service's cycle, s |
| `accept_s` | seconds a step's request may take to read the written value without alarm |
| `keep_grace_s` | seconds a kept condition may fail before the sequence stops |
| `sequences` | list; each with `prefix` (of its records), `title`, `preconditions`, `steps` (at most 12: the slots of `sequence.db`) |
| precondition | `{pv, op, value, text}`: `text` is the reason's words when it does not hold |
| step `name` | at most 39 characters (a stringin record) |
| step `put` | `{pv, value}`: one request, written once with completion |
| step `reason` | the request's reason record, quoted in a stop (only with `put`) |
| step `until` | a list of conditions `{pv, op, value}`, all must hold |
| step `confirm` | `true`: the operator's done ends the step (with `until`: whichever first) |
| step `limit` | seconds from the step's beginning; required for every wait |
| step `keep` | `true` (its `until`) or a list of conditions, held until the end |

Operators: `<`, `<=`, `>`, `>=`, `==`, `!=`. A text value compares with the record's state
string (`==`, `!=` only: `{pv: "TIC:backing:state:get", op: "==", value: "On"}`), a number with
the value. Quote `"on"`, `"off"`, `"yes"`, `"no"`: YAML reads them as booleans otherwise (a
boolean is refused).

## 4. The vacuum start (`SEQ-VACSTART`)

From the run by hand of 2026-12-09 (seen on hardware, the lab session; STATUS.md, "Seen on
hardware", and question 35). **Every pressure and every limit is ASSUMED**: the pressures are the
lab session's choice from the owner's run of 2026-11-25, which he left unchanged on 2026-12-09
("Go"); the limits are about three times what was seen. The pressures compared are the IOC's
records, all in torr: `PRESSURE:foreline:getpressure` (`vgc401.db`: the controller's unit,
Torr on the lab's VGC401 as seen, converted to torr; EGU torr) and `TIC:gauge1:getpressure` (the
APG, `tic.db`: the TIC's pascal / 133.322368; EGU torr).

Before step 1: `TIC:backing:start:get` stop, `TIC:turbo:start:get` stop, `TIC:gauge2:on:get`
off, `VALVE:s1:position:get` closed, `VALVE:s1:agree:get` agrees, `VALVE:s3:set` 0,
`VACOPTA:expansion:get` found; every PV below connected and not INVALID.

| # | Step | Request | Until | Limit | Kept | Seen on 2026-12-09 (by hand) |
|---|---|---|---|---|---|---|
| 1 | Backing pump on | `TIC:backing:start:set` 1 (reason `TIC:backing:start:reason`) | `TIC:backing:state:get` == On | 10 s | yes | "Acknowledged", On after 1.1 s |
| 2 | Foreline below 0.1 torr | | `PRESSURE:foreline:getpressure` < 0.1 | 12 min | | 4 min after the backing pump |
| 3 | Foreline valve open | `VALVE:s1:set` 1 | `VALVE:s1:position:get` == open | 10 s | yes | open and agreeing 0.4 s after the request |
| 4 | Foreline and cross below 5 torr | | foreline < 5 and `TIC:gauge1:getpressure` < 5 | 8 min | | 2 min 31 s after the valve (the pump's manual: critical backing pressure 8 mbar, 6 torr) |
| 5 | Cart turbopump on | `TIC:turbo:start:set` 1 (reason `TIC:turbo:start:reason`) | `TIC:turbo:atspeed:get` == at speed | 7 min | `TIC:turbo:start:get` == run | "Acknowledged", Accelerating after 2.5 s, at speed (95.7 %) after 2 min 11 s |
| 6 | Cross below 6e-3 torr | | APG < 6e-3 | 30 min | | 9 min 55 s after the turbopump's start |
| 7 | Start big turbopump at its controller | none | the operator's done | 30 min | | the owner started it some minutes after the call |
| 8 | Cross below 1e-4 torr | | APG < 1e-4 (its floor: 7.5e-5) | 10 min | | the floor 62 s after the pump took hold |
| 9 | AIM on | `TIC:gauge2:on:set` 1 (reason `TIC:gauge2:on:reason`) | `TIC:gauge2:on:get` == on | 30 s | | after the big turbopump: Striking 1 s, then On, held; before it (9.8e-3 torr) the TIC dropped it twice (P92) |

`accept_s` 2 s and `keep_grace_s` 5 s are the lead's ASSUMED values. Step 7 reads nothing of the
big turbopump: its contacts are not wired, and its speed record is INVALID while it stands
(T38). The AIM comes after the big turbopump because of P92; the IOC's own limit (1e-2 torr)
still applies. A kept condition is checked only while the sequence runs.

## 5. The records (`sequence.db`, prefix `SEQ-VACSTART`)

| PV | Type | What |
|---|---|---|
| `:start:set`, `:abort:set`, `:confirm:set`, `:clear:set` | bo | the operator's requests (1); cleared by the service when taken or refused, and by the IOC itself while the service is not alive |
| `:state:get` | mbbi | idle, running, waiting for the operator, done, stopped (MAJOR), aborted, no service (MAJOR) |
| `:step:get`, `:steps:get` | longin | the step that runs or ran last (from 1), and how many |
| `:step:name` | stringin | its name |
| `:wait:get` | lsi | what it waits for, in words (without values: it changes only when what it waits for changes); "nothing" while no step runs |
| `:elapsed:get`, `:limit:get` | ai | seconds in the step (whole seconds, while it runs), its limit (0: none) |
| `:reason:get` | lsi | why it refused, stopped or was aborted, with the step, the PV, the value read and the request's own reason; "none" after a start and before the first |
| `:switches:get` | lsi | one line per step that writes a request: shown in the start's confirmation |
| `:service:get` | calc | 1 while the service's counter `_count` changes within 3 s (macro `WATCHDOG`), else 0 (MAJOR) |
| `:s<N>:name`, `:s<N>:state:get` | stringin, mbbi | N = 1 to 12: each step's name ("" where fewer) and state: not used, pending, running, done, failed (MAJOR) |

The three long strings start with words (`INP` a constant: "nothing", "none", "not known: the
service has not written it") and the service never writes them empty: an empty long string
reaches the GUI as no value at all ("no connection"; seen in the GUI check). They are read in
full in the field `VAL$` (`caget -S SEQ-VACSTART:reason:get.VAL$`).
**Without the service the records do not lie:** `state:get` is worked out in the IOC (`_show`)
from the service's state and `service:get`, so it never reads running or waiting while the
service is not alive ("no service" instead); a slot's "running" reads "failed" then; `_dead`
and `_drop` clear every request. An aborted step goes back to "pending"; a stopped one is
"failed". Internal records start with `_`.

## 6. The GUI

The page "Vacuum and gas" shows the sequence as a card below its drawing; the Overview shows it
as a tag (state, step, step name); a click on the card's name opens its window. In both: the
state, the step with what it waits for and its time against its limit, the reason, every step
with its state; **Start** asks first and lists what the sequence switches (the record
`switches:get`); **Abort** asks nothing; **Clear** asks nothing and can be pressed only after an end (done,
stopped, aborted); **Done** shows only while the sequence waits for the
operator, with the step's name large beside it. Everything comes from the registry (class
`sequence`) and the records: no PV name and nothing of this one sequence is in the application's
sources.

## 7. The data logger

By the plan's rules (`LOGGER.md`): `state:get` (role `state`), `step:get` (longin), `step:name`,
`wait:get`, `reason:get`, `switches:get` (stringin, lsi), every slot's name and state and
`service:get` are events (on change, kept for ever); the four requests are set commands (a
start, an abort, a done, a clear each a `set` event, and its clearing a second one); `elapsed:get` and
`limit:get` are raw values (`elapsed` changes once a second while a step runs). Internal records
are not logged. One whole run of the vacuum start (worked out from the records and the
service's code, not counted in a logger's database): about 60 events (`state:get` 5:
running, waiting, running, done, and the idle before; `step:get` and `step:name` 9 each;
`wait:get` about 13, one per step and one per condition that comes true while others still
fail; the slots 18, running and done for each; the start and the done 2 each, set and
cleared; `reason:get` 1 at the start, cleared), and `elapsed:get` once a second while a step
runs (about an hour on 2026-12-09: some 3600 raw values, whatever the logger's own rules keep
of them). A stop or an abort adds the state, the reason and one slot. What the service decided
and wrote is in its own log, not in the logger.

## 8. Tests

| Command | What it proves |
|---|---|
| `python3 -m unittest discover -s sequences/tests -t sequences` | The file (the repository's is valid, in the owner's order, writes no request of the big turbopump; every kind of mistake refused with its place) and the engine with a fake Channel Access side and clock: the whole start, each request only when its condition holds, every kind of step, a time limit (not one cycle early), a kept condition lost longer and shorter than the grace, a request not accepted with the IOC's words, a request that never takes the value, an INVALID and a disconnected PV, abort, clear from each end (done, stopped, aborted, after a restart) and not while it runs or waits, done only while waiting, each precondition refusing a start, an INVALID or missing PV refusing it, a start while running, no resume after a stop, the service's restart in the middle, a request set before the service, its records lost, SIGTERM |
| `emulation/devtest/run.sh emulation/devtest/sequence` | `sequence.db` with the service over real Channel Access against soft records: the requests cleared without the service, `service:get`, the long strings, a refused start, a kill in a run ("no service", MAJOR, within the watchdog), the restart ("stopped"), the clear (idle, nothing written), SIGTERM ("aborted") |
| `make -C emulation test ARGS="emulation/tests/test_14_sequence.py"` | The full emulation: the whole start with the pressures forced step by step, each request reaching its simulator when its condition holds and not before, the prompt and done, a stop by the time limit of step 1 put away by a clear, a stop by the IOC's refusal with its words, a start refused while a pump runs, an abort, nothing written after a stop or an abort |
| `RAS/mist2/tools/gui-check.sh`, check 15 | The card, a start through the dialog, the prompt and done, a stop shown with its reason, then Clear (no dialog): the card idle and the page's tab as before the run |
