import argparse
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
PROG = os.path.basename(__file__)

sys.path.insert(0, os.path.join(ROOT, "utils"))

GROUPS = [
    ("broker", [
        ("run-ms", "broker/run_ms.py",
         "accelerator bidBoost per pool, for the onchain bars it lacks"),
    ]),
    ("chain", [
        ("run-onchain", "chain/onchain/revenue.py",
         "subsidy and fees per pool, for the complete bars it lacks"),
        ("run-bars", "chain/bars.py",
         "floor, non-relayable and assumed per bar, from BigQuery"),
        ("run-reasons", "chain/reasons.py",
         "non-relayable payment per refusal reason, for bars without one"),
    ]),
    ("utils", [
        ("delete-dataset", "utils/delete_dataset.py",
         "drop the BigQuery working dataset"),
    ]),
]

COMMANDS = {name: path for _group, items in GROUPS for name, path, _what in items}


def run_ms(module, argv):
    argparse.ArgumentParser().parse_args(argv)
    module.run()


def run_onchain(module, argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true",
                        help="report the bytes the bars would scan and stop")
    parser.add_argument("--yes", action="store_true",
                        help="do not ask before spending")
    args = parser.parse_args(argv)

    return module.run(dry=args.dry_run, yes=args.yes)


def run_bars(module, argv):
    parser = argparse.ArgumentParser(
        description="process 4,375-block bars, newest first, until the month's "
                    "limit would run out")
    parser.add_argument("--dry-run", action="store_true",
                        help="report the next bar's scan and stop")
    args = parser.parse_args(argv)

    return module.run(dry=args.dry_run)


def run_reasons(module, argv):
    parser = argparse.ArgumentParser(
        description="split each non-relayable bar's payment by refusal reason")
    parser.add_argument("--dry-run", action="store_true",
                        help="report the next bar's scan and stop")
    args = parser.parse_args(argv)

    return module.run(dry=args.dry_run)


HANDLERS = {
    "run-ms": run_ms,
    "run-onchain": run_onchain,
    "run-bars": run_bars,
    "run-reasons": run_reasons,
}


def usage(stream=sys.stdout):
    print(f"usage: {PROG} <command> [args]\n", file=stream)
    for group, items in GROUPS:
        print(group, file=stream)
        for name, _path, what in items:
            print(f"  {name:20s} {what}", file=stream)
        print(file=stream)
    print(f"`{PROG} <command> --help` lists the flags of one command",
          file=stream)


def load(script):
    sys.path.insert(0, os.path.dirname(script))
    module_name = os.path.splitext(os.path.basename(script))[0]
    spec = importlib.util.spec_from_file_location(module_name, script)

    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load module from {script}")

    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def run(name, argv):
    script = os.path.join(ROOT, COMMANDS[name])
    sys.argv = [f"{PROG} {name}"] + argv
    module = load(script)
    handler = HANDLERS.get(name)
    if handler:
        return handler(module, argv)
    return module.main()


def main():
    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help", "help"):
        usage()
        return 0

    name, rest = argv[0], argv[1:]
    if name not in COMMANDS:
        print(f"unknown command: {name}\n", file=sys.stderr)
        usage(sys.stderr)
        return 2

    return run(name, rest) or 0


if __name__ == "__main__":
    sys.exit(main())
