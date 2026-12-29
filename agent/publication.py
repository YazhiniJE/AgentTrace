"""Independent publication checks for fresh batch outputs."""
def source_total(columns, rows, contract):
    """Only supported whole-unit aggregation contracts can certify revenue."""
    if len(set(columns)) != len(columns) or any(None in row for row in rows):
        return None
    try:
        if contract.get("aggregation") == "sum_amount" and "amount" in columns:
            return sum(int(row["amount"]) for row in rows)
        if {"quantity", "unit_price", "status"} <= set(columns):
            total = 0
            for row in rows:
                quantity, price = int(row["quantity"]), int(row["unit_price"])
                if quantity <= 0 or price < 0 or row["status"] not in {"completed", "cancelled"}:
                    return None
                if row["status"] == "completed":
                    total += quantity * price
            return total
    except (ValueError, TypeError):
        return None
    return None


def publication_issue(store):
    """Require matching identities, counts and independently aggregated values."""
    run, metrics, report = (store.first(k) for k in ("run", "metrics", "report"))
    batch = run.get("batch_id")
    if not batch or metrics.get("batch_id") != batch or metrics.get("fresh") is not True:
        return "Missing or stale batch metrics"
    if report.get("batch_id") != batch or metrics.get("report_batch_id", batch) != batch:
        return "Published output missing or from another batch"
    count = report.get("row_count")
    if count is None or count != metrics.get("report_rows"):
        return "Published count and metrics disagree"
    source, manifest = store.first("source"), store.first("manifest")
    if manifest.get("batch_id", batch) != batch:
        return "Source manifest belongs to another batch"
    if "report_revenue" in metrics or "revenue" in report or "source_revenue" in manifest:
        if count != source.get("rows") or count != manifest.get("expected_rows") or count != metrics.get("expected_rows"):
            return "Source, manifest and published counts do not reconcile"
        value = source.get("computed_revenue")
        if value is None or not value == manifest.get("source_revenue") == metrics.get("report_revenue") == report.get("revenue"):
            return "Source, manifest and published revenue do not reconcile"
        if source.get("contract_violations"):
            return "Source contract violations require review"
    return None
