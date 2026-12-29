
"""
Counterfactual Remediation Twin (CRT)
Isolated schema remediation and regression testing.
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

            original_row_count = len(rows)
            original_size = source_file.stat().st_size

            # Apply explicit schema mapping
            for old_name, new_name in aliases.items():

                if old_name in columns:

                    if new_name in columns:
                        return {
                            "status": "FAIL",
                            "reason": f"Both {old_name} and {new_name} exist"
                        }

                    columns[columns.index(old_name)] = new_name

                    for row in rows:
                        row[new_name] = row.pop(old_name)

            # Write isolated test copy
            with test_file.open(
                "w", newline="", encoding="utf-8"
            ) as file:
                writer = csv.DictWriter(
                    file, fieldnames=columns
                )
                writer.writeheader()
                writer.writerows(rows)

            # Read and validate simulated result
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

            empty_fields = [
                field for field in required_fields
                if field in result_columns
                and any(
                    not row.get(field, "").strip()
                    for row in result_rows
                )
            ]

            # Check unit_price values
            invalid_prices = 0

            if "unit_price" in result_columns:
                for row in result_rows:
                    try:
                        value = float(row["unit_price"])
                        if value < 0:
                            invalid_prices += 1
                    except (ValueError, TypeError):
                        invalid_prices += 1

            rows_preserved = (
                len(result_rows) == original_row_count
            )

            original_unchanged = (
    source_file.stat().st_size == original_size
)

            passed = (
                not missing
                and not empty_fields
                and invalid_prices == 0
                and rows_preserved
            )

            return {
                "status": "PASS" if passed else "FAIL",
                "simulation": "isolated",
                "rows_before": original_row_count,
                "rows_after": len(result_rows),
                "rows_preserved": rows_preserved,
                "missing_fields": missing,
                "empty_fields": empty_fields,
                "invalid_prices": invalid_prices,
                "original_modified": not original_unchanged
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

    print("\nCRT REGRESSION TEST")
    print("-------------------")

    for key, value in result.items():
        print(f"{key}: {value}")
