"""Read-only input tools. Files are untrusted, never executable.

The investigator receives summaries of CSV data, not customer records.
No network access, shell execution, write methods, or arbitrary paths exist here.
"""
import csv
import hashlib
import io
import json
import re
from datetime import date
from pathlib import Path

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
    return {"columns": columns, "rows": len(rows), "contract_violations":violations,
            "constraints_evaluated": bool(contract)}


class EvidenceStore:
    def __init__(self, root, max_calls=20):
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError("Bundle must be a directory")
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
            return []
        self.calls += 1
        path = self.root / FILES[kind]
        result, status = [], "ok"
        try:
            if not path.is_file():
                status = "missing"
            elif path.is_symlink() or not path.resolve().is_relative_to(self.root):
                status = "blocked"
                self.flags.append({"kind":"unsafe_path", "source":FILES[kind]})
            elif path.stat().st_size > MAX_BYTES:
                status = "oversized"
            else:
                raw = path.read_bytes()
                if len(raw) > MAX_BYTES:
                    raise ValueError("Evidence too large")
                digest = hashlib.sha256(raw).hexdigest()
                decoded = raw.decode("utf-8-sig")
                if kind == "source":
                    config = self.retrieved.get("config", [])
                    records = [csv_summary(decoded, config[0]["data"] if config else {})]
                elif path.suffix == ".jsonl":
                    records = [json.loads(x) for x in decoded.splitlines() if x.strip()]
                else:
                    records = json.loads(decoded)
                    records = records if isinstance(records, list) else [records]
                if len(records) > MAX_RECORDS:
                    status = "truncated"
                for i, record in enumerate(records[:MAX_RECORDS], 1):
                    if not isinstance(record, dict):
                        continue
                    if kind == "config":
                        for field in ("components","dependencies"):
                            if field in record and (not isinstance(record[field],list) or
                                any(not isinstance(x,dict) for x in record[field])):
                                raise ValueError("Invalid config structure")
                        if "expected_schema" in record and (not isinstance(record["expected_schema"],list)
                            or any(not isinstance(x,str) for x in record["expected_schema"])):
                            raise ValueError("Invalid schema")
                        for field in ("sla","data_contract"):
                            if field in record and not isinstance(record[field],dict):
                                raise ValueError("Invalid config structure")
                    if kind == "run" and "steps" in record and (not isinstance(record["steps"],list)
                        or any(not isinstance(x,dict) for x in record["steps"])):
                        raise ValueError("Invalid run structure")
                    if kind == "metrics" and record.get("actual_columns") is not None and (
                        not isinstance(record["actual_columns"],list) or any(not isinstance(x,str) for x in record["actual_columns"])):
                        raise ValueError("Invalid metric schema")
                    if kind == "alerts" and not isinstance(record.get("component"),str):
                        raise ValueError("Alert component must be a string")
                    eid = f"E-{kind}-{i:03d}"
                    if contains_injection(record):
                        self.flags.append({"kind":"possible_prompt_injection",
                                           "evidence_id":eid})
                    result.append({"id":eid, "source":FILES[kind],
                                   "record":i, "sha256":digest,
                                   "data":redact(record)})
        except (OSError, UnicodeError, ValueError, TypeError, KeyError, csv.Error):
            status = "unreadable"
            result = []
        self.retrieved[kind] = result
        self.trace.append({"event":"tool_call", "tool":f"read_{kind}", "status":status,
                           "evidence_ids":[r["id"] for r in result]})
        return result

    def data(self, kind):
        return [r["data"] for r in self.retrieved.get(kind, [])]

    def refs(self, *kinds):
        return [r["id"] for k in kinds for r in self.retrieved.get(k, [])]

    def first(self, kind):
        return next(iter(self.data(kind)), {})

    def all(self):
        return [r for records in self.retrieved.values() for r in records]
