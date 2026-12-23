# One monitoring stream for different platforms

Use one investigator process for all workloads. A read-only exporter converts monitoring events into JSON Lines. Each line describes one completed execution or monitoring window and one numeric check. A platform name, simulator, scenario and separate deployment are unnecessary.

Replay the [two synthetic snapshots](../examples/telemetry.jsonl) from the project root.

```bash
python investigate.py --stream < examples/telemetry.jsonl
```

In PowerShell use `Get-Content examples/telemetry.jsonl | python investigate.py --stream`. For live use pipe the output of your monitoring exporter to the same command. Flush one line per window. The process reads until EOF, investigates breaches and prints the review path before reading the next snapshot.

| Field | Exporter supplies |
|---|---|
| batch_id, timestamp | Unique technical execution ID and ISO time at window close |
| steps | List of component IDs under component, status SUCCESS, FAILED, SKIPPED or UNKNOWN, and optional upstream list of other component IDs |
| signal | Target component, metric name, observed and expected numbers, rule max, min or equals. A breach means above maximum, below minimum or unequal respectively |
| logs | Timestamped component events. A failed event uses event set to failed |
| observations | Timestamped component readings with source_kind and baseline and reading objects. See agent/telemetry.py for supported pairs |
| changes, code | Optional timestamped component records using the projected fields in agent/evidence.py |

Keep each line under 1 MB, with up to 250 steps and 250 rows per evidence type. Use sanitized technical IDs and measurements only. Keep source logs in your monitoring system. Temporary projected bundles are deleted after processing. Review reports persist in reports. Invalid snapshots are skipped with a warning and a nonzero exit at EOF.

News checks maximum article age. Sports checks minimum updates per minute with two upstream components. Both use the same collector. A new business metric needs only a check in the input. A new vendor format needs a mapping. New failure mechanisms may need additional diagnostic rules. A breach without supporting evidence can remain unresolved. The exporter must emit stale or missing feed checks independently if the feed stops entirely. This process does not poll websites, infer internal dependencies from public content, or join raw events across lines.
