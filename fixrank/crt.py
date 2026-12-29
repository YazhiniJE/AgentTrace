"""Compare schema remediation candidates using bounded copies of captured data."""
import csv
import hashlib
import io
import json

from agent.evidence import bounded_read, directory, summarize_rows

LIMITATION = ("Tests the captured CSV against the declared schema, field constraints, "
              "row count and source total. Production execution is not authorized.")


def test_schema_candidates(bundle, diagnosis):
    records = {row["source"]: row for row in diagnosis["evidence"]}
    required_sources = {"platform.json", "source.csv", "source_manifest.json"}
    if not bundle or not required_sources <= records.keys():
        return {"status": "not_run", "reason": "Scoped source, schema and manifest are required."}
    result = {"status": "not_run", "limitation": LIMITATION, "trials": [], "tool_calls": 0,
              "evidence_ids": [records[name]["id"] for name in sorted(required_sources)]}
    try:
        root = directory(bundle)
        raw = {}
        for name in required_sources:
            result["tool_calls"] += 1
            contents = bounded_read(root, name)
            if hashlib.sha256(contents).hexdigest() != records[name]["sha256"]:
                raise ValueError("Evidence snapshot changed")
            raw[name] = contents.decode("utf-8-sig")
        config = json.loads(raw["platform.json"])
        manifest = records["source_manifest.json"]["data"]
        mapping = manifest.get("field_mapping", {})
        reader = csv.DictReader(io.StringIO(raw["source.csv"]))
        columns = reader.fieldnames or []
        rows = list(reader)
        required = set(config.get("expected_schema", []))
        missing = required - set(columns)
        if len(missing) != 1 or len(set(columns)) != len(columns) or any(None in row or None in row.values() for row in rows):
            return dict(result, reason="A single missing field and well-formed source are required.")
        field = next(iter(missing))
        delivered = mapping.get("delivered")
        # Test the rename only if the producer and consumer agree on semantics.
        platform = records["platform.json"]["data"]
        semantics = platform.get("field_semantics", {}).get(field, {})
        owners = {node.get("owner") for node in platform.get("components", []) if node.get("kind") == "source"}
        declared = (mapping.get("required") == field and delivered in columns
                    and bool(mapping.get("meaning")) and mapping["meaning"] == semantics.get("meaning")
                    and bool(mapping.get("unit")) and mapping["unit"] == semantics.get("unit")
                    and bool(mapping.get("owner")) and mapping["owner"] in owners)
        for fix in ("keep_original", "add_empty_field", "rename_field"):
            if fix == "rename_field" and not declared:
                result["trials"].append({"fix": fix, "status": "not_run", "reason": "Producer field meaning, units or ownership are not confirmed."})
                continue
            new_columns = columns.copy()
            new_rows = [row.copy() for row in rows]
            if fix == "add_empty_field":
                new_columns.append(field)
                for row in new_rows:
                    row[field] = ""
            elif fix == "rename_field":
                new_columns[new_columns.index(delivered)] = field
                for row in new_rows:
                    row[field] = row.pop(delivered)
            # No writes, and the private row contents are not exported.
            summary = summarize_rows(new_columns, new_rows, {"data_contract": config.get("data_contract", {})})
            checks = {"schema_matches": set(new_columns) == required,
                      "rows_preserved": summary["rows"] == len(rows) == manifest.get("expected_rows"),
                      "contract_valid": summary["constraints_evaluated"] and not summary["contract_violations"],
                      "total_reconciles": summary["computed_revenue"] is not None
                                          and summary["computed_revenue"] == manifest.get("source_revenue")}
            result["trials"].append({"fix": fix, "status": "passed" if all(checks.values()) else "failed",
                                      "checks": checks, "row_count": summary["rows"],
                                      "computed_revenue": summary["computed_revenue"]})
        result["status"] = "completed"
        return result
    except (OSError, UnicodeError, ValueError, TypeError, KeyError, AttributeError, csv.Error):
        return dict(result, reason="Captured evidence was unavailable, changed or invalid.")
