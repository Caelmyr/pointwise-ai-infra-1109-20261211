"""Acceptance regressions for the supervised-stop repair.

Covers the four required areas on one clean ledger:

1. two threshold-4 materials with equal terminal readings where only the
   ``fail fail pass pass`` path ever crosses and can be issued;
2. actual delivery under the same-case risk adoption (owned fallback
   default, history read-back, stale staged result withdrawal, reference
   live service and blocked probe);
3. the independent operator practice stop exercised without the statistics
   branch, including both ``--policy`` placements;
4. the two probe generation-replacement archives that finish on the same
   physical layout with opposite collectability of the waiting piece.
"""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from breakerwatch.__main__ import main
from breakerwatch.contracts import Violation
from breakerwatch.rehearsal import fixture
from breakerwatch.replay import run_replay
from breakerwatch.workshop import Desk

from support import Shift


class ReplayLedger(Shift):
    """Run the deterministic replay against a fresh file ledger per test."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.db = str(self.root / 'acceptance.sqlite')

    def tearDown(self):
        self._tmp.cleanup()

    def report(self):
        return run_replay(self.db)

    def test_01_two_equal_terminal_materials_only_ffpp_can_issue(self):
        report = self.report()
        self.assertTrue(report['ok'], [c for c in report['checks'] if not c['passed']])
        risk = report['risk_materials']
        ff = risk['ffpp']['report']
        fp = risk['fpfp']['report']
        # Exact risk units at boundary power 2 (boundary 4/1).
        self.assertEqual(ff['threshold_units'], '4/1')
        self.assertEqual(ff['terminal_units'], '1/1')
        self.assertEqual(fp['terminal_units'], '1/1')
        self.assertEqual(ff['peak_units'], '4/1')
        self.assertEqual(fp['peak_units'], '2/1')
        # Only FFPP has a first crossing and an issuable witness.
        self.assertEqual(ff['trigger'], 2)
        self.assertEqual(ff['witness']['units'], '4/1')
        self.assertEqual(ff['status'], 'hold')
        self.assertTrue(ff['crossing_recovered'])
        self.assertIsNone(fp['trigger'])
        self.assertEqual(fp['status'], 'observing')
        # The out-of-order intake (3,4 then 1,2) is part of the evidence.
        self.assertEqual(risk['ffpp']['intake']['first_packet']['added'], [3, 4])
        self.assertEqual(risk['ffpp']['intake']['second_packet']['added'], [1, 2])
        self.assertTrue(risk['ffpp']['witness_check']['valid'])
        self.assertTrue(risk['ffpp']['hold']['certificate'])
        self.assertEqual(risk['ffpp']['hold']['source']['trigger'], 2)
        self.assertTrue(risk['fpfp']['hold_attempt']['rejected'])
        # A fresh connection re-read the same first witness.
        self.assertEqual(report['reopen_readback']['risk_ffpp']['witness_id'],
                         report['first_evidence']['witness_id'])
        self.assertEqual(report['restart_proof']['mode'], 'fresh-desktop-connection')
        # Observed support counts and traceable first evidence are retained.
        self.assertEqual(report['first_evidence']['support_counts'],
                         {'failures': 2, 'passes': 2, 'reviewed': 4})
        self.assertEqual(len(report['first_evidence']['witness_id']), 64)

    def test_02_same_case_strategy_actual_delivery(self):
        report = self.report()
        takeover = report['same_case_takeover']
        self.assertEqual(takeover['default_policy'], 'fallback')
        adoption = takeover['adoption']['installed']
        self.assertEqual(adoption['generation'], 1)
        self.assertEqual(adoption['policy'], 'fallback')
        self.assertEqual([(s['seat'], s['role'], s['revision']) for s in adoption['seats']],
                         [('compute-1', 'reference', 'stable-a'),
                          ('compute-2', 'reference', 'stable-a')])
        # Pre-stop delivered candidate result remains history, unchanged.
        early = takeover['early_live']['delivery']
        self.assertEqual(early['outputs'][0]['role'], 'candidate')
        reopen_jobs = report['reopen_readback']['jobs']
        self.assertEqual(reopen_jobs['early-live']['state'], 'delivered')
        self.assertEqual(reopen_jobs['early-live']['delivery'], early['delivery'])
        # The staged-but-uncollected candidate answer is withdrawn with reason.
        late = takeover['late_live']['collect']
        self.assertEqual(late['state'], 'withdrawn')
        self.assertIsNone(late['delivery'])
        self.assertEqual(late['withdrawal']['reason'], 'seat-arrangement-interrupted')
        self.assertEqual(late['withdrawal']['interrupting_order'], 'stop-ffpp')
        self.assertEqual(late['withdrawal']['interrupted_generation'], 1)
        # Repeat collection cannot replace or re-emit.
        self.assertFalse(takeover['late_live']['repeat_collect']['created'])
        self.assertEqual(takeover['late_live']['repeat_collect']['withdrawal'],
                         late['withdrawal'])
        # New live business is served by the two reference seats and collectible.
        after = takeover['after_failover_live']
        self.assertEqual(after['state'], 'delivered')
        self.assertEqual(after['generation'], 1)
        self.assertEqual(after['delivery']['outputs'][0]['role'], 'reference')
        self.assertEqual(after['delivery']['outputs'][0]['seat'], 'compute-1')
        # Probe waits for a later inspection placement.
        self.assertIn('paired inspection requires one reference and one candidate seat',
                      takeover['after_probe_blocked']['error'])
        # The persisted receipt binds the first witness to the adoption.
        receipt = takeover['receipt']
        self.assertTrue(receipt['applied'] and receipt['active'])
        self.assertEqual(receipt['authority']['review_position'], 2)
        self.assertEqual(receipt['authority']['witness'],
                         report['first_evidence']['witness_id'])

    def test_03_independent_practice_stop_uses_same_gate_without_statistics(self):
        report = self.report()
        control = report['practice_control']
        # The control line has no review profile or risk branch at all.
        self.assertEqual(control['check_before']['disposition'], 'exact-local-order')
        self.assertTrue(control['check_before']['known'])
        self.assertFalse(control['check_before']['applied'])
        self.assertEqual(control['adoption']['installed']['policy'], 'fallback')
        stale = control['drill_stale_collect']
        self.assertEqual(stale['state'], 'withdrawn')
        self.assertEqual(stale['withdrawal']['reason'], 'seat-arrangement-interrupted')
        self.assertEqual(stale['withdrawal']['interrupting_order'], 'approved-drill')
        self.assertTrue(control['check_after']['applied'])
        # The second practice policy reproduces inspection and runs the pair.
        self.assertEqual(control['inspection_adoption']['installed']['policy'], 'inspection')
        self.assertEqual([o['role'] for o in control['drill_pair']['delivery']['outputs']],
                         ['reference', 'candidate'])
        # Both practice placements always describe the same two physical seats.
        self.assertEqual(control['seat_counts_by_generation'], {0: 2, 1: 2, 2: 2})

    def test_04_two_replacement_histories_end_on_same_physical_layout(self):
        report = self.report()
        archives = report['archives']
        harbor = archives['harbor']
        jetty = archives['jetty']
        # Continuous comparison seats: the waiting pair is handed out on the
        # original execution even after two inspection generations.
        self.assertEqual(harbor['collect']['state'], 'delivered')
        self.assertTrue(harbor['collect']['created'])
        self.assertEqual(harbor['collect']['delivery']['execution'], harbor['original_execution'])
        self.assertEqual(harbor['collect']['delivery']['outputs'], harbor['original_outputs'])
        self.assertTrue(harbor['delivery_verify']['matches'])
        self.assertFalse(harbor['repeat_collect_created'])
        self.assertEqual(harbor['delivery_event_positions'], [10])
        # Real interruption (candidate seat freed for a reference live request,
        # then restored): the old waiting piece is denied.
        old = jetty['old_pair_collect']
        self.assertEqual(old['state'], 'withdrawn')
        self.assertEqual(old['withdrawal']['reason'], 'seat-arrangement-interrupted')
        self.assertEqual(old['withdrawal']['interrupted_generation'], 2)
        self.assertEqual(old['withdrawal']['interrupting_order'], 'jetty-free')
        self.assertFalse(jetty['old_pair_repeat_created'])
        self.assertEqual(jetty['ref_live_during_break']['state'], 'delivered')
        self.assertEqual(jetty['ref_live_during_break']['generation'], 2)
        # A re-executed same-field pair after restoration is a new deliverable.
        redo = jetty['redo_pair']
        self.assertEqual(redo['state'], 'delivered')
        self.assertEqual(redo['generation'], 3)
        self.assertNotEqual(redo['delivery']['execution'], jetty['original_execution'])
        self.assertEqual(redo['delivery']['outputs'], jetty['original_outputs'])
        self.assertFalse(jetty['redo_repeat_created'])
        # Both final racks are the same physical inspection arrangement.
        rr = report['reopen_readback']
        self.assertEqual(rr['harbor_rack'], {'generation': 3, 'policy': 'inspection'})
        self.assertEqual(rr['jetty_rack'], {'generation': 3, 'policy': 'inspection'})
        self.assertEqual(rr['jobs']['harbor/harbor-pair']['state'], 'delivered')
        self.assertEqual(rr['jobs']['jetty/jetty-pair']['state'], 'withdrawn')
        self.assertEqual(rr['jobs']['jetty/jetty-pair-redo']['state'], 'delivered')

    def test_replay_cli_entry_prints_ok_report_from_clean_ledger(self):
        db = str(self.root / 'cli-replay.sqlite')
        capture = io.StringIO()
        with redirect_stdout(capture):
            exit_code = main(['--db', db, 'replay'])
        self.assertEqual(exit_code, 0)
        payload = json.loads(capture.getvalue())
        self.assertTrue(payload['ok'])
        self.assertEqual(len(payload['checks']), 71)
        # The CLI ledger is independently readable through a fresh Desk.
        with Desk(db) as desk:
            rack = desk.run('rack', 'watch')
            self.assertEqual(rack['generation'], 1)
            self.assertEqual(rack['policy'], 'fallback')

    def test_replay_runs_on_in_memory_ledger(self):
        report = run_replay(':memory:')
        self.assertTrue(report['ok'])
        self.assertEqual(report['restart_proof']['mode'], 'in-memory-single-connection')


class FirstCrossingInvariant(Shift):
    def test_first_crossing_witness_is_not_rewritten_by_recovery(self):
        self.open('cross4')
        rows = fixture(['fail', 'fail', 'pass', 'pass'])
        # Out-of-order transport: later positions first, then the crossing half.
        self.use('submit', 'cross4', {'reviews': rows[2:]})
        self.use('submit', 'cross4', {'reviews': rows[:2]})
        report = self.use('report', 'cross4')
        self.assertEqual(report['trigger'], 2)
        witness = report['witness_id']
        self.assertEqual(report['witness']['units'], '4/1')
        hold = self.use('hold', 'cross4', 'stop')
        self.assertTrue(hold['created'])
        self.assertEqual(hold['order']['source']['witness'], witness)
        # Re-issuing the same notice after the recovered terminal reading is
        # the same immutable order identity, not a new crossing witness.
        retry = self.use('hold', 'cross4', 'stop')
        self.assertFalse(retry['created'])
        self.assertEqual(retry['order']['source']['witness'], witness)
        checked = self.use('verify-witness', 'cross4', {'witness': witness, 'trigger': 2})
        self.assertTrue(checked['valid'])
        # The companion path ends at the same units but has no crossing.
        self.open('plain')
        self.use('submit', 'plain', {'reviews': fixture(['fail', 'pass', 'fail', 'pass'])})
        plain = self.use('report', 'plain')
        self.assertEqual(plain['terminal_units'], '1/1')
        self.assertIsNone(plain['trigger'])
        with self.assertRaisesRegex(Violation, 'no qualified risk hold'):
            self.use('hold', 'plain', 'unauthorized')

    def test_risk_order_on_inspection_placement_still_blocks_live_candidate(self):
        """Even with the candidate retained for inspection, a stopped line
        cannot first-deliver a staged live candidate answer."""
        from breakerwatch.ballots.service import view
        from breakerwatch.delivery import service as delivery
        from breakerwatch.notices import service as notices
        from breakerwatch.protocols.service import line_contract, profile_at
        from breakerwatch.streak.service import require_hold
        from breakerwatch.topology import service as topology

        self.open('cross4')
        self.use('submit', 'cross4', {'reviews': fixture(['fail', 'fail'])})
        # Stage the candidate live execution while generation 0 is normal.
        self.start('late-live')
        self.use('compute', 'late-live')

        profile = profile_at(self.desk.store, 'wing', 'cross4')
        source = require_hold(profile, view(self.desk.store, 'wing', profile))
        order = notices.issue_risk(self.desk.store, 'wing', 'stop-inspect', source)['order']
        spec = line_contract(self.desk.store, 'wing')
        # The console rejects --policy for risk orders; the service placement
        # is used here to prove the collection gate is authority-aware.
        topology.adopt(self.desk.store, spec, order, 'inspection')
        layout = topology.current(self.desk.store, 'wing')
        self.assertEqual([s['role'] for s in layout['seats']], ['reference', 'candidate'])

        settled = delivery.collect(self.desk.store, 'wing', layout, 'late-live')
        self.assertEqual(settled['state'], 'withdrawn')
        self.assertEqual(settled['withdrawal']['reason'], 'lane-no-longer-routable')


class ReproductionEntrySyntax(unittest.TestCase):
    def test_shell_entry_and_http_checker_are_valid(self):
        root = Path(__file__).resolve().parents[1]
        script = root / 'scripts' / 'reproduce.sh'
        checker = root / 'scripts' / 'http_readback_check.py'
        self.assertTrue(script.is_file() and script.stat().st_mode & 0o111)
        syntax = subprocess.run(['bash', '-n', str(script)], capture_output=True, text=True)
        self.assertEqual(syntax.returncode, 0, syntax.stderr)
        compile(checker.read_text(), str(checker), 'exec')


if __name__ == '__main__':
    unittest.main()
