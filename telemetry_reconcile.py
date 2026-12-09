"""Reconcile synthetic telemetry into UTC evidence windows."""
import argparse
import json
import sys
from reconcile import reconcile
from monitor import monitor


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario")
    parser.add_argument("--gate", action="store_true", help="exit 1 unless every window has a healthy signal")
    parser.add_argument("--watch-output", metavar="REPORT", help="continuously watch the local scenario and atomically update REPORT")
    parser.add_argument("--poll-ms", type=int, default=500, help="watch polling interval (default: 500 ms)")
    parser.add_argument("--max-reports", type=int, help="stop after this many valid distinct watch snapshots")
    args = parser.parse_args(argv)
    if args.watch_output:
        if args.gate:
            parser.error("--gate is a one-shot exit check; use the gate field in the watched report")
        try:
            return monitor(args.scenario, args.watch_output, args.poll_ms, args.max_reports)
        except KeyboardInterrupt:
            return 0
        except (OSError, ValueError) as exc:
            print(f"Watch failed: {exc}", file=sys.stderr)
            return 2
    if args.max_reports is not None:
        parser.error("--max-reports requires --watch-output")
    try:
        with open(args.scenario, encoding="utf-8") as source:
            report = reconcile(json.load(source))
    except (ValueError, OSError, OverflowError) as exc:
        print(f"Invalid input: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True, indent=2))
    return int(args.gate and report["gate"] != "pass")


if __name__ == "__main__":
    sys.exit(main())
