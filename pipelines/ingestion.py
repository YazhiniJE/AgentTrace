"""Read the delivered source batch; preserve the schema for investigation."""
import csv
from pathlib import Path


def ingest(path: Path):
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError("CSV header is missing")
        return list(reader.fieldnames), list(reader)
