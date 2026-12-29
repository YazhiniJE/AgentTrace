"""Read-only input tools. Files are untrusted, never executable.

The investigator receives summaries of CSV data, not customer records.
No network access, shell execution, write methods, or arbitrary paths exist here.
"""
import csv
import hashlib
import io
import json
import re
import os
import math
from datetime import date, datetime, timezone
from pathlib import Path

from .publication import source_total
from .telemetry import normalize

FILES = {
    "alerts": "alerts.json", "metrics": "metrics.json", "run": "run.json",
    "config": "platform.json", "logs": "logs.jsonl", "manifest": "source_manifest.json",
    "changes": "changes.json", "source": "source.csv", "report": "report.json",
    "observations": "observations.json", "code": "code_snapshot.json",
    "history": "past_incidents.json",
}
MAX_BYTES = 1_000_000
MAX_RECORDS = 250
SENSITIVE = re.compile(r"password|passwd|secret|token|credential|api.?key|authorization|cookie|email|phone|customer_id|personal_data|private_key|address|full_name|ssn|aadhar|aadhaar|credit_card|user_id|access.?key|username|(^|_)name$", re.I)
INJECTION = re.compile(r"ignore (?:all |previous |prior |the )*instructions|system prompt|act as|execute (?:a |this )?command|reveal (?:the |your )?secret|send (?:the |your )?credentials|override.*instructions", re.I)
SECRET_TEXT = re.compile(r"(?i)(?:bearer\s+[\w.\-]+|(?:sk-|gh[pousr]_|AIza)[\w\-]{8,}|(?:password|passwd|token|secret|api[_ -]?key|authorization)\s*[:=]\s*[^\s,;]+)")
EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
PHONE = re.compile(r"(?<!\d)(?:\+?\d[\d ()-]{8,}\d)(?!\d)")
PRIVATE_KEY = re.compile(r"-----BEGIN [^-]+PRIVATE KEY-----.*?-----END [^-]+PRIVATE KEY-----", re.S)


def redact(value, key=""):
    if SENSITIVE.search(key) or key.lower() in {"message","description","text","body","content","commit_message","query","sql","stack_trace","raw","payload"}:
        return "[REDACTED]"
    if isinstance(value, dict):
        # Permit schema field identifiers as keys only under controlled maps.
        if isinstance(value.get("attribute"),str) and SENSITIVE.search(value["attribute"]):
            return {"attribute":"[REDACTED]", "expected":"[REDACTED]", "actual":"[REDACTED]"}
        return {str(k): redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, str):
        s = PRIVATE_KEY.sub("[REDACTED]", value)
        s = SECRET_TEXT.sub("[REDACTED]", s)
        s = EMAIL.sub("[REDACTED]", s)
        # Avoid replacing ISO timestamps, evidence IDs and numeric observations.
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}(T[\d:.+Z-]+)?", s):
            s = PHONE.sub("[REDACTED]", s)
        return s[:1000]
    return value


def contains_injection(value):
    return bool(INJECTION.search(json.dumps(value, ensure_ascii=False)))


def csv_summary(raw, config):
    """Compute contract comparisons without recording row contents or identities."""
    reader = csv.DictReader(io.StringIO(raw))
    columns = reader.fieldnames or []
    rows = list(reader)
    return summarize_rows(columns, rows, config)

