from breakerwatch.contracts import Violation, parse_json
from breakerwatch.rehearsal import fixture

from support import Shift


class TestIntake(Shift):
    def setUp(self):
        super().setUp()
        self.open()
        self.input = fixture(['fail', 'pass', 'pass', 'fail'])

    def submit(self, rows):
        return self.use('submit', 'evening', {'reviews': rows})

    def test_transport_does_not_reveal_future_observations(self):
        self.submit(self.input[2:])
        first = self.use('gaps', 'evening')
        self.assertEqual(first['prefix'], 0)
        self.assertEqual(first['missing'], [[1, 3]])
        self.assertEqual(first['waiting_after_gap'], 2)
        self.submit([self.input[0]])
        self.assertFalse(self.use('reviews', 'evening', 1, 1)['reviews'][0]['revealed'])
        self.submit([self.input[1]])
        self.assertEqual(self.use('gaps', 'evening')['prefix'], 4)

    def test_repeat_keeps_visible_evidence_digest(self):
        self.submit(self.input)
        before = self.use('gaps', 'evening')
        replay = self.submit(list(reversed(self.input)))
        self.assertEqual(replay['retries'], [1, 2, 3, 4])
        self.assertEqual(replay['added'], [])
        self.assertEqual(before, self.use('gaps', 'evening'))

    def test_atomic_packet_conflict_rolls_back_new_position(self):
        self.submit([self.input[0]])
        corrupt = {**self.input[0], 'outcome': 'pass'}
        packet = [self.input[1], corrupt]
        examine = self.use('submit-preview', 'evening', {'reviews': packet})
        self.assertFalse(examine['committable'])
        self.assertEqual(examine['would_add'], [2])
        with self.assertRaisesRegex(Violation, 'conflicting ballot'):
            self.submit(packet)
        self.assertEqual(self.use('gaps', 'evening')['received'], 1)

    def test_source_cannot_be_reused_at_another_position(self):
        known = self.input[0]
        self.submit([known])
        with self.assertRaisesRegex(Violation, 'source reused'):
            self.submit([{**known, 'sequence': 2}])
        record = self.use('source', 'evening', known['source'])
        self.assertEqual(record['review']['sequence'], 1)
        self.assertEqual(record['review']['outcome'], 'fail')

    def test_json_and_transport_shape_reject_bad_labels(self):
        with self.assertRaisesRegex(Violation, 'duplicate JSON key'):
            parse_json('{"reviews":[{"outcome":"pass","outcome":"fail"}]}')
        with self.assertRaisesRegex(Violation, 'unsupported JSON'):
            parse_json('[NaN]')
        with self.assertRaisesRegex(Violation, 'review item 2'):
            self.submit([self.input[0], {**self.input[1], 'outcome': 'skip'}])
        self.assertEqual(self.use('gaps', 'evening')['received'], 0)

    def test_reviewer_count_separates_filed_and_revealed(self):
        self.submit([self.input[0], self.input[3]])
        report = self.use('reviewer', 'evening', 'desk-b')
        self.assertEqual(report['filed'], 1)
        self.assertEqual(report['revealed'], 0)
        self.assertEqual(report['positions'], [4])
        with self.assertRaisesRegex(Violation, 'not registered'):
            self.use('reviewer', 'evening', 'outside')

    def test_trial_namespaces_allow_same_sample_source_across_trials(self):
        self.open('afternoon')
        received = self.submit(self.input[:2])
        first = self.input[0]
        reused = {**first, 'sequence': 3}
        next_receipt = self.use('submit', 'afternoon', {'reviews': [reused]})
        self.assertEqual(received['added'], [1, 2])
        self.assertEqual(next_receipt['added'], [3])
        self.assertEqual(self.use('source', 'evening', first['source'])['review']['sequence'], 1)
        self.assertEqual(self.use('source', 'afternoon', first['source'])['review']['sequence'], 3)
        self.assertEqual(self.use('gaps', 'afternoon')['prefix'], 0)
        self.assertEqual(self.use('gaps', 'afternoon')['missing'], [[1, 3], [4, 5]])
