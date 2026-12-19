# Service Telemetry Reconciliation

An AI-assisted portfolio reference for reconciling two independent synthetic telemetry feeds before interpreting a quiet dashboard. Request aggregates and sampled traces are joined in UTC windows, with explicit clock skew correction, sample deduplication, and an explanation per window. It uses no network, platforms, real operational data, or load testing.

## Setup and demo

Python 3.10+. No external dependencies.

```sh
python3 telemetry_reconcile.py fixtures/skew-and-gaps.json > report.json
python3 telemetry_reconcile.py fixtures/skew-and-gaps.json --gate
python3 -m unittest -v
```

Expected fixture output, in window order:

| UTC start | State | Confidence |
| --- | --- | --- |
| 12:00 | healthy_signal | high |
| 12:01 | suspected_outage | high |
| 12:02 | telemetry_gap | low |
| 12:03 | source_conflict | low |
| 12:04 | no_traffic | low |

The trace clock is 7 seconds ahead. A raw sample at 12:01:06Z belongs to the previous window, but 12:01:07Z corrects to the new window's first second. The fixture reports one excluded trace and one duplicate. The flagged CLI exits 1 because not all windows provide healthy evidence. A healthy gate exits 0; invalid data exits 2. Without the flag, a valid reconciliation exits 0 while leaving the same gate verdict in its JSON.

## Evidence rules and limits

Scenario JSON sets strict UTC start/end, window size in seconds, the signed trace-clock offset, a minimum distinct sample count, and an outage threshold percentage. Aggregates identify in-range window start times and include total and failed requests. Sample rows include one trace ID, UTC timestamp, and outcome (ok or error), assumed to measure the same eligible traffic population with at most one sampled trace per request. UTC windows are half-open. The offset is supplied, not estimated. Duplicate trace IDs with identical observations count once; conflicting repeats or overlapping aggregate starts are invalid.

If the aggregate is absent or samples are below the evidence floor, the simulator calls it a gap instead of guessing whether the service failed. An explicit zero-count aggregate without samples is a no-traffic window. Impossible sampled counts relative to the aggregate, or disagreement about which side of the threshold a rate falls on, are conflicts. Only when both sources agree and the evidence floor is met is confidence labeled high. That label is a deterministic policy, not a statistical interval: biased sampling, misconfigured timestamps, and correlated source loss can still mislead. Suspected outage means corroborated evidence, not verified service unavailability. The strict gate treats unknown states as non-passing rather than silently passing them.

## Continuous local monitoring

The same tool can monitor a real local file that a local exporter or script refreshes. In one terminal:

```sh
mkdir -p observations
python3 telemetry_reconcile.py observations/current.json --watch-output observations/report.json --poll-ms 250
```

In a second terminal, publish a complete snapshot via same-directory rename:

```sh
cp fixtures/skew-and-gaps.json observations/current.pending
mv observations/current.pending observations/current.json
cat observations/report.json
```

Allow one poll interval for the report to appear. Supply your own local observations by writing another complete snapshot to current.pending and replacing current.json again. The expected document fields are start/end as UTC strings ending in Z; window_s and trace_clock_ahead_s as integer seconds; min_samples and outage_threshold_pct as positive integers; aggregates as rows with at, requests, errors; and traces as rows with id, at, outcome. See the fixture for the complete schema. Each snapshot defines its own cutoff and full fixed window interval; wall-clock time never determines which observations are counted. An exporter may advance the cutoff with each snapshot. The output includes the verdict and all window evidence.

The monitor polls a local path (no network/contact), then hashes content and recomputes only for different valid input bytes. It writes a complete JSON file via a temporary neighbor and rename, so readers see an old or new complete report, not an intermediate one. Missing, oversized, or malformed snapshots are logged without dropping the last valid report. For a finite smoke run use --max-reports 1; otherwise use Ctrl+C to stop. In watch mode use the report's gate field rather than the one-shot --gate flag. Keep producer and report paths separate. This is near-real-time file monitoring, not an event stream: an update replaced before the next poll may be missed, paths should be local regular files, and inputs must fit the 16 MiB watch limit.

## Hosted verification

GitHub Actions runs the CLI and file-watch integration tests on trusted `main`. In the verified run, the live watcher kept its prior blocked report through malformed input, then published a passing report after a healthy snapshot replaced it. These are synthetic fixtures on an ephemeral runner, not a connection to production telemetry or an always-on service. [Successful workflow run](https://github.com/KALAISELVISENTHILKUMAR/service-telemetry-reconciliation/actions/runs/50444558383).