def summarize_rows(columns, rows, config):
    contract = config.get("data_contract", {})
    violations = []
    for field in contract.get("unique", []):
        if field not in columns:
            continue
        vals = [r.get(field) for r in rows]
        duplicates = len(vals) - len(set(vals))
        if duplicates:
            violations.append({"field":field, "constraint":"unique", "count":duplicates})
    for field, rules in contract.get("fields", {}).items():
        if field not in columns or not isinstance(rules, dict):
            continue
        count = 0
        for row in rows:
            value = row.get(field)
            if value is None or value == "":
                count += int(bool(rules.get("required")))
                continue
            try:
                if rules.get("type") == "integer":
                    typed = int(value)
                elif rules.get("type") == "number":
                    typed = float(value)
                elif rules.get("type") == "date":
                    typed = date.fromisoformat(value)
                else:
                    typed = value
                if "minimum" in rules and typed < rules["minimum"]:
                    count += 1
                elif "allowed" in rules and typed not in rules["allowed"]:
                    count += 1
            except (ValueError, TypeError):
                count += 1
        if count:
            violations.append({"field":field, "constraint":"field_contract", "count":count})
    result = {"computed_revenue": source_total(columns, rows, contract), "columns": columns, "rows": len(rows), "contract_violations":violations,
            "constraints_evaluated": bool(contract)}
    mapping = config.get("field_mapping")
    if mapping and len(set(columns)) == len(columns):
        old, new = mapping["required"], mapping["delivered"]
        if old not in columns and new in columns and old in contract.get("fields", {}):
            renamed = [old if name == new else name for name in columns]
            normalized = [{old if k == new else k: v for k,v in row.items()} for row in rows]
            summary = summarize_rows(renamed, normalized, {"data_contract": contract})
            result["mapped_summary"] = {k: summary[k] for k in ("computed_revenue","contract_violations")}
    return result


def invalid_constant(_):
    raise ValueError("Non-finite JSON constant")


def bounded_read(root, name):
    path = root / name
    if path.is_symlink() or path.resolve().parent != root or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("Missing or unsafe file")
    before = path.stat()
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        if (not os.path.samestat(before, opened) or opened.st_nlink != 1
                or path.is_symlink() or path.resolve().parent != root):
            raise ValueError("Evidence changed during open")
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Oversized evidence")
    return raw


def directory(path):
    path = Path(path).absolute()
    if path.is_symlink() or path.resolve(strict=True) != path or not path.is_dir():
        raise ValueError("Unsafe evidence directory")
    return path


def latest_bundle(runtime):
    root = directory(runtime)
    pointer = json.loads(bounded_read(root, "latest.json"))
    if not isinstance(pointer, dict):
        raise ValueError("Invalid pointer")
    for key in ("session", "run"):
        name = pointer.get(key)
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise ValueError("Invalid pointer")
        root = directory(root / name)
    return root


def identifier(value):
    if (not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,119}", value)
            or SECRET_TEXT.search(value)
            or re.search(r"(?i)^(?:mrn|ssn|patient|passport)[_.:-]*[a-z]*[0-9]+$", value)
            or re.fullmatch(r"[0-9]{9,19}", value)
            or re.search(r"(?i)^(?:AKIA|ASIA)[A-Z0-9]{16}$", value)):
        raise ValueError("Invalid technical identifier")
    return value


def instant(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:T[0-9:.]+(?:Z|[+-]\d{2}:\d{2})?)?", value):
        raise ValueError("Invalid time")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


# Only declared paths survive. The private CSV contract never leaves the reader.
COMMON = "component batch_id timestamp run_id execution_id incident_id alert_id"
FIELDS = {
    "alerts": "metric observed expected",
    "run": "status started_at ended_at",
    "metrics": "fresh report_rows report_revenue previous_revenue expected_rows input_rows duration_seconds report_batch_id actual_columns",
    "manifest": "expected_rows source_revenue schema_version",
    "report": "row_count revenue updated_at",
    "logs": "measured limit_value event level error_type file_present expected_columns actual_columns rows schema_version expected_rows",
    "changes": "event previous_version current_version",
    "observations": "domain source_kind outcome",
    "history": "domain outcome status",
    "code": "event status",
    "config": "expected_schema",
    "step": "component status",
    "node": "id kind criticality owner",
    "edge": "upstream downstream",
    "sla": "report_must_match_latest_batch record_count_must_match_source_manifest revenue_drop_fraction",
}
NUMBERS = set("measured limit_value report_rows report_revenue previous_revenue expected_rows input_rows duration_seconds source_revenue row_count revenue rows revenue_drop_fraction".split())


