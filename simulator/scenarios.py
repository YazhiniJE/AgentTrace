"""Test harness ONLY: produce synthetic orders and controlled faults.

The future investigation agent must not read the scenario selection or invoke
this module. It should use measured evidence from the run directory instead.
"""
import csv

SCENARIOS = ("normal", "schema", "missing", "duplicate", "invalid_price",
             "source_unavailable", "demand_dip")


def deliver(seed, destination, scenario):
    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown scenario: {scenario}")
    with seed.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        columns = list(reader.fieldnames)
        source = list(reader)

    # Legitimate lower demand: both source intent and delivered rows decrease.
    if scenario == "demand_dip":
        source = source[1:3]
    manifest = {
        "expected_rows": len(source),
        "source_revenue": sum(int(r["quantity"]) * int(r["unit_price"])
                              for r in source if r["status"] == "completed"),
        "schema_version": 2 if scenario == "schema" else 1,
    }
    rows = [dict(r) for r in source]
    if scenario == "schema":
        manifest["field_mapping"] = {
            "required": "unit_price", "delivered": "price_per_unit",
            "meaning": "price_per_item", "unit": "whole_INR", "owner": "commerce",
        }
        columns = ["price_per_unit" if c == "unit_price" else c for c in columns]
        for row in rows:
            row["price_per_unit"] = row.pop("unit_price")
    elif scenario == "missing":
        rows = rows[:2]
    elif scenario == "duplicate":
        rows.append(dict(rows[0]))
    elif scenario == "invalid_price":
        rows[0]["unit_price"] = ""
    elif scenario == "source_unavailable":
        return manifest  # No file arrives; ingestion records the failure.

    with destination.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    return manifest
