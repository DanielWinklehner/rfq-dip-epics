#!/bin/sh
# plug-watch.sh - the readings of a USB plug test on the computer that runs the IOC, in one command
#
#   plug-watch.sh [-p PID] [-t SECONDS] NAME...
#
# Start it before the first plug is pulled, stop it with Ctrl-C (or TERM) after the last one is
# back. NAME: a device name as the IOC opens it (the names in ports.real.cmd), one or more.
#
# While it runs, one line each time
#   - a name goes away (the time, and the node it pointed to),
#   - a name is back (the time, the node it points to now, how long it was away);
#     the names are looked at every 0.2 s: a time printed is at most about 0.3 s after the
#     change itself (the resolution is 0.5 s or better);
#   - SECONDS have passed (default 30): the IOC's CPU ticks spent in them and its number of open
#     descriptors (ticks: utime + stime of /proc/PID/stat, getconf CLK_TCK of them make 1 s).
# On Ctrl-C, TERM or HUP a summary of 25 lines or fewer, for one paste: per name the node at the
# start, when it went, when it came back, how long it was away, the node after; the IOC's
# process number and descriptor count at the start and at the end; its CPU ticks per interval
# with every name there and with a name away. Exit code 0 after the summary; 2 for a wrong call.
#
# The IOC: the one process named mist2 (run-ioc.sh ends in "exec .../mist2 st.cmd"), or the
# process given with -p. None or more than one found: said in one line, and the watch goes on
# without the process's numbers. Its descriptors can be counted only by its own user (or root):
# otherwise they are reported as not readable.
#
# Times are those of this computer's clock, in UTC, as date and time of day with milliseconds:
# the form camonitor prints (camonitor in a container prints UTC as well).
#
# It only reads: names (test -e, readlink), /proc and the clock. It opens no device, writes no
# file and sends nothing anywhere. Its output goes to the terminal; to keep it, send it through
# "tee -i FILE" (-i: tee ignores the Ctrl-C, so that the summary reaches the file).
# POSIX sh (dash), coreutils (date with %N, sleep with a fraction, readlink -f) and /proc only.

POLL=0.2

usage() {
    echo "usage: plug-watch.sh [-p PID] [-t SECONDS] NAME...  (NAME: a device name as the IOC opens it)" >&2
    exit 2
}

GIVEN_PID= EVERY=30
while getopts p:t: opt; do
    case $opt in
        p) GIVEN_PID=$OPTARG ;;
        t) EVERY=$OPTARG ;;
        *) usage ;;
    esac
done
shift $((OPTIND - 1))
[ $# -ge 1 ] || usage
case $GIVEN_PID in *[!0-9]*) usage ;; esac
case $EVERY in ''|*[!0-9]*|0) usage ;; esac
NNAMES=$#

# --- the clock -------------------------------------------------------------------------------
# up: centiseconds since boot (/proc/uptime, no process started); stamp: the wall clock's text
now_cs() {
    read -r up _ < /proc/uptime
    UP=${up%.*}${up#*.}
    UP=${UP#0}
}
stamp() {   # STAMP: "YYYY-MM-DD HH:MM:SS.mmm"
    set -- $(date -u '+%Y-%m-%d %H:%M:%S %N')
    ns=$3
    STAMP="$1 $2.${ns%??????}"
}
secs() {    # centiseconds -> "12.3"
    S="$(($1 / 100)).$(($1 % 100 / 10))"
}

# --- the IOC's process -------------------------------------------------------------------------
find_ioc() {   # IOC: the pid, or empty; IOC_NOTE: why empty
    IOC= IOC_NOTE=
    if [ -n "$GIVEN_PID" ]; then
        if [ -r "/proc/$GIVEN_PID/stat" ]; then IOC=$GIVEN_PID; else IOC_NOTE="process $GIVEN_PID not found"; fi
        return
    fi
    found=
    for c in /proc/[0-9]*/comm; do
        read -r name < "$c" 2>/dev/null || continue
        if [ "$name" = mist2 ]; then
            p=${c#/proc/}
            found="$found ${p%/comm}"
        fi
    done
    set -- $found
    case $# in
        0) IOC_NOTE="no process named mist2 found" ;;
        1) IOC=$1 ;;
        *) IOC_NOTE="more than one process named mist2 ($*), give one with -p" ;;
    esac
}
ticks_from() {   # the fields of /proc/PID/stat after the name: 14 utime, 15 stime
    set -- $1
    TICKS=$((${12} + ${13}))
}
read_ioc() {   # TICKS and FDS of $IOC; empty when it is gone or not readable
    TICKS= FDS=
    [ -n "$IOC" ] || return
    read -r line < "/proc/$IOC/stat" 2>/dev/null || return
    ticks_from "${line##*) }"
    if list=$(ls -A "/proc/$IOC/fd" 2>/dev/null); then
        set -- $list
        FDS=$#
    fi
}

