
"""
Counterfactual Remediation Twin (CRT)
Tests schema remediation in an isolated copy.
Never modifies original incident evidence.
"""

import csv
import tempfile
from pathlib import Path


def test_schema_fix(source_file, required_fields, aliases):

    source_file = Path(source_file)

    if not source_file.is_file():
        return {
            "status": "NOT_TESTED",
            "reason": "Source file unavailable"
        }

    try:
        with tempfile.TemporaryDirectory() as temp_dir:

            test_file = Path(temp_dir) / "test_source.csv"

            with source_file.open(
                "r", newline="", encoding="utf-8"
            ) as file:
                reader = csv.DictReader(file)
                rows = list(reader)
                columns = list(reader.fieldnames or [])

            # Apply only explicitly defined field mappings
            for old_name, new_name in aliases.items():

                if old_name in columns:

                    if new_name in columns:
                        return {
                            "status": "FAIL",
                            "reason": "Target field already exists"
                        }

                    columns[columns.index(old_name)] = new_name

                    for row in rows:
                        row[new_name] = row.pop(old_name)

            with test_file.open(
                "w", newline="", encoding="utf-8"
            ) as file:
                writer = csv.DictWriter(
                    file, fieldnames=columns
                )
                writer.writeheader()
                writer.writerows(rows)

            # Validate the simulated result
            with test_file.open(
                "r", newline="", encoding="utf-8"
            ) as file:
                reader = csv.DictReader(file)
                result_rows = list(reader)
                result_columns = reader.fieldnames or []

            missing = [
                field for field in required_fields
                if field not in result_columns
            ]

            empty_values = [
                field for field in required_fields
                if field in result_columns
                and any(not row.get(field, "").strip()
                        for row in result_rows)
            ]

            passed = (
                not missing
                and not empty_values
                and len(result_rows) == len(rows)
            )

            return {
                "status": "PASS" if passed else "FAIL",
                "simulation": "isolated",
                "rows_preserved": len(result_rows) == len(rows),
                "missing_fields": missing,
                "empty_fields": empty_values,
                "original_modified": False
            }

    except (OSError, csv.Error, UnicodeError, ValueError) as exc:
        return {
            "status": "NOT_TESTED",
            "reason": type(exc).__name__
        }


if __name__ == "__main__":

    source = Path(
        "runtime/692836f8b54c/692836f8b54c-0002/source.csv"
    )

    result = test_schema_fix(
        source,
        required_fields=["unit_price"],
        aliases={"price_per_unit": "unit_price"}
    )

    print("\nCRT SCHEMA TEST")
    print("----------------")
    for key, value in result.items():
        print(f"{key}: {value}")
