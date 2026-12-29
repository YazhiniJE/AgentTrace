"""Bind a completed review to an exact snapshot without writing into evidence."""
import hashlib
import json
import os
import re
from pathlib import Path
from uuid import uuid4

from .evidence import FILES, bounded_read, directory, invalid_constant


def snapshot_key(path, hashes):
    return hashlib.sha256(json.dumps([path, hashes], sort_keys=True).encode()).hexdigest()


def snapshot(bundle):
    # Include absent tools: adding a missing log also invalidates an old review.
    root = directory(bundle)
    hashes = {}
    for name in FILES.values():
        path = root / name
        if path.exists() or path.is_symlink():
            hashes[name] = hashlib.sha256(bounded_read(root, name)).hexdigest()
    return snapshot_key(os.path.normcase(str(root)), hashes), hashes


def publish(bundle, destination, package):
    """Best effort only. A blocked input must never prevent an offline report."""
    if not (bundle / "report.json").is_file():
        return
    try:
        key, hashes = snapshot(bundle)
        records = package["evidence"]
        if not any(e["source"] == "run.json" for e in records):
            return
        if any(hashes.get(e["source"]) != e["sha256"] for e in records):
            return
        raw = bounded_read(destination, "diagnosis.json")
        index = destination.parent / ".monitor"
        index.mkdir(exist_ok=True)
        directory(index)
        temp = index / uuid4().hex
        with temp.open("x", encoding="utf8") as stream:
            json.dump([destination.name, hashlib.sha256(raw).hexdigest()], stream)
        temp.replace(index / key)
    except (OSError, ValueError):
        return


def lookup(bundle, reports):
    root = Path(reports)
    if not (root / ".monitor").exists():
        return None
    index = directory(directory(root) / ".monitor")
    key, hashes = snapshot(bundle)
    if not (index / key).exists():
        # Accept previously published entries that used the original path casing.
        key = snapshot_key(str(directory(bundle)), hashes)
        if not (index / key).exists():
            return None
    name, digest = json.loads(bounded_read(index, key))
    if not re.fullmatch(r"diagnosis-[0-9a-f]{12}", name):
        raise ValueError("Invalid review reference")
    raw = bounded_read(directory(root / name), "diagnosis.json")
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Changed review")
    package = json.loads(raw, parse_constant=invalid_constant)
    if package["review"]["changes_applied"] is not False or package["guardrails"]["read_only"] is not True:
        raise ValueError("Invalid review gate")
    return package
