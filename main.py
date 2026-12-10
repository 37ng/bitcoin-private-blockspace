import argparse
import importlib.util
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = os.path.dirname(os.path.abspath(__file__))
PROG = os.path.basename(__file__)

sys.path.insert(0, os.path.join(ROOT, "utils"))

import config

GROUPS = [
    ("broker", [
        ("fetch-ms", "broker/fetch_ms.py",
         "download acceleration history from mempool.space"),
        ("run-ms", "broker/run_ms.py",
         "build the off-chain spend tables"),
    ]),
    ("chain", [
        ("fetch-onchain-blocks", "chain/onchain/revenue.py",
         "raw blocks with coinbase addresses, from BigQuery"),
        ("export-onchain-revenue", "chain/onchain/revenue.py",
         "subsidy and fees per pool in 4,375-block bars"),
        ("run-bars", "chain/bars.py",
         "floor, non-relayable and assumed, from BigQuery, per bar"),
    ]),
    ("utils", [
        ("delete-dataset", "utils/delete_dataset.py",
         "drop the BigQuery working dataset"),
    ]),
]

COMMANDS = {name: path for _group, items in GROUPS for name, path, _what in items}


def month(value):
    try:
        datetime.strptime(value, "%Y-%m")
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value} is not a YYYY-MM month")
    return value


def fetch_ms(module, argv):
    parser = argparse.ArgumentParser(
        description="with no flag, fetch every month after the newest file in "
                    "broker/data, up to the last complete month")
    parser.add_argument("--month", type=month, metavar="YYYY-MM",
                        help="fetch this month alone")
    parser.add_argument("--from", dest="from_month", type=month,
                        metavar="YYYY-MM", help="fetch this month and later")
    parser.add_argument("--to", dest="to_month", type=month, metavar="YYYY-MM",
                        help="stop after this month")
    args = parser.parse_args(argv)

    if args.month and (args.from_month or args.to_month):
        parser.error("--month does not go with --from or --to")
    if bool(args.from_month) != bool(args.to_month):
        parser.error("--from and --to go together")

    if args.month:
        module.fetch_ms(args.month)
    elif args.from_month:
        module.fetch_ms_range(args.from_month, args.to_month)
    else:
        module.fetch_missing_ms()


def run_ms(module, argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path,
                        default=module.DATA_DIR)
    parser.add_argument("--out", type=Path,
                        default=module.OUTPUT_PATH)
    args = parser.parse_args(argv)

    module.run(args.data_dir, args.out)






def fetch_onchain_blocks(module, argv):
    parser = argparse.ArgumentParser(
        description="with no flag, cover START_DATE to END_DATE from config")
    parser.add_argument("--month", type=month, metavar="YYYY-MM",
                        help="this month alone")
    parser.add_argument("--from", dest="from_month", type=month,
                        metavar="YYYY-MM", help="this month and later")
    parser.add_argument("--to", dest="to_month", type=month, metavar="YYYY-MM",
                        help="up to and including this month")
    parser.add_argument("--raw-dir", default=module.RAW_DIR,
                        help="where the YYYY-MM.json block files go")
    parser.add_argument("--dry-run", action="store_true",
                        help="report the bytes the query scans and stop")
    parser.add_argument("--yes", action="store_true",
                        help="do not ask before spending")
    args = parser.parse_args(argv)

    if args.month and (args.from_month or args.to_month):
        parser.error("--month does not go with --from or --to")
    if args.month:
        config.set_month(args.month)
    elif args.from_month or args.to_month:
        start = f"{args.from_month}-01" if args.from_month else config.START_DATE
        end = config.END_DATE
        if args.to_month:
            year, mon = int(args.to_month[:4]), int(args.to_month[5:])
            end = f"{year + mon // 12}-{mon % 12 + 1:02d}-01"
        config.set_window(start, end)

    return module.fetch(args.raw_dir, dry=args.dry_run, yes=args.yes)


def export_onchain_revenue(module, argv):
    parser = argparse.ArgumentParser(
        description="name pools from the raw block files and write the result")
    parser.add_argument("--raw-dir", default=module.RAW_DIR,
                        help="the YYYY-MM.json files fetch-onchain-blocks wrote")
    parser.add_argument("--out", default=module.OUTPUT_PATH)
    args = parser.parse_args(argv)

    return module.export(args.out, raw_dir=args.raw_dir)



def run_bars(module, argv):
    parser = argparse.ArgumentParser(
        description="BAR is the first block of a 4,375-block onchain bar")
    parser.add_argument("--from", dest="first", type=int, required=True,
                        metavar="BAR")
    parser.add_argument("--to", dest="last", type=int, metavar="BAR",
                        help="the last bar to run; --from alone runs one")
    parser.add_argument("--dry-run", action="store_true",
                        help="report the bytes the scan takes and stop")
    parser.add_argument("--yes", action="store_true",
                        help="do not ask before spending")
    args = parser.parse_args(argv)

    return module.run(args.first, args.last or args.first,
                      dry=args.dry_run, yes=args.yes)

HANDLERS = {
    "fetch-ms": fetch_ms,
    "run-ms": run_ms,
    "fetch-onchain-blocks": fetch_onchain_blocks,
    "export-onchain-revenue": export_onchain_revenue,
    "run-bars": run_bars,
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
