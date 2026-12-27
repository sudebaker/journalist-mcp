"""Content-addressed SQLite tables shared by small offline source archives."""
from hashlib import sha256


def digest(blob):
    return sha256(blob).hexdigest()


def initialize(db):
    db.execute("CREATE TABLE IF NOT EXISTS originals (sha TEXT PRIMARY KEY, body BLOB NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS editions (
        scope TEXT, sha TEXT, parser TEXT, payload TEXT NOT NULL, checksum TEXT NOT NULL,
        PRIMARY KEY(scope,sha,parser))""")
    db.execute("""CREATE TABLE IF NOT EXISTS checks (
        seq INTEGER PRIMARY KEY, scope TEXT, checked TEXT, status TEXT, sha TEXT, parser TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS last_check ON checks(scope,seq)")
