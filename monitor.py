"""Watch an atomically refreshed local observation file and retain last-good output."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time

from reconcile import reconcile

MAX_INPUT_BYTES = 16 * 1024 * 1024


def atomic_report(path, report):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.",
                                         mode="w", encoding="utf-8", delete=False) as file:
            temporary = Path(file.name)
            json.dump(report, file, indent=2, sort_keys=True)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def monitor(source, destination, poll_ms, max_reports=None):
    source, destination = Path(source), Path(destination)
    if source.resolve() == destination.resolve():
        raise ValueError("watch input and report output must be different files")
    if poll_ms < 1 or max_reports is not None and max_reports < 1:
        raise ValueError("poll and report count must be positive")
    if not destination.parent.is_dir() or destination.is_dir():
        raise ValueError("report path must have an existing parent directory and not be a directory")

    last_failure = None
    last_seen = None
    written = 0
    while True:
        try:
            with source.open("rb") as file:
                data = file.read(MAX_INPUT_BYTES + 1)
            if len(data) > MAX_INPUT_BYTES:
                raise ValueError("observation exceeds the 16 MiB watch limit")
            signature = hashlib.sha256(data).digest()
            if signature != last_seen:
                result = reconcile(json.loads(data))
        except (OSError, ValueError, OverflowError, RecursionError) as exc:
            failure = (type(exc).__name__, str(exc))
            if failure != last_failure:
                print(f"Waiting for valid observation; preserving previous report: {exc}",
                      file=sys.stderr, flush=True)
            last_failure = failure
        else:
            last_failure = None
            if signature != last_seen:
                atomic_report(destination, result)
                last_seen = signature
                written += 1
                print(f"refreshed {destination} ({result['gate']})", flush=True)
                if written == max_reports:
                    return 0
        time.sleep(poll_ms / 1000)
