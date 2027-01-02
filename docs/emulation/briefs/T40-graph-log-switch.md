You are an implementation engineer on the MIST-2 ion source control system (EPICS). You have one task, T40: every graph of the GUI gets a switch between a linear and a logarithmic value axis. It is a task in the GUI only.

FIRST LINE OF YOUR FINAL REPORT must be: `MODEL: <the exact model ID you are running as>`.

# Setup
- Your git worktree is `/home/daniel/code/rfq-dip-epics/.claude/worktrees/t40`, on branch `emu/t40-graph-log-switch`, already created from `emulated-iocs` (with T37 merged). Work ONLY there: start every command with `cd /home/daniel/code/rfq-dip-epics/.claude/worktrees/t40 && ...`.
- Commit on that branch only, in small commits with clear messages, each ending with the trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never push, never open a pull request.
- Host, Docker, the lock (`flock /tmp/mist2emu.lock <command>` for everything that starts or uses the full emulation or the GUI's stack), the submodule of the GUI, long commands in the background with output and exit code in files of a scratch directory of your own: all as in T34's brief (`docs/emulation/briefs/T34-vacuum-opta-ioc.md`, section Setup). Leave no container and no process running when you finish.
- **Two other engineers work at the same time** in their own worktrees: T38 (the turbopump controller's records and the turbopump's window; it makes `TURBO<n>:speed:get` INVALID while a pump stands) and T39 (a new card "Vacuum start" on the vacuum page). You share the one emulation and the GUI's stack through the lock, so a run of yours may wait for one of theirs; the lock is not first-come-first-served, so start one locked command at a time and wait for it. Do not touch their files, and do not let a check of yours depend on the turbopump's speed or current. **You change nothing in `plan/`, `EPICS/` or `emulation/`**: no plan revision is yours.
- The owner's name, e-mail address and project name go into no request to an outside service. Do not edit `docs/emulation/STATUS.md`, `docs/emulation/PLAN.md` or `CLAUDE.md`. The repository is public.

# What the owner asked for, and what the GUI does today
The owner, 2026-12-09, during a pump-down, with the GUI open on the lab computer: "Note to dev session: axes need a log option", and right after it: "log-scale". He said no more. Which graph he looked at is not known (he has been asked).

What is there (`RAS/mist2/ReactApp/src/components/Trend.jsx`, `TrendSet.jsx`, `fields/format.js`): one graph per role and unit; a graph whose unit is torr, mbar or Pa has a logarithmic value axis with tick labels like `1.0e-4`, every other graph a linear one; there is no way to change it. The lab session read the page on the lab computer during that pump-down: the pressure graph of the page "Vacuum and gas" is logarithmic and showed **three labelled ticks, two decades apart (`1.0e−4`, `1.0e−2`, `1.0e+0`), over pressures that ran through seven decades**; the graph beside it (a speed, 0 to 100) is linear. So the log axis works there; what is missing is the choice, and the logarithmic axis reads coarse.

# Read first
1. `RAS/mist2/ReactApp/src/components/Trend.jsx`, `TrendSet.jsx`, `fields/format.js`, and where graphs are used: `pages/SubsystemPage.jsx`, `pages/TrendsPage.jsx`, `pages/DeviceWindow.jsx`.
2. `RAS/mist2/README.md` (what it says of trends and of units), `RAS/mist2/tools/gui-check.sh` and `gui-check.mjs` (how a page is checked, how a graph is found by `data-trend`; check 6: no PV name or prefix in the application's sources).
3. How the GUI's unit tests run (`package.json`: vitest; `components/modeSummary.test.js` as the one example).

# Decisions (E)
- E1 **A switch on every graph:** two small buttons "lin" and "log" in the graph's title line (the line with the role and the unit), the chosen one marked, reachable by keyboard, with a label for a screen reader. It changes the value axis only; the time axis stays.
- E2 **Where a graph starts is as today:** logarithmic for a unit that spans decades (the list in `format.js`), linear for the rest. A graph nobody has switched behaves exactly as before this task, apart from E4.
- E3 **The choice is remembered in the browser** (`localStorage`), per kind of graph: its role and its unit. So "pressure (torr)" switched on the vacuum page is switched in a device window and on the Trends page too, and after a reload. Every read and write of the storage is guarded: where the storage is not available or throws, the GUI works and the choice lasts as long as the page. A stored value that is neither of the two is ignored. A zoom by the operator is dropped when the axis type changes (a linear range means nothing on a logarithmic axis); say what you do.
- E4 **A logarithmic axis that can be read:** a labelled tick at every decade while they fit, thinned only when the range is too wide for the graph's height, and unlabelled lines between the decades when the range is narrow (three decades or fewer). Tick labels stay in exponent form. Use what the plotly version in `package.json` offers; say which options you set and show one picture of a pressure graph over at least six decades (force a gauge's pressure on its simulator's control port, as the checks force other signals).
- E5 **A logarithmic axis cannot draw a value of zero or below, and the graph says so:** while a graph is on "log" and any of its lines holds such a value in what it keeps, a short line of text on the graph says that values of zero or below are not drawn. Without it a supply that is off would show an empty graph and nothing to explain it. The text goes when no such value is left or the graph is back on "lin". The pure rule (are there such values) is a function with a unit test.
- E6 **Nothing of one device in the code:** the switch belongs to the graph component; no PV name, no role and no unit beyond the list in `format.js` in the application's sources.
- E7 **Checks.** Unit tests (vitest) for the pure parts: where a graph starts by its unit, a stored choice that wins, a bad stored value ignored, storage that throws, the rule of E5. In `gui-check.sh`, against the running emulation: on the vacuum page the pressure graph starts logarithmic (read the axis type plotly has drawn, not the button's look); "lin" makes it linear; after a reload it is still linear; the same graph in a device window is linear too; "log" brings it back. A linear graph of a value that is 0 at rest (choose one that does not depend on the turbopump) switched to "log" shows the text of E5, and loses it on "lin". Leave the browser's storage as you found it at the end of the check, so that a second run starts the same.
- E8 **Documents:** `RAS/mist2/README.md` (the paragraph on trends and units), and the screenshots the check writes.

# Deliver (R)
- R1 The switch, the remembered choice, the ticks of E4, the text of E5, with their unit tests.
- R2 The additions to the GUI check and the README.
- R3 In your report: what a graph looks like over seven decades before and after (the tick labels you read), and the text for the lead's STATUS.md: done, decisions with reasons, assumptions, what is not verified, questions for the owner.

# Acceptance (run each yourself, to its end, after your last commit; give exit codes and counts)
- The GUI's unit tests (say how you ran them, the count before and after).
- The GUI check as in T34's brief: 357 PASS, 0 FAIL on your starting commit; the count after, and it must pass twice in a row.
- `git diff --stat` against your starting commit shows nothing under `plan/`, `EPICS/`, `emulation/`, `loops/`, `scans/` or `logger/`.
- See each of E2, E3 and E5 fail once with a changed line, restore it, and list what you changed and what failed.

# Rules
- Do not invent facts. Mark what is ASSUMED. A decision the brief leaves to you is yours: take it, say it and why.
- Verify yourself; a claim without the command and its result does not count. Do not end your work with a run still going: wait for it, read it, then report.
- The first line of the report is the model line. Then: BRANCH (commits), BUILT, VERIFIED (commands, exit codes, counts), DECISIONS, ASSUMED, NOT VERIFIED, QUESTIONS FOR THE OWNER, NEEDS THE LEAD.