# --- the names -------------------------------------------------------------------------------
# per name i (1..NNAMES): N_i the name, ST_i present|away, NODE_i the node now, START_i the node
# at the start, GONE_i the time it went (centiseconds), EV_i the episodes for the summary, NEV_i
# their number
node_of() { NODE=$(readlink -f -- "$1"); }

i=0
for n in "$@"; do
    i=$((i + 1))
    eval "N_$i=\$n NEV_$i=0 EV_$i="
done

check_names() {   # one look at every name; ANY_AWAY=1 when one that has been there is away
    ANY_AWAY=0
    i=0
    while [ $i -lt $NNAMES ]; do
        i=$((i + 1))
        eval "n=\$N_$i st=\$ST_$i"
        if [ -e "$n" ]; then
            if [ "$st" = away ]; then
                now_cs; stamp; node_of "$n"
                eval "gone=\$GONE_$i gonetext=\$GONETEXT_$i k=\$NEV_$i"
                if [ -n "$gone" ]; then
                    secs $((UP - gone))
                    echo "$STAMP UTC  $n back on $NODE after $S s"
                    ep="went $gonetext, back $STAMP (away $S s), then $NODE"
                else
                    echo "$STAMP UTC  $n there on $NODE (absent at the start)"
                    ep="absent at the start, came $STAMP, then $NODE"
                fi
                eval "ST_$i=present NODE_$i=\$NODE NEV_$i=$((k + 1)) EV_$i=\"\$EV_$i
\$ep\""
            fi
        else
            eval "[ -n \"\$GONE_$i\" ]" && ANY_AWAY=1
            if [ "$st" = present ]; then
                now_cs; stamp
                eval "was=\$NODE_$i"
                echo "$STAMP UTC  $n went away (it was $was)"
                eval "ST_$i=away GONE_$i=\$UP GONETEXT_$i=\$STAMP"
            fi
        fi
    done
}

# --- the CPU per interval ----------------------------------------------------------------------
# per class (there: every name there the whole interval; away: a name away in it): number of
# intervals, sum, min, max. A name absent at the start counts as there until it has come and
# gone again (a name that is never there does not make every interval one with a name away).
C_there=0 SUM_there=0 MIN_there= MAX_there=
C_away=0 SUM_away=0 MIN_away= MAX_away=
account() {   # class ticks
    eval "c=\$C_$1 s=\$SUM_$1 lo=\$MIN_$1 hi=\$MAX_$1"
    c=$((c + 1)); s=$((s + $2))
    if [ -z "$lo" ] || [ "$2" -lt "$lo" ]; then lo=$2; fi
    if [ -z "$hi" ] || [ "$2" -gt "$hi" ]; then hi=$2; fi
    eval "C_$1=\$c SUM_$1=\$s MIN_$1=\$lo MAX_$1=\$hi"
}
class_line() {   # class -> CL
    eval "c=\$C_$1 s=\$SUM_$1 lo=\$MIN_$1 hi=\$MAX_$1"
    if [ "$c" -eq 0 ]; then
        CL="no interval"
    else
        CL="$c interval(s), min $lo, mean $((s / c)).$((s * 10 / c % 10)), max $hi"
    fi
}

