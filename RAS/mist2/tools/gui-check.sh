#!/usr/bin/env bash
# Checks the MIST-2 GUI against the running emulation (brief T11, "Checks").
# Needs the emulation (make -C emulation up) and the GUI stack (make -C RAS/mist2
# dev-up). Uses a headless Chromium in the Playwright image, the simulators'
# control interface and Channel Access from the emulation's tools container.
# The script stops and starts the HV IOC container once and leaves everything
# as it found it: faults cleared, the vent valve closed, every AU output off.
#
#   1  every page and device window loads without a JavaScript error or warning
#   2  every device record is shown with the value Channel Access reads
#   3  a silent simulator: its PVs INVALID, the tabs the worst state, the rest
#      unchanged, and back after the fault is cleared
#   4  a stopped IOC: its PVs "no connection", the banner says so, and back
#   5  a set point typed in arrives, the vent valve opens through the
#      confirmation dialog, an output switches on without one, an open
#      interlock (its input on the vacuum Opta forced to 0, T37) switches it off
#      and clears the request (the switch shows it), the interlock good again
#      brings nothing back, switching on again works, ALL HV OFF works
#   6  no PV name or PV prefix of the registry in the application sources
#   7  the loop: PID requested with the supplies off is refused and the reason
#      is on the screen; with its permits fulfilled PID from its tag; a set
#      point typed in its window arrives; MANUAL again; everything restored
#   8  values set in place on the Overview: a set point typed into a tag
#      arrives, an unsent entry is given up with Escape, an output switches on
#      and off from its tag, the vent valve asks first from its tag
#   9  tabs as windows: a page opened in a window of its own shows the values
#      Channel Access reads, its tab is marked and brings it to the front,
#      "attach" and closing bring it back, the windows close with the main window
#  10  the data logger (and any service with a role `alive`): its chip in the
#      strip, its widget on the Infrastructure page, on no drawing; in the state
#      Channel Access reads, and when no logger runs also alive, with a stand-in
#      counting in its place for 90 s
#  11  the foreline valve's position switches (T34): at rest it shows closed and
#      agrees; with its switches forced (open pressed, then both) its position
#      and the comparison with the request show it in the device window and the
#      tag; the relay expansion lost shows in the device window and on the
#      Infrastructure page; everything back after the release
#  12  the value axis of the graphs (T40): a gauge's pressure graph starts log;
#      with the gauge's pressure forced through the decades on its simulator, a
#      labelled tick at every decade; zoomed into less than a decade, labelled
#      ticks inside it; a double click, every decade again; "lin" drops a zoom of
#      the value axis and keeps one of the time axis; a reload keeps lin, its
#      device window has it linear too, "log" there brings it back; the graph
#      of a value that is 0 at rest says on "log" that such values are not drawn
#  13  the turbopump's load (T38): in its tag and device window as Channel Access
#      reads it, at rest and running at speed, the speed at speed in the normal style;
#      the pump stopped again
#  14  the turbopump's speed (invalid_at_rest) quiet at rest, the tag and tab ok; its NT 20
#      silent: tag and tab in alarm, the speed still quiet; back at rest after
#  15  the vacuum start sequence (T39): its card on its page and its window; the
#      cart at rest and the gauges forced, a start through the confirmation
#      dialog (which lists what it switches), the requests one by one, the
#      operator's prompt and done, a stop shown with its reason; the cart and
#      the gauges as before, then Clear (no dialog): the card idle and the page's
#      tab as before the run
# Screenshots go to tools/screenshots/. Exit code 1 on any failure.
set -uo pipefail
cd "$(dirname "$0")/.."
here=$PWD
repo=$(cd ../.. && pwd)
set -a; . ./.env; set +a
url="http://127.0.0.1:$RAS_HTTP_PORT"
emulation=(docker compose -f "$repo/emulation/compose.yaml")
registry=ReactApp/src/registry/registry.json
shots=tools/screenshots
playwright_image=mcr.microsoft.com/playwright:v1.59.1-noble

