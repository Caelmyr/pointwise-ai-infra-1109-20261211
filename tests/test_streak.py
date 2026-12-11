from breakerwatch.contracts import Violation
from breakerwatch.rehearsal import bench, fixture, fuzz

from support import Shift


class TestRisk(Shift):
    def test_terminal_and_path_units_are_exact(self):
        self.load(['pass', 'pass', 'fail', 'pass'])
        state = self.use('report', 'evening')
        self.assertEqual(state['terminal_units'], '1/4')
        self.assertEqual(state['peak_units'], '1/1')
        self.assertEqual(state['failures'], 1)
        self.assertEqual(state['reviewed'], 4)
        self.assertIsNone(state['trigger'])
        path = self.use('path', 'evening', 0, 2)
        self.assertEqual(path['next'], 2)
        self.assertEqual([point['units'] for point in path['points']], ['1/2', '1/4'])
        self.assertEqual([point['sequence'] for point in self.use('path', 'evening', 2, 2)['points']], [3, 4])

    def test_no_evidence_does_not_distort_the_frontier(self):
        self.open()
        self.use('submit', 'evening', {'reviews': fixture(['pass','pass','fail','fail'])[2:]})
        state = self.use('report', 'evening')
        self.assertEqual(state['status'], 'no-evidence')
        self.assertEqual(state['terminal_units'], '1/1')
        self.assertEqual(state['reviewed'], 0)
        self.assertEqual(self.use('frontier', 'evening')['next_required'], 1)
        with self.assertRaisesRegex(Violation, 'no qualified risk hold'):
            self.use('hold', 'evening', 'wait')

    def test_equal_terminal_totals_can_hide_different_path_peaks(self):
        self.load(['fail', 'fail', 'pass', 'pass'])
        self.load(['pass', 'fail', 'pass', 'fail'], 'plain')
        difference = self.use('compare', 'evening', 'plain')
        self.assertTrue(difference['same_totals'])
        self.assertFalse(difference['same_peak'])
        self.assertEqual(self.use('trace', 'evening')['above_intervals'], [{'begin': 2, 'end': 3}])
        self.assertEqual(self.use('trace', 'plain')['drawdown']['factor'], '2/1')

    def test_exact_threshold_can_issue_a_verifiable_hold(self):
        self.open()
        self.use('submit', 'evening', {'reviews': fixture(['fail', 'fail'])})
        result = self.use('report', 'evening')
        witness = {'witness': result['witness_id'], 'trigger': 2}
        self.assertEqual(result['terminal_units'], '4/1')
        self.assertTrue(self.use('verify-witness', 'evening', witness)['valid'])
        changed = self.use('verify-witness', 'evening', {**witness, 'witness': '1' * 64})
        self.assertFalse(changed['valid'])
        self.assertFalse(self.use('verify-witness', 'evening', {**witness, 'trigger': 3})['valid'])

    def test_short_range_preserves_global_position_and_units(self):
        self.load(['pass', 'fail', 'fail', 'pass'])
        detail = self.use('snippet', 'evening', 3, 4)
        self.assertTrue(detail['within_reveal'])
        self.assertEqual(detail['from_units'], '1/1')
        self.assertEqual(detail['to_units'], '1/1')
        self.assertEqual([item['sequence'] for item in detail['positions']], [3, 4])
        change = self.use('movement', 'evening', 1, 3)
        self.assertEqual(change['new_reviews'], {'fails': 2, 'passes': 0})

    def test_large_powers_and_small_rehearsal_stay_exact(self):
        self.open('large', quota=64)
        self.use('submit', 'large', {'reviews': fixture(['pass'] * 64)})
        self.assertEqual(self.use('report', 'large')['terminal_units'], '1/18446744073709551616')
        self.assertEqual(fuzz(1606, 9)['consistent'], 9)
        result = bench(10, 3)
        self.assertEqual(result['reviewed'], 10)
        self.assertGreater(result['reviews_per_second'], 0)
        self.assertGreater(result['p95_ms'], 0)

    def test_prefix_before_final_slots_and_no_reveal_beyond_a_gap(self):
        self.open('short', quota=6)
        rows = fixture(['pass', 'pass', 'fail', 'pass', 'fail', 'fail'])
        self.use('submit', 'short', {'reviews': [rows[0], rows[2], rows[3], rows[4], rows[5]]})
        thin = self.use('report', 'short')
        self.assertEqual(thin['reviewed'], 1)
        self.assertEqual(thin['terminal_units'], '1/2')
        self.assertIsNone(self.use('snippet', 'short', 2, 3)['to_units'])
        self.assertFalse(self.use('movement', 'short', 1, 4)['comparable'])
        self.use('submit', 'short', {'reviews': [rows[1]]})
        full = self.use('report', 'short')
        self.assertEqual(full['reviewed'], 6)
        self.assertNotEqual(full['evidence'], thin['evidence'])
        self.assertEqual(full['terminal_units'], '1/1')
        self.assertFalse(self.use('frontier', 'short')['bound_reachable'])
