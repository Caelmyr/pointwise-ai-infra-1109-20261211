"""Schema and namespace conventions of the local evidence journal."""
from collections import Counter

from ..contracts import Violation, name

AREAS = ('line', 'profile', 'ballot', 'orders', 'rack', 'jobs', 'events')
REQUIRED = ('metadata', 'records', 'event_clock')
STATEMENTS = (
    'CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value INTEGER NOT NULL)',
    '''CREATE TABLE IF NOT EXISTS records (
           line TEXT NOT NULL, area TEXT NOT NULL, item TEXT NOT NULL, payload TEXT NOT NULL,
           PRIMARY KEY (line, area, item)
       ) WITHOUT ROWID''',
    'CREATE TABLE IF NOT EXISTS event_clock (line TEXT PRIMARY KEY, position INTEGER NOT NULL) WITHOUT ROWID',
    "INSERT OR IGNORE INTO metadata VALUES ('format', 1)",
)


def validate_area(area):
    if area not in AREAS:
        raise Violation('unsupported journal area')
    return area


def inspect(db):
    actual = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    missing = sorted(set(REQUIRED) - actual)
    if missing:
        raise Violation('incomplete journal schema: ' + ', '.join(missing))
    format_code = db.execute("SELECT value FROM metadata WHERE key='format'").fetchone()
    if format_code != (1,):
        raise Violation('unsupported journal format')
    return format_code[0]


def scan_counts(db, line):
    name(line, 'line')
    source = Counter(dict(db.execute('SELECT area, COUNT(*) FROM records WHERE line=? GROUP BY area', (line,))))
    return {area: source[area] for area in AREAS}


def edition(db, line):
    row = db.execute('SELECT position FROM event_clock WHERE line=?', (line,)).fetchone()
    return row[0] if row else 0


def line_order(db, after, limit):
    return [result[0] for result in db.execute(
        "SELECT line FROM records WHERE area='line' AND line>? ORDER BY line LIMIT ?", (after, limit))]