# A value of the registry's devices (d), and the PV of a device's role.
reg() { python3 -c "import json; d = json.load(open('$registry'))['devices']; print($1)"; }
role() { reg "d['$1']['roles']['$2']"; }

# The devices and the IOC the fault checks use, by registry id.
fault_devices="thermo_hv au_lens2"
stopped_ioc=ioc_hv
# The loop the loop check switches, and the supplies its permits ask to be on.
loop=dis_loop
loop_supplies="fil_heat fil_dis_old"
loop_actuator=fil_heat
# The value axis check (12): a gauge whose pressure is forced through the decades on its
# simulator (the signal, the values in torr, 3 s each, then given back), and a read-back that
# is 0 at rest and does not depend on the turbopump (the source's supply, off at rest).
scale_device=tic
scale_channel=gauge1
scale_signal=g1.pressure
scale_values="1e-3 1e-1 10 700"
zero_device=au_src
zero_role=vread
# Records of the stopped IOC still expected unprocessed (INVALID, UDF) right
# after its start: they may show INVALID then. Every record that is INVALID/UDF
# at that moment is named in a note.
udf_after_start=""   # none: the loop's mode request is processed at the start now (loop.db, PINI)

failed=0
step() { echo; echo "== $*"; }
result() { if [ "$1" -ne 0 ]; then failed=1; fi; }

ca() {
    # Compose reports the container it creates on stderr; errors pass through.
    "${emulation[@]}" --profile tools run --rm -T tools python3 RAS/mist2/tools/gui_check_ca.py "$@" \
        2> >(grep -v "Container mist2emu-tools-run" >&2)
}

faults=""
ioc_container=""
ilk_sim=""
ilk_input=""
restart_cart=""  # set while check 12 holds the TIC cart at rest
released=()  # "simulator signal" pairs the switch check forces, released at the end
restore=()   # "PV value" pairs the loop check writes back at the end
# Work files inside the repository, which the tools container sees at /repo.
work=$(mktemp -d "$here/tools/.work.XXXXXX")
cwork=/repo/RAS/mist2/tools/$(basename "$work")
cleanup() {
    [ -n "$faults" ] && ca clear $faults >/dev/null 2>&1
    [ -n "$ilk_sim" ] && ca release "$ilk_sim" "$ilk_input" >/dev/null 2>&1
    for pair in "${released[@]}"; do ca release $pair >/dev/null 2>&1; done
    [ -n "$restart_cart" ] && ca cart run >/dev/null 2>&1
    [ -n "$ioc_container" ] && docker start "$ioc_container" >/dev/null 2>&1
    for pair in "${restore[@]}"; do ca put $pair >/dev/null 2>&1; done
    rm -rf "$work"
}
trap cleanup EXIT

browser() {
    docker run --rm --network host --user "$(id -u):$(id -g)" -e HOME=/tmp \
        -v "$work:/work" -v "$here/$shots:/shots" -v "$here/tools/gui-check.mjs:/check/gui-check.mjs:ro" \
        -v "$here/$registry:/check/registry.json:ro" -v "$work/node_modules:/check/node_modules:ro" \
        "$playwright_image" node /check/gui-check.mjs "$1" "$url" /work /shots /check/registry.json "${@:2}"
}

# ---- Preconditions ----------------------------------------------------------
if ! curl -sf -o /dev/null "$url/"; then
    echo "gui-check: the GUI does not answer at $url, run 'make -C RAS/mist2 dev-up'" >&2
    exit 1
fi
for service in ioc-rack ioc-hv sim-rack sim-hv; do
    if [ -z "$("${emulation[@]}" ps -q --status running "$service")" ]; then
        echo "gui-check: emulation service $service is not running, run 'make -C emulation up'" >&2
        exit 1
    fi