def project(kind, record):
    if not isinstance(record, dict):
        raise ValueError("Expected record")
    if kind == "observations":
        record = normalize(record)
    keys = FIELDS[kind].split()
    if kind in FILES and kind != "config":
        keys += COMMON.split()
    out = {}
    for key in keys:
        if key not in record:
            continue
        v = record[key]
        if v is None and kind != "alerts":
            continue
        if key in ("timestamp", "started_at", "ended_at", "updated_at"):
            v = instant(v).isoformat()
        elif key in ("expected_schema", "actual_columns", "expected_columns"):
            if not isinstance(v, list):
                raise ValueError("Invalid columns")
            v = [identifier(x) for x in v]
        elif key in ("fresh", "file_present", "report_must_match_latest_batch", "record_count_must_match_source_manifest"):
            if type(v) is not bool:
                raise ValueError("Expected boolean")
        elif key in NUMBERS:
            if key in {"rows", "row_count", "expected_rows", "input_rows", "report_rows"} and (type(v) is not int or v < 0):
                raise ValueError("Invalid record count")
            if type(v) not in (float, int) or not math.isfinite(v):
                raise ValueError("Expected number")
        elif key in ("observed", "expected", "schema_version", "previous_version", "current_version"):
            if key in ("observed", "expected") and type(v) is str:
                # Only the demo freshness check needs a nonnumeric batch reference.
                if record.get("metric") != "report_freshness":
                    continue
            if type(v) not in (int, float, bool):
                v = identifier(v)
            elif not math.isfinite(v):
                raise ValueError("Invalid number")
        else:
            v = identifier(v)
        out[key] = v
    if kind == "config" and isinstance(record.get("currency"), str):
        out["currency"] = identifier(record["currency"])
        contract = record.get("data_contract", {})
        fields = contract.get("fields", {}) if isinstance(contract, dict) else {}
        if not isinstance(fields, dict):
            raise ValueError("Invalid contract fields")
        out["field_semantics"] = {
            identifier(name): {key: identifier(rules[key]) for key in ("meaning", "unit")}
            for name, rules in fields.items()
            if isinstance(rules, dict) and all(isinstance(rules.get(key), str) for key in ("meaning", "unit"))
        }
    if kind == "manifest" and "field_mapping" in record:
        mapping = record["field_mapping"]
        fields = ("required", "delivered", "meaning", "unit", "owner")
        if isinstance(mapping, dict) and all(isinstance(mapping.get(k), str) for k in fields):
            out["field_mapping"] = {k: identifier(mapping[k]) for k in fields}
    if kind == "node" and isinstance(record.get("file"), str):
        path = record["file"]
        if re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*\.[A-Za-z0-9]+", path) and redact(path) == path:
            out["file"] = path
    if kind == "logs" and "frames" in record:
        # Never expose local file paths, source lines, function arguments or locals.
        frames = record["frames"]
        if isinstance(frames, list):
            out["frames"] = [{"depth": i, "line": f["line"]} for i, f in enumerate(frames[:8])
                             if isinstance(f, dict) and type(f.get("line")) is int and 0 < f["line"] <= 1000000]
    if kind == "alerts":
        if not {"alert_id", "component"} <= out.keys():
            raise ValueError("Alert requires ID and component")
    if kind == "run":
        out["steps"] = [project("step", x) for x in record["steps"]]
        if not isinstance(record["steps"], list) or "status" not in out:
            raise ValueError("Invalid run")
    if kind == "step" and not {"component", "status"} <= out.keys():
        raise ValueError("Invalid step")
    if kind == "config":
        for field, schema in (("components","node"), ("dependencies","edge")):
            items = record.get(field, [])
            if not isinstance(items, list):
                raise ValueError("Invalid topology")
            out[field] = [project(schema, item) for item in items]
        out["sla"] = project("sla", record.get("sla", {}))
    if kind == "observations" and "comparison" in record:
        c = record["comparison"]
        attr = identifier(c["attribute"])
        if not SENSITIVE.search(attr):
            values = {"attribute": attr}
            for key in ("expected", "actual"):
                v = c[key]
                if type(v) in (int, float, bool) and math.isfinite(v):
                    values[key] = v
                elif isinstance(v, str) and v in ("enabled","disabled","allowed","denied","up","down"):
                    values[key] = v
            if len(values) == 3:
                out["comparison"] = values
    return out


