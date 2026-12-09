"""Deterministic evidence classification for two independent synthetic sources."""
from datetime import datetime, timezone
from fractions import Fraction
from collections import defaultdict
import re

STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
STATES = {"ok", "error"}


def expect(condition, message):
    if not condition:
        raise ValueError(message)


def epoch(value):
    expect(isinstance(value, str) and STAMP.fullmatch(value), "UTC timestamps must use YYYY-MM-DDTHH:MM:SSZ")
    return int(datetime.fromisoformat(value[:-1] + "+00:00").timestamp())


def stamp(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat().replace("+00:00", "Z")


def fields(row, names):
    expect(isinstance(row, dict) and row.keys() == names, "expected fields: " + ", ".join(sorted(names)))


def classify(aggregate, traces, floor, threshold):
    sample = len(traces)
    if aggregate is None:
        return "telemetry_gap", "low", "request aggregate missing, regardless of sampled traces"
    total, errors = aggregate
    if sample > total or traces.count("error") > errors or traces.count("ok") > total-errors:
        return "source_conflict", "low", "sample counts cannot be a subset of aggregate outcomes"
    if not total:
        return "no_traffic", "low", "aggregate reports no traffic; availability cannot be inferred"
    if sample < floor:
        return "telemetry_gap", "low", "distinct samples below evidence floor"
    a, b = Fraction(errors, total), Fraction(traces.count("error"), sample)
    if min(a, b) >= threshold:
        return "suspected_outage", "high", "both independent source rates reach the outage threshold"
    if max(a, b) < threshold:
        return "healthy_signal", "high", "both independent source rates are below the outage threshold"
    return "source_conflict", "low", "source rates disagree about the outage threshold"


def reconcile(raw):
    fields(raw, {"start", "end", "window_s", "trace_clock_ahead_s", "min_samples",
                 "outage_threshold_pct", "aggregates", "traces"})
    start, end = epoch(raw["start"]), epoch(raw["end"])
    interval, offset = raw["window_s"], raw["trace_clock_ahead_s"]
    floor, threshold = raw["min_samples"], raw["outage_threshold_pct"]
    expect(type(interval) is int and interval > 0 and 0 < end-start <= interval*1000 and (end-start) % interval == 0,
           "use 1–1000 complete windows and a positive integer window_s")
    expect(type(offset) is int and abs(offset) <= 3600, "trace_clock_ahead_s must be integer seconds within ±3600")
    expect(type(floor) is int and floor > 0, "min_samples must be a positive integer")
    expect(type(threshold) is int and 1 <= threshold <= 100, "threshold must be an integer percentage from 1 to 100")
    expect(isinstance(raw["aggregates"], list) and isinstance(raw["traces"], list), "sources must be lists")
    buckets, samples, seen = {}, defaultdict(list), {}
    excluded = duplicates = 0
    for row in raw["aggregates"]:
        fields(row, {"at", "requests", "errors"})
        at, requests, errors = epoch(row["at"]), row["requests"], row["errors"]
        expect(start <= at < end and (at-start) % interval == 0, "aggregate must start on an in-range window boundary")
        expect(at not in buckets, "duplicate aggregate window")
        expect(type(requests) is int and type(errors) is int and 0 <= errors <= requests,
               "require integer requests and 0 <= errors <= requests")
        buckets[at] = requests, errors
    for row in raw["traces"]:
        fields(row, {"id", "at", "outcome"})
        name, at, outcome = row["id"], epoch(row["at"])-offset, row["outcome"]
        expect(isinstance(name, str) and name and isinstance(outcome, str) and outcome in STATES,
               "trace id must be nonempty and outcome must be ok or error")
        if name in seen:
            expect(seen[name] == (at, outcome), "conflicting reports for a trace id")
            duplicates += 1
            continue
        seen[name] = (at, outcome)
        if not start <= at < end:
            excluded += 1
            continue
        samples[start + ((at-start)//interval)*interval].append(outcome)
    report = []
    for at in range(start, end, interval):
        pair = buckets.get(at)
        trace = samples[at]
        state, confidence, explanation = classify(pair, trace, floor, Fraction(threshold, 100))
        report.append({"start": stamp(at), "end": stamp(at+interval), "state": state,
                       "confidence": confidence, "why": explanation,
                       "aggregate": None if pair is None else {"requests": pair[0], "errors": pair[1]},
                       "sample": {"requests": len(trace), "errors": trace.count("error")}})
    return {"trace_clock_ahead_s": offset, "excluded_traces": excluded, "duplicate_traces": duplicates,
            "windows": report, "gate": "pass" if all(w["state"] == "healthy_signal" for w in report) else "blocked"}