done
ioc_service=$(python3 -c "import json; print(json.load(open('$registry'))['iocs']['$stopped_ioc']['container'])")
ioc_container=$("${emulation[@]}" ps -q "$ioc_service")
faults=$(python3 -c "
import json; d = json.load(open('$registry'))['devices']
print(' '.join(s for i in '$fault_devices'.split() for s in d[i]['simulators']))")

# Playwright for Node, from the GUI's own node_modules (the node_cache image).
docker run --rm --user "$(id -u):$(id -g)" -v "$work:/out" mist2ras-node-cache sh -c \
    'cp -rL "$(dirname "$(readlink -f /ReactApp/node_modules/playwright)")" /out/node_modules' || exit 1
mkdir -p "$shots"
rm -f "$shots"/*.png

# Vite bundles dependencies on first use; load every route once before checking.
docker run --rm --network host -v "$work/node_modules:/check/node_modules:ro" "$playwright_image" \
    node -e "
const { chromium } = require('/check/node_modules/playwright');
(async () => {
  const b = await chromium.launch(); const p = await b.newPage();
  for (const path of ['/', '/device/valves', '/?tab=trends', '/Probe']) { await p.goto('$url' + path); await p.waitForTimeout(4000); }
  await b.close();
})();" >/dev/null 2>&1

# ---- 1, 2: pages, device windows, values -------------------------------------
step "1, 2: every page and device window, values against Channel Access"
ca read "$cwork/ca-a.json"
browser normal; result $?
ca read "$cwork/ca-b.json"
ca compare "$cwork/ca-a.json" "$cwork/ca-b.json" "$cwork/normal.json"; result $?

# ---- 3: a silent simulator ----------------------------------------------------
step "3: silent simulators ($faults)"
ca fault $faults; sleep 5
browser fault $faults; result $?
ca clear $faults; sleep 5
browser recovered; result $?

# ---- 4: a stopped IOC -----------------------------------------------------------
step "4: IOC $stopped_ioc stopped"
docker stop "$ioc_container" >/dev/null; sleep 3
browser iocdown "$stopped_ioc"; result $?
docker start "$ioc_container" >/dev/null
for _ in $(seq 1 60); do
    [ "$(docker inspect -f '{{.State.Health.Status}}' "$ioc_container")" = healthy ] && break
    sleep 1
done
sleep 8   # pvServer reconnects; the IOC takes no set point in its first 5 s (P20)
ca read "$cwork/ca-r.json"
browser recovered ca-r.json $udf_after_start; result $?

# ---- 5: writes ------------------------------------------------------------------
step "5: set point, confirmation, output, ALL HV OFF"
browser setpoint mfc sp_cmd; result $?
read -r echo_pv value < "$work/setpoint.txt"
ca wait "$echo_pv" "$value" 15; result $?
vent=$(python3 -c "import json; print(json.load(open('$registry'))['devices']['valves']['channels']['s3']['roles']['state'])")
browser command valves s3 cmd 1 dialog; result $?
ca wait "$vent" 1 15; result $?
browser command valves s3 cmd 0 nodialog; result $?
ca wait "$vent" 0 15; result $?
state=$(python3 -c "import json; print(json.load(open('$registry'))['devices']['au_src']['roles']['out_state'])")
request=$(python3 -c "import json; print(json.load(open('$registry'))['devices']['au_src']['roles']['out_cmd'])")
browser command au_src - out_cmd 1 nodialog; result $?
ca wait "$state" ON 15; result $?

# the TIC cart's pumps (T32): start and stop ask; the turbopump's stop warns while the foreline
# valve is open (or not known), not while it is closed; Cancel sends nothing. The AIM's switch.
foreline=$(python3 -c "import json; print(json.load(open('$registry'))['devices']['valves']['channels']['s1']['roles']['state'])")
aim=$(python3 -c "import json; print(json.load(open('$registry'))['devices']['tic']['channels']['gauge2']['roles']['enable_state'])")
browser command valves s1 cmd 0 nodialog; result $?
ca wait "$foreline" 0 15; result $?
browser ask tic turbo run_cmd 0 nowarn; result $?
browser command valves s1 cmd 1 nodialog; result $?
ca wait "$foreline" 1 15; result $?
browser ask tic turbo run_cmd 0 warn; result $?
browser command valves s1 cmd 0 nodialog; result $?
ca wait "$foreline" 0 15; result $?
browser ask tic backing run_cmd 0 nowarn; result $?
browser command tic gauge2 enable 0 nodialog; result $?
ca wait "$aim" off 15; result $?
browser command tic gauge2 enable 1 nodialog; result $?
ca wait "$aim" on 15; result $?

step "5b: the permit latches"
# The interlock's input (T37: the vacuum Opta's i8, the contact of IBA's interlock system) and its
# one line "Interlock (IBA)": not good (MAJOR) while it is open, good again after.
read -r ilk_sim ilk_input permit < <(ca interlock)
ilk_channel=$(reg "next(iter(d['ilk_old']['channels']))")
ca set "$ilk_sim" "$ilk_input" 0; result $?
ca wait "$permit" 1 10; result $?
browser position ilk_old "$ilk_channel" interlock-open "state=not good:major"; result $?
ca wait "$state" OFF 10; result $?
ca wait "$request" DISABLED 10; result $?
browser shows au_src out_cmd 0; result $?
ca release "$ilk_sim" "$ilk_input"; result $?
ca wait "$permit" 0 10; result $?
browser position ilk_old "$ilk_channel" interlock-good state=good:ok; result $?
ca hold "$state" OFF 8; result $?
ca hold "$request" DISABLED 1; result $?
browser command au_src - out_cmd 1 nodialog; result $?
ca wait "$state" ON 15; result $?
browser alloff; result $?
ca wait "$state" OFF 15; result $?
ca wait "$request" DISABLED 15; result $?

# ---- 7: the loop ------------------------------------------------------------------
step "7: the loop $loop: a refusal, PID, a set point, MANUAL"
mode_get=$(role $loop mode)
# What the check changes, and how it was: written back at the end, also on an abort.
for pv in $(role $loop mode_cmd) $(role $loop sp_cmd) $(role $loop_actuator iset) \
          $(for id in $loop_supplies; do role $id out_cmd; done); do
    restore=("$pv $(ca get "$pv")" "${restore[@]}")
done
printf '  as found: %s\n' "${restore[@]}"
browser loop $loop refuse; result $?
middle=$(python3 -c "print(round(($(ca get "$(role $loop outmin)") + $(ca get "$(role $loop outmax)")) / 2, 2))")
ca put "$(role $loop_actuator iset)" "$middle"; result $?
for id in $loop_supplies; do ca put "$(role $id out_cmd)" 1; result $?; done
for permit in permit1 permit2 permit3; do ca wait "$(role $loop $permit)" fulfilled 10; result $?; done
browser loop $loop pid; result $?
read -r sp_pv value < "$work/setpoint.txt"
ca wait "$sp_pv" "$value" 5; result $?
ca wait "$mode_get" MANUAL 5; result $?
for pair in "${restore[@]}"; do ca put $pair; result $?; done
restore=()

# ---- 8: values set in place ---------------------------------------------------------
step "8: values set in place on the Overview"
echo_pv=$(reg "d['mfc']['pvs'][d['mfc']['roles']['sp_cmd']]['readback']")
before=$(ca get "$echo_pv")
browser tagsetpoint overview mfc sp_cmd escape; result $?
ca hold "$echo_pv" "$before" 3; result $?
browser tagsetpoint overview mfc sp_cmd enter; result $?
read -r echo_pv value < "$work/setpoint.txt"
ca wait "$echo_pv" "$value" 15; result $?
browser tagcommand overview au_src - out_cmd 1 nodialog; result $?
ca wait "$state" ON 15; result $?
browser tagcommand overview au_src - out_cmd 0 nodialog; result $?
ca wait "$state" OFF 15; result $?
ca wait "$request" DISABLED 15; result $?
browser tagcommand overview valves s3 cmd 1 dialog; result $?
ca wait "$vent" 1 15; result $?
browser tagcommand overview valves s3 cmd 0 nodialog; result $?
ca wait "$vent" 0 15; result $?

# ---- 9: tabs as windows ----------------------------------------------------------------
step "9: a page in a window of its own"
ca read "$cwork/ca-a.json"
browser windows plasma-generator; result $?
ca read "$cwork/ca-b.json"
ca compare "$cwork/ca-a.json" "$cwork/ca-b.json" "$cwork/window.json"; result $?

# ---- 10: the data logger -----------------------------------------------------------
step "10: the data logger"
alive_pv=$(role logger alive)
count_pv=$(role logger count)
alive=$(python3 -c "print(int(float('$(ca get "$alive_pv")')))")
browser logger "$alive"; result $?
if [ "$alive" != 1 ]; then
    # No logger runs (the emulation alone): a stand-in counts in its place for
    # 90 s, so the check sees the live state too, then the counter is put
    # back and the logger is dead again.
    count=$(ca get "$count_pv")
    ca beat "$count_pv" 90 >/dev/null & beat=$!
    ca wait "$alive_pv" 1 10; result $?
    browser logger 1; result $?
    wait $beat
    ca put "$count_pv" "$count" >/dev/null
    ca wait "$alive_pv" 0 15; result $?
fi

# ---- 11: the position switches of a valve ------------------------------------------
# The channel with the role `position` by the registry; its switches' simulator signals
# and their gate (the relay expansion) from the simulator's configuration.
step "11: position switches and the relay expansion"
read -r pv_id pv_ch pv_sim < <(reg "next(f\"{i} {c} {d[i]['simulators'][0]}\" for i in d for c, ch in d[i].get('channels', {}).items() if 'position' in ch['roles'])")
read -r sw_closed sw_open gate < <(ca switches "$pv_sim" "$pv_ch")
position=$(reg "d['$pv_id']['channels']['$pv_ch']['roles']['position']")
agree=$(reg "d['$pv_id']['channels']['$pv_ch']['roles']['agree']")
pv_req=$(reg "d['$pv_id']['channels']['$pv_ch']['roles']['cmd']")
expansion=$(role "$pv_id" expansion)
echo "  $pv_id $pv_ch on $pv_sim: switches $sw_closed (closed end), $sw_open (open end), expansion $gate"
ca put "$pv_req" 0; result $?
ca wait "$position" closed 15; result $?
browser position "$pv_id" "$pv_ch" rest position=closed:ok agree=agrees:ok; result $?
released=("$pv_sim $sw_closed" "$pv_sim $sw_open")
ca set "$pv_sim" "$sw_closed" 0; result $?
ca set "$pv_sim" "$sw_open" 1; result $?
ca wait "$position" open 10; result $?
ca wait "$agree" disagrees 10; result $?
browser position "$pv_id" "$pv_ch" disagree position=open agree=disagrees:major; result $?
ca set "$pv_sim" "$sw_closed" 1; result $?
ca wait "$position" fault 10; result $?
browser position "$pv_id" "$pv_ch" both position=fault:major agree=disagrees:major; result $?
for pair in "${released[@]}"; do ca release $pair; result $?; done
released=()
ca wait "$position" closed 10; result $?
ca wait "$agree" agrees 10; result $?
browser position "$pv_id" "$pv_ch" back position=closed:ok agree=agrees:ok; result $?
# The expansion lost releases every relay on it, and they stay released when it comes back
# (the requests keep their values): each request is processed again afterwards, which sends
# its value.
requests=$(reg "' '.join(c['roles']['cmd'] for c in d['$pv_id']['channels'].values() if 'cmd' in c['roles'])")
for pv in $requests; do restore+=("$pv.PROC 1"); done
released=("$pv_sim $gate")
ca set "$pv_sim" "$gate" 0; result $?
ca wait "$expansion" "not found" 10; result $?
browser position "$pv_id" - lost "expansion=not found:major"; result $?
ca release "$pv_sim" "$gate"; result $?
released=()
ca wait "$expansion" found 10; result $?
for pair in "${restore[@]}"; do ca put $pair; result $?; done
restore=()
ca wait "$position" closed 10; result $?
browser position "$pv_id" - found expansion=found:ok; result $?

# ---- 12: the value axis of the graphs ------------------------------------------------
step "12: lin and log on the graphs"
gauge_pv=$(reg "d['$scale_device']['channels']['$scale_channel']['roles']['p']")
gauge_sim=$(reg "d['$scale_device']['simulators'][0]")
zero_pv=$(role $zero_device $zero_role)
echo "  $gauge_pv driven on $gauge_sim $scale_signal: $scale_values; at rest 0: $zero_pv"
rm -f "$work/scale-ready" "$work/scale-go"
browser scale "$scale_device" "$gauge_pv" "$zero_device" "$zero_pv" & scale_run=$!
for _ in $(seq 1 120); do [ -e "$work/scale-ready" ] && break; sleep 1; done
released=("$gauge_sim $scale_signal")
for value in $scale_values; do
    ca set "$gauge_sim" "$scale_signal" "$value" >/dev/null; result $?
    sleep 3
done
ca release "$gauge_sim" "$scale_signal" >/dev/null; result $?
released=()
sleep 4
touch "$work/scale-go"
wait $scale_run; result $?

# ---- 13: the turbopump's load (T38) ----------------------------------------------
# The load (the role `load`, the owner's decision of 2026-12-09) in the turbopump's tag on its
# page and in its device window, as Channel Access reads it (formatted with the record's PREC, as
# the GUI does): at rest, and running at speed.
step "13: the turbopump's load at rest and running"
read -r ld_id < <(reg "next(i for i in d if 'load' in d[i]['roles'] and not d[i]['flags'].get('not_installed'))")
load_pv=$(role "$ld_id" load)
run_pv=$(role "$ld_id" run_cmd)
egu=$(reg "d['$ld_id']['pvs']['$load_pv'].get('egu', '')")
load=$(ca get "$load_pv")
echo "  $ld_id: $load_pv = $load at rest"
browser position "$ld_id" - load-rest "load=$load${egu:+ $egu}:ok"; result $?
restore=("$run_pv 0")
ca put "$run_pv" 1; result $?
ca wait "$(role "$ld_id" state)" normal 120; result $?
ca wait "$load_pv" 7 120; result $?    # the emulation's Izwk at speed, 20 (rack.yaml): (20-7)/186 = 7 %
load=$(ca get "$load_pv")
speed_pv=$(role "$ld_id" speed)
speed=$(ca get "$speed_pv")
speed_egu=$(reg "d['$ld_id']['pvs']['$speed_pv'].get('egu', '')")
echo "  $ld_id: $load_pv = $load, $speed_pv = $speed running at speed"
browser position "$ld_id" - load-run "load=$load${egu:+ $egu}:ok" "speed=$speed${speed_egu:+ $speed_egu}:ok"; result $?
ca put "$run_pv" 0; result $?
restore=()
ca wait "$(role "$ld_id" run_state)" stop 15; result $?

# ---- 14: a value without alarm, and a dead link (T38) ----------------------------
# The speed is marked invalid_at_rest by the registry: INVALID with the pump standing, it puts
# nothing into alarm. The NT 20's port silent: the tag and the page's tab go to an alarm through
# the records that count (age MAJOR, the 20 numbers INVALID), the speed stays quiet.
step "14: the turbopump's speed quiet at rest; its NT 20 silent"
nt_sim=$(reg "d['$ld_id']['pvs'][d['$ld_id']['roles']['raw']]['fails_with'][0]")
# the pump of step 13 standing again: the record says so (TMP_ZU 0), the speed is INVALID
ca wait "$(role "$ld_id" nt20_TMP_ZU)" 0 30; result $?
browser quiet "$ld_id" speed rest; result $?
faults="$nt_sim"
ca fault "$nt_sim"; result $?
browser quiet "$ld_id" speed alarm; result $?
ca clear "$nt_sim"; result $?
faults=""
ca wait "$(role "$ld_id" age)" 0 20; result $?
sleep 2
browser quiet "$ld_id" speed rest; result $?

# ---- 15: the vacuum start sequence ---------------------------------------------------
# The device of class sequence and its gauges' simulators from the registry and the
# sequence's configuration (gui_check_ca.py sequence). The cart's pumps are brought to rest
# for the start and run again at the end, as the emulation starts them.
step "15: the vacuum start sequence"
read -r seq_id fl_sim fl_sig fl_pv apg_sim apg_sig apg_pv < <(ca sequence)
seq_state=$(role "$seq_id" state)
seq_step=$(role "$seq_id" step)
echo "  $seq_id; gauges $fl_pv ($fl_sim $fl_sig), $apg_pv ($apg_sim $apg_sig)"
ca wait "$(role "$seq_id" service)" 1 15; result $?
browser sequence card; result $?
released=("$fl_sim $fl_sig" "$apg_sim $apg_sig")
restart_cart=1
ca cart rest; result $?
ca set "$fl_sim" "$fl_sig" 0.05; result $?          # every pressure condition holds at once
ca set "$apg_sim" "$apg_sig" 5e-3; result $?
browser sequence start; result $?
ca cart turbo; result $?                            # its run-up cut short once it is started
ca wait "$seq_state" "waiting for the operator" 60; result $?
browser sequence prompt "$(ca get "$(role "$seq_id" step_name)")"; result $?
ca wait "$seq_step" 8 5; result $?
ca wait "$seq_state" running 5; result $?
# A stop: the cross's pressure held above step 8's goal, the backing pump's state lost (kept
# since step 1) for longer than the grace: stopped, with the step and why.
released+=("$apg_sim backing.state")
ca set "$apg_sim" backing.state 0; result $?
ca wait "$seq_state" stopped 20; result $?
browser sequence state stopped major "no longer holds"; result $?
for pair in "${released[@]}"; do ca release $pair; result $?; done
released=()
ca cart run; result $?
restart_cart=""
browser sequence clear; result $?
ca wait "$seq_state" idle 5; result $?

# ---- 6: no PV names in the sources ---------------------------------------------
step "6: no PV name or prefix in the application sources"
python3 - "$registry" ReactApp/src <<'EOF'; result $?
import json, pathlib, re, sys
registry = json.load(open(sys.argv[1]))
names = {n for ioc in registry["iocs"].values() for n in ioc["pvs"]}
names |= {n for d in registry["devices"].values() for n in d["pvs"]}
prefixes = {re.split(r"[:]", n)[0] for n in names if ":" in n}
patterns = [re.escape(n) for n in names] + [re.escape(p) + r"[:$\"'`]" for p in prefixes]
pattern = re.compile("|".join(sorted(patterns, key=len, reverse=True)))
hits = []
files = [f for f in pathlib.Path(sys.argv[2]).rglob("*") if f.is_file() and "registry" not in f.parts]
for f in files:
    for number, line in enumerate(f.read_text(errors="replace").splitlines(), 1):
        if pattern.search(line):
            hits.append(f"{f}:{number}: {line.strip()}")
print("\n".join(f"FAIL {h}" for h in hits) or
      f"PASS {len(files)} files, none contains one of {len(names)} PV names or {len(prefixes)} prefixes")
sys.exit(1 if hits else 0)
EOF

echo
if [ $failed -eq 0 ]; then echo "gui-check: PASS"; else echo "gui-check: FAIL"; fi
exit $failed