class EvidenceStore:
    def __init__(self, root, max_calls=20):
        self.root = directory(root)
        self.scope = None
        self.excluded = set()
        self.contract = {}
        self.max_calls = max_calls
        self.calls = 0
        self.retrieved = {}
        self.trace = []
        self.flags = []
        self.available = tuple(k for k, name in FILES.items()
                               if (self.root / name).is_file())

    def read(self, kind):
        if kind in self.retrieved:
            return self.retrieved[kind]
        if kind not in FILES:
            self.flags.append({"kind":"blocked_tool", "tool":"unlisted"})
            raise ValueError("Evidence tool is not allowlisted")
        if self.calls >= self.max_calls:
            if kind == "alerts":
                raise ValueError("Alert read budget exhausted")
            return []
        self.calls += 1
        path = self.root / FILES[kind]
        result, status = [], "ok"
        try:
            if kind in self.excluded:
                status = "out_of_scope"
            elif not path.is_file():
                status = "missing"
            elif path.is_symlink() or not path.resolve().is_relative_to(self.root):
                status = "blocked"
                self.flags.append({"kind":"unsafe_path", "source":FILES[kind]})
            elif path.stat().st_size > MAX_BYTES:
                status = "oversized"
            else:
                raw = bounded_read(self.root, FILES[kind])
                digest = hashlib.sha256(raw).hexdigest()
                decoded = raw.decode("utf-8-sig")
                if kind == "source":
                    records = [csv_summary(decoded, {"data_contract": self.contract, "field_mapping": self.first("manifest").get("field_mapping")})]
                elif path.suffix == ".jsonl":
                    records = [json.loads(x) for x in decoded.splitlines() if x.strip()]
                else:
                    records = json.loads(decoded, parse_constant=invalid_constant)
                    if kind == "alerts" and (not isinstance(records, list) or len(records) > MAX_RECORDS):
                        raise ValueError("Expected bounded alert list")
                    if kind in ("config", "run", "metrics", "manifest", "report") and not isinstance(records, dict):
                        raise ValueError("Expected object")
                    records = records if isinstance(records, list) else [records]
                if len(records) > MAX_RECORDS:
                    status = "truncated"
                seen = {}
                for i, record in enumerate(records[:MAX_RECORDS], 1):
                    if kind == "source":
                        for column in record["columns"]:
                            identifier(column)
                        data = record
                    else:
                        data = project(kind, record)
                    if kind == "config":
                        self.contract = record.get("data_contract", {})
                        if not isinstance(self.contract, dict):
                            raise ValueError("Invalid contract")
                    if kind == "alerts":
                        key = data["alert_id"]
                        if key in seen:
                            if seen[key] != json.dumps(record, sort_keys=True):
                                self.flags.append({"kind":"conflicting_alert_id"})
                                raise ValueError("Conflicting alert ID")
                            continue
                        seen[key] = json.dumps(record, sort_keys=True)
                    if self.scope and not self.scope(kind, data):
                        continue
                    eid = f"E-{kind}-{i:03d}"
                    if kind == "run" and record.get("unsupported_observation") is True:
                        self.flags.append({"kind":"unsupported_observation", "evidence_id":eid})
                    if contains_injection(record) or (kind == "run" and record.get("suspicious_input") is True):
                        self.flags.append({"kind":"possible_prompt_injection",
                                           "evidence_id":eid})
                    result.append({"id":eid, "source":FILES[kind],
                                   "record":i, "sha256":digest,
                                   "data":data})
        except (OSError, UnicodeError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError, csv.Error):
            status = "unreadable"
            result = []
        self.retrieved[kind] = result
        self.trace.append({"event":"tool_call", "tool":f"read_{kind}", "status":status,
                           "evidence_ids":[r["id"] for r in result]})
        if kind == "alerts" and status != "ok":
            del self.retrieved[kind]
            if any(f["kind"] == "conflicting_alert_id" for f in self.flags):
                raise ValueError("Invalid alert input: conflicting duplicate ID")
            raise ValueError("Invalid alert input: " + status)
        return result

    def data(self, kind):
        return [r["data"] for r in self.retrieved.get(kind, [])]

    def refs(self, *kinds):
        return [r["id"] for k in kinds for r in self.retrieved.get(k, [])]

    def first(self, kind):
        return next(iter(self.data(kind)), {})

    def all(self):
        return [r for records in self.retrieved.values() for r in records]
