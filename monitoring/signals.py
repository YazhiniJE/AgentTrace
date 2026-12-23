"""Simple downstream monitors, independent of the simulator's scenario name."""


def observe(batch_id, report, manifest, previous, sla):
    signals = []

    def add(metric, observed, expected, message):
        signals.append({
            "alert_id": f"{batch_id}:{metric}",
            "component": "sales_report",
            "metric": metric,
            "observed": observed,
            "expected": expected,
            "message": message,
        })

    if sla["report_must_match_latest_batch"] and report["batch_id"] != batch_id:
        add("report_freshness", report["batch_id"], batch_id,
            "Sales report did not refresh for the scheduled batch")
    elif sla["record_count_must_match_source_manifest"] and (
        report["row_count"] != manifest["expected_rows"]
    ):
        add("record_count", report["row_count"], manifest["expected_rows"],
            "Report row count differs from the source manifest")

    if previous["revenue"] > 0:
        threshold = previous["revenue"] * (1 - sla["revenue_drop_fraction"])
        if report["revenue"] < threshold:
            add("revenue_drop", report["revenue"], threshold,
                "Report revenue fell below the previous batch threshold")
    return signals
