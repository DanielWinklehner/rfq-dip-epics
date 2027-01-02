"""python -m mist2seq --config <file>: run the sequences of the configuration.

SIGTERM or SIGINT end a running sequence as an abort does (nothing is switched) and end the
service. A configuration with an unknown or a missing key is refused before anything connects.
"""
import argparse
import logging
import signal
import sys

from .config import ConfigError, load


def main(argv=None):
    parser = argparse.ArgumentParser(prog="mist2seq", description=__doc__)
    parser.add_argument("--config", required=True, help="YAML file: period_s, accept_s, keep_grace_s, sequences")
    parser.add_argument("--check", action="store_true", help="check the file, print the steps, connect to nothing")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    try:
        config = load(args.config)
    except ConfigError as exc:
        logging.getLogger("mist2seq").error("configuration refused: %s", exc)
        return 2
    if args.check:
        for seq in config.sequences:
            print("%s (%s): %d preconditions, %d steps" % (seq.prefix, seq.title, len(seq.preconditions), len(seq.steps)))
            for n, step in enumerate(seq.steps, 1):
                print("  %2d %s" % (n, step.name))
        return 0

    from .service import Service              # imports pyepics: after the file is checked

    service = Service(config)
    signal.signal(signal.SIGTERM, lambda *a: service.stopping.set())
    signal.signal(signal.SIGINT, lambda *a: service.stopping.set())
    service.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
