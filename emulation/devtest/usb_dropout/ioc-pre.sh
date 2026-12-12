# ioc-pre.sh of the case usb_dropout: run once in the IOC's container before the IOC starts
# (emulation/devtest/compose.yaml). Builds ptybridge and starts one per serial device: a
# pseudo-terminal behind /dev/mist2/<name>, as on the real computer, its bytes carried to the
# device's simulator. Its log: /tmp/ptybridge.log in the IOC's container.
set -e
gcc -O2 -Wall -o /tmp/ptybridge /case/ptybridge.c
mkdir -p /dev/mist2
#              name                 simulator      control port (in this container), baud
/tmp/ptybridge /dev/mist2/nt20-1 "$SIM_HOST" 5001 7001 9600 >> /tmp/ptybridge.log 2>&1 &
/tmp/ptybridge /dev/mist2/nt20-2 "$SIM_HOST" 5002 7002 9600 >> /tmp/ptybridge.log 2>&1 &
/tmp/ptybridge /dev/mist2/tic_station "$SIM_HOST" 5034 7034 9600 >> /tmp/ptybridge.log 2>&1 &
for i in $(seq 1 50); do
    [ -L /dev/mist2/nt20-1 ] && [ -L /dev/mist2/nt20-2 ] && [ -L /dev/mist2/tic_station ] && exit 0
    sleep 0.1
done
echo "ioc-pre.sh: the pseudo-terminals did not appear" >&2
cat /tmp/ptybridge.log >&2
exit 1