# --- the summary -------------------------------------------------------------------------------
# 25 lines at most: the first and the last line, 4 of the IOC, 19 for the names: one line each,
# and below it up to SHOW of its episodes (when there are more, the last of the SHOW lines says
# how many more there were; they all stand in the lines printed while it ran)
summary() {
    trap '' INT TERM HUP
    now_cs; stamp
    secs $((UP - UP0))
    echo "=== plug-watch summary, $NNAMES name(s), $STAMP0 to $STAMP UTC ($S s) ==="
    SHOW=$(((19 - NNAMES) / NNAMES))
    [ $SHOW -gt 3 ] && SHOW=3
    [ $SHOW -lt 0 ] && SHOW=0
    i=0
    while [ $i -lt $NNAMES ]; do
        i=$((i + 1))
        eval "n=\$N_$i start=\$START_$i k=\$NEV_$i st=\$ST_$i gonetext=\$GONETEXT_$i ev=\$EV_$i"
        tail=
        [ "$st" = away ] && [ -n "$gonetext" ] && tail="; went $gonetext and was not back at the end"
        if [ "$start" = absent ] && [ "$k" -eq 0 ] && [ -z "$tail" ]; then
            echo "$n: absent at the start, never came"
        elif [ "$k" -eq 0 ] && [ -z "$tail" ]; then
            echo "$n: on $start at the start, never went away"
        elif [ "$k" -eq 0 ]; then
            echo "$n: on $start at the start$tail"
        else
            echo "$n: $start at the start; away and back $k time(s)$tail"
            if [ "$k" -le $SHOW ]; then
                m=$k
            else
                m=$((SHOW - 1))
            fi
            j=0
            printf '%s\n' "$ev" | while IFS= read -r e; do
                [ -n "$e" ] || continue
                j=$((j + 1))
                [ $j -le $m ] && echo "  $e"
            done
            [ "$k" -gt $SHOW ] && [ $SHOW -gt 0 ] && echo "  ... and $((k - m)) more: see the lines printed above"
        fi
    done
    pid0=$IOC0
    find_ioc
    read_ioc
    if [ -z "$pid0" ] && [ -z "$IOC" ]; then
        echo "IOC process: none at the start ($IOC_NOTE0), none at the end ($IOC_NOTE)"
    elif [ "$pid0" = "$IOC" ]; then
        echo "IOC process: $pid0 at the start and at the end (not restarted)"
    else
        echo "IOC process: ${pid0:-none} at the start, ${IOC:-none} at the end: RESTARTED or gone"
    fi
    f0=${FDS0:-not readable} f1=${FDS:-not readable}
    [ -n "$IOC0" ] || f0="no process"
    [ -n "$IOC" ] || f1="no process"
    echo "IOC descriptors: $f0 at the start, $f1 at the end"
    class_line there
    echo "IOC CPU ticks per $EVERY s ($HZ ticks = 1 s of CPU), every name there: $CL"
    class_line away
    echo "IOC CPU ticks per $EVERY s, a name away in the interval: $CL"
    echo "=== end of the summary ==="
    exit 0
}

# --- the start ---------------------------------------------------------------------------------
HZ=$(getconf CLK_TCK 2>/dev/null) || HZ="?"
now_cs; stamp
UP0=$UP STAMP0=$STAMP
find_ioc
IOC0=$IOC IOC_NOTE0=$IOC_NOTE
read_ioc
FDS0=$FDS LAST_TICKS=$TICKS
echo "$STAMP UTC  plug-watch started: $NNAMES name(s), looked at every $POLL s; times UTC"
if [ -n "$IOC" ]; then
    echo "$STAMP UTC  IOC process $IOC: ${FDS:-not readable} descriptors; CPU ticks every $EVERY s follow ($HZ ticks = 1 s)"
else
    echo "$STAMP UTC  IOC process: $IOC_NOTE; going on without its numbers"
fi
i=0
while [ $i -lt $NNAMES ]; do
    i=$((i + 1))
    eval "n=\$N_$i"
    if [ -e "$n" ]; then
        node_of "$n"
        echo "$STAMP UTC  $n on $NODE"
        eval "ST_$i=present NODE_$i=\$NODE START_$i=\$NODE"
    else
        echo "$STAMP UTC  $n absent at the start"
        eval "ST_$i=away NODE_$i= START_$i=absent"
    fi
done

trap summary INT TERM HUP

NEXT=$((UP0 + EVERY * 100))
AWAY_IN=0
while :; do
    check_names
    [ $ANY_AWAY -eq 1 ] && AWAY_IN=1
    now_cs
    if [ "$UP" -ge "$NEXT" ]; then
        NEXT=$((NEXT + EVERY * 100))
        stamp
        before=$IOC
        if [ -z "$IOC" ] || [ ! -r "/proc/$IOC/stat" ]; then find_ioc; fi
        read_ioc
        if [ -z "$IOC" ]; then
            [ -n "$before" ] && echo "$STAMP UTC  IOC process $before gone; $IOC_NOTE"
            LAST_TICKS=
        elif [ "$IOC" != "$before" ]; then
            echo "$STAMP UTC  IOC process ${before:-none} -> $IOC: restarted; $FDS descriptors"
            LAST_TICKS=$TICKS
        elif [ -n "$LAST_TICKS" ] && [ -n "$TICKS" ]; then
            d=$((TICKS - LAST_TICKS))
            if [ $AWAY_IN -eq 1 ]; then
                account away $d; what="a name away"
            else
                account there $d; what="every name there"
            fi
            echo "$STAMP UTC  IOC $IOC: $d CPU ticks in $EVERY s, ${FDS:-not readable} descriptors ($what)"
            LAST_TICKS=$TICKS
        fi
        AWAY_IN=$ANY_AWAY
    fi
    sleep $POLL &
    wait $!
done
