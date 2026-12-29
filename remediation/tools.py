"""Read the optional, explicitly supplied, redacted remediation target snapshot.

No repository checkout, arbitrary path lookup or source execution is performed.
"""
import ast
import difflib
import hashlib
import json
import re
from pathlib import PurePosixPath

from agent.evidence import bounded_read, directory, contains_injection, redact, identifier

TARGET_FILE = "remediation_targets.json"
MAX_TEXT = 6000


def safe_source(text):
    # Scan each line instead of using the evidence reader's 1000-character cap.
    if not isinstance(text, str) or len(text) > MAX_TEXT or contains_injection(text):
        return False
    if any(redact(line) != line for line in text.splitlines()):
        return False
    return not re.search(r"(?i)\b(password|passwd|secret|token|credential|api.?key|private.?key)\b", text)


def read_targets(bundle, diagnosis):
    """Return records for this execution only, with provenance and a scoped target."""
    if bundle is None:
        return [], "Target snapshot not supplied"
    try:
        root = directory(bundle)
        if not (root / TARGET_FILE).exists():
            return [], "Target snapshot not supplied"
        raw = bounded_read(root, TARGET_FILE)
        records = json.loads(raw)
        if not isinstance(records, list) or len(records) > 20:
            raise ValueError("Invalid targets")
        signals = diagnosis['incident']['signals']
        batches = {row.get('batch_id') for row in signals if row.get('batch_id')}
        component = diagnosis['diagnosis']['first_affected_component']
        digest = hashlib.sha256(raw).hexdigest()
        output = []
        for index, record in enumerate(records, 1):
            if not isinstance(record, dict) or record.get('component') != component or record.get('batch_id') not in batches:
                continue
            fields = ('component', 'batch_id', 'repository', 'path', 'language', 'current_revision', 'previous_revision', 'current', 'previous')
            data = {key: record[key] for key in fields if key not in ('previous','previous_revision')}
            data['previous'] = record.get('previous', data['current'])
            data['previous_revision'] = record.get('previous_revision', data['current_revision'])
            for key in ('component', 'batch_id', 'current_revision', 'previous_revision'):
                if key.endswith('revision') and type(data[key]) is int:
                    data[key] = str(data[key])
                identifier(data[key])
            if not re.fullmatch(r'[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*', data['repository']):
                raise ValueError('Invalid repository identifier')
            path = PurePosixPath(data['path'])
            if path.is_absolute() or '..' in path.parts or not re.fullmatch(r'[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*', data['path']):
                raise ValueError('Unsafe target path')
            if data['language'] not in ('python', 'json', 'sql') or not all(safe_source(data[key]) for key in ('current', 'previous')):
                raise ValueError('Unsafe or unsupported snapshot')
            if any(redact(data[key]) != data[key] for key in ('component','repository','path','current_revision','previous_revision')) or contains_injection(data):
                raise ValueError('Untrusted target snapshot')
            output.append(dict(id=f'E-remediation-{index:03d}', source=TARGET_FILE, record=index, sha256=digest, data=data))
        return output, 'Target snapshots retrieved' if output else 'No target snapshot matched this execution'
    except (OSError, ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        return [], 'Target snapshot rejected by safety or format checks'


def proposed_diff(record, replacement=None):
    data = record['data']
    text = data['previous'] if replacement is None else replacement
    lines = difflib.unified_diff(data['current'].splitlines(keepends=True), text.splitlines(keepends=True),
                                fromfile='a/' + data['path'], tofile='b/' + data['path'])
    return ''.join(line if line.endswith('\n') else line+'\n\\ No newline at end of file\n' for line in lines)


def syntax_check(record):
    """Parse only, never execute source code or SQL."""
    data = record['data']
    try:
        if data['language'] == 'python':
            ast.parse(data['previous'])
        elif data['language'] == 'json':
            from agent.evidence import invalid_constant
            json.loads(data['previous'], parse_constant=invalid_constant)
        else:
            try:
                import sqlglot
            except ImportError:
                return False, 'SQL parser unavailable; install SQLGlot for SQL verification'
            if not sqlglot.parse(data['previous']):
                return False, 'Empty SQL snapshot'
    except Exception:
        return False, 'Proposed snapshot did not parse'
    return True, 'Proposed snapshot parsed successfully; behavior has not been executed'


def matching_target_evidence(diagnosis, snapshot):
    """Bind a target to a cited change or a corroborated one-field config delta."""
    data = snapshot['data']
    refs = set(diagnosis['diagnosis'].get('evidence_ids', []))
    changes = [r for r in diagnosis['evidence'] if r['source'] == 'changes.json' and
               r['data'].get('component') == data['component'] and
               r['data'].get('batch_id', data['batch_id']) == data['batch_id'] and
               str(r['data'].get('current_version')) == data['current_revision'] and
               str(r['data'].get('previous_version')) == data['previous_revision']]
    cited = [r['id'] for r in changes if r['id'] in refs]
    if cited:
        return cited
    if not changes or data['language'] != 'json':
        return []
    try:
        current, previous = json.loads(data['current']), json.loads(data['previous'])
        if not isinstance(current, dict) or not isinstance(previous, dict) or current.keys() != previous.keys():
            return []
        fields = [key for key in current if current[key] != previous[key]]
        if len(fields) != 1:
            return []
        field = fields[0]
        from agent.evidence import instant
        for row in diagnosis['evidence']:
            d = row['data']; c = d.get('comparison', {})
            if (row['id'] not in refs or d.get('component') != data['component'] or d.get('batch_id') != data['batch_id'] or
                    c.get('attribute') != field or c.get('actual') != current[field] or c.get('expected') != previous[field]):
                continue
            for change in changes:
                if change['data'].get('timestamp') and d.get('timestamp') and instant(change['data']['timestamp']) <= instant(d['timestamp']):
                    return [change['id'], row['id']]
    except (ValueError, TypeError, KeyError):
        pass
    return []


def inspect_changes(bundle, diagnosis):
    """Read additional change metadata using the established Level 1 scope."""
    if bundle is None or not diagnosis['incident']['signals']:
        return [], 'No incident bundle available'
    from agent.evidence import EvidenceStore
    from agent.workflow import select_alerts
    try:
        store = EvidenceStore(bundle, max_calls=5)
        for kind in ('alerts','config','run'):
            store.read(kind)
        selected = select_alerts(store, diagnosis['incident']['signals'][0]['alert_id'])
        if [r['data'] for r in selected] != diagnosis['incident']['signals']:
            return [], 'Incident scope changed'
        prior = {r['id']:r for r in diagnosis['evidence']}
        if any(r['id'] in prior and prior[r['id']]['sha256'] != r['sha256'] for r in store.all()):
            return [], 'Diagnosis source snapshot changed'
        for kind in ('changes','code'):
            store.read(kind)
        additions = [r for r in store.all() if r['id'] not in prior and r['source'] in ('changes.json','code_snapshot.json')]
        if any(r['id'] in prior and prior[r['id']]['sha256'] != r['sha256'] for r in store.all()):
            return [], 'Diagnosis source snapshot changed'
        return additions, 'Additional scoped change metadata retrieved' if additions else 'No additional change metadata available'
    except (OSError, ValueError, KeyError, TypeError):
        return [], 'Additional change metadata unavailable'
