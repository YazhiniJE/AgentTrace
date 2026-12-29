"""SQLite review records. Only the local approval database is writable."""
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from agent.evidence import redact


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


class Conflict(ValueError):
    pass


class ApprovalStore:
    def __init__(self, database):
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.executescript('''CREATE TABLE IF NOT EXISTS packages (
                id TEXT NOT NULL, revision INTEGER NOT NULL, source TEXT NOT NULL, created TEXT NOT NULL,
                body TEXT NOT NULL, digest TEXT NOT NULL, status TEXT NOT NULL,
                PRIMARY KEY (id, revision));
                CREATE TABLE IF NOT EXISTS decisions (
                id TEXT NOT NULL, revision INTEGER NOT NULL, timestamp TEXT NOT NULL,
                action TEXT NOT NULL, reviewer TEXT NOT NULL, comment TEXT NOT NULL,
                PRIMARY KEY (id, revision));''')

    def connect(self):
        db = sqlite3.connect(self.database, timeout=5)
        db.row_factory = sqlite3.Row
        return db

    def create(self, package, source, *, parent=None):
        if package.get('changes_applied') is not False:
            raise ValueError('Approval packages must contain advisory changes only')
        identifier = parent['id'] if parent else uuid4().hex
        revision = parent['revision'] + 1 if parent else 1
        body = canonical(package)
        fingerprint = digest({'id':identifier,'revision':revision,'package':package})
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if parent:
                latest = db.execute('SELECT * FROM packages WHERE id=? ORDER BY revision DESC LIMIT 1',(identifier,)).fetchone()
                if not latest or latest['revision'] != parent['revision'] or latest['digest'] != parent['digest'] or latest['status'] != 'investigation_requested' or latest['source'] != source:
                    raise Conflict('Parent revision does not await investigation')
            db.execute('INSERT INTO packages VALUES (?,?,?,?,?,?,?)',(identifier,revision,source,now(),body,fingerprint,'pending'))
        return self.get(identifier, revision)

    def get(self, identifier, revision=None):
        with closing(self.connect()) as db:
            if revision is None:
                row = db.execute('SELECT * FROM packages WHERE id=? ORDER BY revision DESC LIMIT 1',(identifier,)).fetchone()
            else:
                row = db.execute('SELECT * FROM packages WHERE id=? AND revision=?',(identifier,revision)).fetchone()
            if row is None:
                raise KeyError('Package not found')
            events = db.execute('SELECT revision,timestamp,action,reviewer,comment FROM decisions WHERE id=? AND revision<=? ORDER BY revision',(identifier,row['revision'])).fetchall()
            body = json.loads(row['body'])
            if digest({'id':identifier,'revision':row['revision'],'package':body}) != row['digest']:
                raise ValueError('Package digest mismatch')
            return dict(body, approval={'id':identifier,'revision':row['revision'],'digest':row['digest'],'status':row['status'],'created_at':row['created'],'history':[dict(e) for e in events]})

    def source(self, identifier):
        with closing(self.connect()) as db:
            row = db.execute('SELECT source FROM packages WHERE id=? ORDER BY revision DESC LIMIT 1',(identifier,)).fetchone()
            if row is None:
                raise KeyError('Package not found')
            return row['source']

    def latest(self, source):
        with closing(self.connect()) as db:
            row = db.execute('SELECT id FROM packages WHERE source=? ORDER BY rowid DESC LIMIT 1',(source,)).fetchone()
        return self.get(row['id']) if row else None

    def decide(self, identifier, revision, fingerprint, action, reviewer, comment=''):
        states = {'approve':'approved','reject':'rejected','investigate':'investigation_requested'}
        if action not in states or type(revision) is not int or not isinstance(reviewer,str) or not reviewer.strip() or len(reviewer)>100 or not isinstance(comment,str) or len(comment)>1000:
            raise ValueError('Invalid review decision')
        reviewer, comment = redact(reviewer.strip()), redact(comment.strip())
        if action != 'approve' and not comment:
            raise ValueError('A reason is required for rejection or further investigation')
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM packages WHERE id=? ORDER BY revision DESC LIMIT 1',(identifier,)).fetchone()
            if not row:
                raise KeyError('Package not found')
            if row['revision'] != revision or row['digest'] != fingerprint:
                raise Conflict('Stale approval revision')
            existing = db.execute('SELECT * FROM decisions WHERE id=? AND revision=?',(identifier,revision)).fetchone()
            if row['status'] == 'pending':
                db.execute('INSERT INTO decisions VALUES (?,?,?,?,?,?)',(identifier,revision,now(),action,reviewer,comment))
                db.execute('UPDATE packages SET status=? WHERE id=? AND revision=?',(states[action],identifier,revision))
            elif not existing or (existing['action'],existing['reviewer'],existing['comment']) != (action,reviewer,comment):
                raise Conflict('Package already reviewed')
        return self.get(identifier, revision)
