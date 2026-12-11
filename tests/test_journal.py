from contextlib import redirect_stdout
from http.client import HTTPConnection
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from breakerwatch.__main__ import main
from breakerwatch.contracts import Violation
from breakerwatch.httpd import listener, resolve
from breakerwatch.rehearsal import LINE
from breakerwatch.workshop import Desk

from support import Shift


class TestJournal(Shift):
    def test_transactions_rollback_events_and_rows(self):
        store = self.desk.store
        with self.assertRaisesRegex(Violation, 'cancellation'):
            with store.transaction(write=True):
                store.append('wing', 'jobs', 'orphan', {'absorbed': True})
                store.event('wing', 'cancellation', {})
                raise Violation('cancellation')
        self.assertEqual(self.use('audit')['clock'], 1)
        self.assertEqual(self.use('inventory')['counts']['jobs'], 0)
        self.open()
        self.assertEqual(self.use('audit')['latest_event']['position'], 2)

    def test_pagination_only_returns_immutable_contiguous_events(self):
        self.open()
        self.practice()
        page = self.use('events', 0, 2)
        self.assertEqual([row['position'] for row in page['events']], [1, 2])
        self.assertEqual(page['next'], 2)
        second = self.use('events', page['next'], 2)
        self.assertEqual(second['events'][0], self.use('event', 3))
        self.assertEqual(self.use('page-check', 0, 2)['verified'], 2)
        self.assertIsNone(second['next'])

    def test_lines_and_events_are_isolated(self):
        self.desk.run('register', {**LINE, 'line': 'onshore'})
        self.open()
        directories = self.desk.run('lines', '', 1)
        self.assertEqual(directories, {'lines': ['onshore'], 'next': 'onshore'})
        self.assertEqual(self.desk.run('lines', 'onshore', 1), {'lines':['wing'], 'next':None})
        self.assertEqual(self.desk.run('audit', 'onshore')['clock'], 1)
        self.assertEqual(self.use('audit')['clock'], 2)

    def test_disk_reopen_retains_ticket_and_local_settlement(self):
        with TemporaryDirectory() as root:
            database = Path(root, 'state', 'workflow.sqlite')
            with Desk(database) as desk:
                desk.run('register', LINE)
                receipt = desk.run('infer', 'wing', self.job())
            with Desk(database) as desk:
                self.assertEqual(desk.run('job', 'wing', 'item')['delivery'], receipt['delivery'])
                self.assertEqual(desk.run('audit', 'wing')['clock'], 4)
                self.assertIn('item', str(desk.run('audit', 'wing')['latest_event']))

    def test_actual_cli_restarts_on_persisted_state(self):
        with TemporaryDirectory() as root:
            db = str(Path(root, 'shift.sqlite'))
            capture = StringIO()
            with redirect_stdout(capture):
                self.assertEqual(main(['--db', db, 'demo']), 0)
            expected = json.loads(capture.getvalue())['inference']['delivery']
            result = subprocess.run([sys.executable, '-m', 'breakerwatch', '--db', db,
                                     'job', 'wing', 'warmup'], capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(result.stdout)['delivery'], expected)

    def test_http_actual_committed_read_and_nonexistent_route(self):
        with TemporaryDirectory() as root:
            db = Path(root, 'http.sqlite')
            with Desk(db) as desk:
                desk.run('register', LINE)
                response = desk.run('infer', 'wing', self.job())
            with listener(('127.0.0.1', 0), db, quiet=True) as http:
                thread = Thread(target=http.serve_forever, kwargs={'poll_interval':.005})
                thread.start()
                connection = HTTPConnection('127.0.0.1', http.server_port, timeout=3)
                try:
                    for route, status in (('/healthz', 200), ('/result/wing/item', 200), ('/unknown', 404)):
                        connection.request('GET', route)
                        reply = connection.getresponse()
                        body = json.loads(reply.read())
                        self.assertEqual(reply.status, status)
                        if route.startswith('/result'):
                            self.assertEqual(body['delivery'], response['delivery'])
                finally:
                    connection.close()
                    http.shutdown()
                    thread.join()
        with self.assertRaisesRegex(Violation, 'repeated'):
            resolve('/activity/wing?after=1&after=2')

    def test_database_writers_agree_on_an_immutable_delivery(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        with TemporaryDirectory() as root:
            db = Path(root, 'parallel.sqlite')
            with Desk(db) as initial:
                initial.run('register', LINE)
                initial.run('start', 'wing', self.job())
                initial.run('compute', 'wing', 'item')
            rendezvous = Barrier(2, timeout=2)

            def collect():
                with Desk(db) as instance:
                    rendezvous.wait()
                    return instance.run('collect', 'wing', 'item')

            with ThreadPoolExecutor(2) as readers:
                work = [readers.submit(collect) for _ in range(2)]
                responses = [pending.result(timeout=3) for pending in work]
            self.assertEqual(sum(row['created'] for row in responses), 1)
            self.assertEqual(responses[0]['delivery'], responses[1]['delivery'])
            with Desk(db) as instance:
                events = instance.run('events', 'wing', 0, 50)['events']
                settlements = [event for event in events if event['kind'] == 'job-delivered']
                self.assertEqual(len(settlements), 1)
                self.assertEqual(settlements[0]['detail']['delivery'], responses[0]['delivery']['delivery'])
                self.assertEqual(instance.run('audit', 'wing')['clock'], 4)
