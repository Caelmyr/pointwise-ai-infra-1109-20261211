"""SQLite transactions and immutable event cursors."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3

from ..contracts import Violation, bounded, digest, name, parse_json, stable
from .schema import STATEMENTS, inspect, scan_counts, validate_area


class Store:
    def __init__(self, where):
        if where != ':memory:':
            Path(where).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(where, timeout=3, isolation_level=None)
        try:
            if not self.db.execute("SELECT 1 FROM sqlite_master WHERE name='metadata'").fetchone():
                self.db.execute('PRAGMA journal_mode=WAL').fetchone()
                with self.transaction(write=True):
                    for sql in STATEMENTS:
                        self.db.execute(sql)
            self.format = inspect(self.db)
        except BaseException:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    @contextmanager
    def transaction(self, write=False):
        self.db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        try:
            yield self
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def read(self, line, area, item):
        validate_area(area)
        found = self.db.execute('SELECT payload FROM records WHERE line=? AND area=? AND item=?',
                                (line, area, item)).fetchone()
        return parse_json(found[0]) if found else None

    def require(self, line, area, item):
        value = self.read(line, area, item)
        if value is None:
            raise Violation(f'unknown {area} record {item}')
        return value

    def append(self, line, area, item, value):
        validate_area(area)
        found = self.read(line, area, item)
        if found is not None:
            if found != value:
                raise Violation(f'conflicting {area} identity {item}')
            return False
        self.db.execute('INSERT INTO records VALUES(?,?,?,?)', (line, area, item, stable(value)))
        return True

    def replace(self, line, area, item, value):
        validate_area(area)
        result = self.db.execute('UPDATE records SET payload=? WHERE line=? AND area=? AND item=?',
                                 (stable(value), line, area, item))
        if result.rowcount != 1:
            raise Violation(f'cannot replace missing {area} record {item}')

    def items(self, line, area, after='', limit=256):
        validate_area(area)
        return [parse_json(row[0]) for row in self.db.execute(
            'SELECT payload FROM records WHERE line=? AND area=? AND item>? ORDER BY item LIMIT ?',
            (line, area, after, limit))]

    def event(self, line, kind, detail):
        number = self.db.execute('''INSERT INTO event_clock VALUES (?,1)
                                  ON CONFLICT(line) DO UPDATE SET position=position+1 RETURNING position''',
                                 (line,)).fetchone()[0]
        entry = {'position': number, 'kind': kind, 'detail': detail}
        self.append(line, 'events', f'{number:016}', {**entry, 'event': digest('journal-event', entry)})
        return number

    def timeline(self, line, after=0, limit=20):
        name(line, 'line')
        bounded(after, 'after', 0, 10**12)
        bounded(limit, 'limit', 1, 100)
        results = self.items(line, 'events', f'{after:016}', limit + 1)
        page = results[:limit]
        return {'line': line, 'events': page, 'next': page[-1]['position'] if len(results) > limit else None}

    def inventory(self, line):
        result = scan_counts(self.db, line)
        return {'line': line, 'format': self.format, 'counts': result,
                'clock': result['events']}

    def event_at(self, line, index):
        bounded(index, 'journal position', 1, 10**12)
        row = self.require(line, 'events', f'{index:016}')
        payload = {key: value for key, value in row.items() if key != 'event'}
        if index != payload['position'] or digest('journal-event', payload) != row['event']:
            raise Violation('event fingerprint mismatch')
        return row

    def verify_journal(self, line):
        from .schema import edition

        latest = edition(self.db, line)
        expected = scan_counts(self.db, line)['events']
        if latest != expected:
            raise Violation('event clock disagrees with the journal')
        boundary = self.event_at(line, latest) if latest else None
        return {'line': line, 'clock': latest, 'latest_event': boundary, 'fingerprint_intact': True}

    def lines(self, after, limit):
        from .schema import line_order

        if after:
            name(after, 'line cursor')
        bounded(limit, 'line page limit', 1, 100)
        entries = line_order(self.db, after, limit + 1)
        return {'lines': entries[:limit], 'next': entries[limit - 1] if len(entries) > limit else None}

    def verify_range(self, line, after, limit):
        listing = self.timeline(line, after, limit)
        positions = [row['position'] for row in listing['events']]
        if positions and positions != list(range(after + 1, after + 1 + len(positions))):
            raise Violation('journal page has missing positions')
        verified = [self.event_at(line, position)['event'] for position in positions]
        return {'line': line, 'verified': len(verified), 'next': listing['next'],
                'page_digest': digest('journal-page', verified), 'first': positions[0] if positions else None}
