# mist2seq: sequences of MIST-2

A Python service that runs sequences of steps (today one: the start of the vacuum system, T39).
A sequence's records (requests, state, steps) are plain records in the rack IOC, `iocRack`
(`EPICS/Db/sequence.db`); the service knows a sequence by its prefix and talks to them and to
the requests its steps write over Channel Access. Design, rules, records and the steps:
[../docs/emulation/SEQUENCE.md](../docs/emulation/SEQUENCE.md).

**The sequence has never run on hardware.** Every step of the vacuum start switches real
equipment. Its first run in the lab is in `docs/emulation/LAB-SETUP.md`, "The vacuum start
sequence (T39)": one press of Start, on the owner's word, after which the sequence writes its
four requests by itself, with only Abort between the operator and the next one. **It is not protection**: it writes
the same requests as the GUI's buttons, every refusal of the IOC stays in force, and when it
stops it switches nothing.

| Path | What it is |
|---|---|
| `mist2seq/config.py` | The configuration file read and checked: an unknown or missing key, a wrong kind of value, a name over 39 characters, more than 12 steps refuse the whole file, with the place named (no EPICS import) |
| `mist2seq/engine.py` | One sequence: the start's checks, the steps, the stops, the abort, what the records show; with a Channel Access side and a clock passed in (no EPICS import) |
| `mist2seq/service.py` | The Channel Access side: monitors, writes with completion, the cycle (pyepics) |
| `config/mist2.yaml` | The sequences, their steps and the settings. The same file in the emulation and on the rack server. Every pressure and limit in it is ASSUMED (the comments give the sources) |
| `tests/test_config.py` | The file: the repository's is valid, in the owner's order, and writes no request of the big turbopump; each kind of mistake refused |
| `tests/test_engine.py` | The engine with a fake Channel Access side and clock (`tests/fake.py`) |
| `systemd/mist2seq.service` | The unit for the rack server |

Unit tests, from the repository root: `python3 -m unittest discover -s sequences/tests -t sequences`
(34 tests; they need PyYAML, not pyepics). A file is checked without connecting:

```
python -m mist2seq --check --config config/mist2.yaml      # in sequences/; exit 2 if refused
python -m mist2seq --config config/mist2.yaml              # run
```

It starts whether or not the IOC runs and connects when it appears. It logs every decision and
every write with the step, the PV, the value and the outcome (one line each, not one per
cycle). It counts `_count` only for a completed cycle, so the IOC's watchdog (3 s) also catches
a service whose cycles fail. SIGTERM or ctrl-c ends a running sequence as an abort does.

## In the emulation

The Compose service `seq` (container `mist2emu-seq-1`, 172.30.0.41, image `mist2-tools:dev`)
starts and stops with the rest (`make -C emulation up`, `down`). Its log:
`docker logs mist2emu-seq-1`.

## On the rack server (NOT VERIFIED there)

As for the loop service (`loops/README.md`): Python 3.8 or later, pyepics and PyYAML in a
virtual environment, the user `mist2`, the clone in `/opt/mist2` (proposals; adapt the unit
file if the IOC lives elsewhere). The rack server's IOC holds the records, so the unit sets
`EPICS_CA_ADDR_LIST=127.0.0.1`.

```bash
sudo -u mist2 python3 -m venv /opt/mist2/venv-mist2seq
```

```bash
sudo -u mist2 /opt/mist2/venv-mist2seq/bin/pip install pyepics==3.5.8 PyYAML
```

```bash
sudo -u mist2 sh -c 'cd /opt/mist2/rfq-dip-epics && /opt/mist2/venv-mist2seq/bin/python -m unittest discover -s sequences/tests -t sequences'
```

```bash
sudo cp /opt/mist2/rfq-dip-epics/sequences/systemd/mist2seq.service /etc/systemd/system/
```

```bash
sudo systemctl daemon-reload
```

```bash
sudo systemctl enable --now mist2seq
```

```bash
journalctl -u mist2seq -f
```

Then `caget SEQ-VACSTART:service:get` reads 1 and `SEQ-VACSTART:state:get` "idle". The service
writes nothing but its own records until an operator presses Start.
