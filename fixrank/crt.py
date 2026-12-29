
import csv
import tempfile
from pathlib import Path


def test_candidate(source_file, fix_type):
    source_file = Path(source_file)

    try:
        with source_file.open(
            "r", newline="", encoding="utf-8"
        ) as f:
            reader = csv.DictReader(f)
            rows = list(reader)
            columns = list(reader.fieldnames or [])

        original_count = len(rows)

        with tempfile.TemporaryDirectory() as temp:
            test_file = Path(temp) / "test.csv"

            if fix_type == "rename_field":
                if "price_per_unit" not in columns:
                    return {"fix": fix_type, "status": "FAIL"}

                if "unit_price" in columns:
                    return {"fix": fix_type, "status": "FAIL"}

                columns[columns.index("price_per_unit")] = "unit_price"

                for row in rows:
                    row["unit_price"] = row.pop("price_per_unit")

            elif fix_type == "add_empty_field":
                if "unit_price" not in columns:
                    columns.append("unit_price")
                    for row in rows:
                        row["unit_price"] = ""

            elif fix_type == "keep_original":
                pass

            with test_file.open(
                "w", newline="", encoding="utf-8"
            ) as f:
                writer = csv.DictWriter(f, fieldnames=columns)
                writer.writeheader()
                writer.writerows(rows)

            with test_file.open(
                "r", newline="", encoding="utf-8"
            ) as f:
                reader = csv.DictReader(f)
                result_rows = list(reader)
                result_columns = reader.fieldnames or []

            missing = "unit_price" not in result_columns

            invalid = 0
            if not missing:
                for row in result_rows:
                    try:
                        value = float(row["unit_price"])
                        if value < 0:
                            invalid += 1
                    except (ValueError, TypeError):
                        invalid += 1

            passed = (
                not missing
                and invalid == 0
                and len(result_rows) == original_count
            )

            return {
                "fix": fix_type,
                "status": "PASS" if passed else "FAIL",
                "rows_preserved": len(result_rows) == original_count,
                "invalid_values": invalid,
                "missing_field": missing
            }

    except (OSError, csv.Error, UnicodeError, ValueError) as exc:
        return {
            "fix": fix_type,
            "status": "NOT_TESTED",
            "reason": type(exc).__name__
        }


if __name__ == "__main__":

    source = Path(
        "runtime/692836f8b54c/692836f8b54c-0002/source.csv"
    )

    print("\nCRT - CANDIDATE COMPARISON")
    print("-------------------------")

    for fix in [
        "rename_field",
        "add_empty_field",
        "keep_original"
    ]:
        result = test_candidate(source, fix)
        print(result)
