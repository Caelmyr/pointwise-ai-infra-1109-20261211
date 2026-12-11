from breakerwatch.contracts import Violation
from breakerwatch.rehearsal import LINE, PROFILE

from support import Shift


class TestProfiles(Shift):
    def test_one_line_has_stable_registry(self):
        replay = self.desk.run('register', dict(reversed(tuple(LINE.items()))))
        self.assertFalse(replay['created'])
        self.assertEqual(self.use('rack')['generation'], 0)
        self.assertEqual(self.use('line')['registry']['counts']['line'], 1)
        with self.assertRaisesRegex(Violation, 'conflicting line identity'):
            self.desk.run('register', {**LINE, 'candidate': 'unknown'})
        self.assertEqual(self.use('line')['candidate'], LINE['candidate'])

    def test_profile_uses_canonical_roster_and_stable_digest(self):
        a = self.open()
        b = self.open(auditors=list(reversed(PROFILE['auditors'])))
        self.assertTrue(a['created'])
        self.assertFalse(b['created'])
        self.assertEqual(a['profile'], b['profile'])
        self.assertEqual([row['reviewer'] for row in b['permissions']], ['desk-a', 'desk-b'])
        self.assertEqual(b['sequence'], {'first': 1, 'last': 4})

    def test_model_team_and_duplicate_reviewers_reject(self):
        for roster in (['lead'], ['stable-a'], ['trial-b']):
            with self.subTest(roster=roster), self.assertRaisesRegex(Violation, 'independent'):
                self.open(auditors=roster)
        with self.assertRaisesRegex(Violation, 'duplicate reviewer'):
            self.open(auditors=['desk-a', 'desk-a'])
        self.assertEqual(self.use('line')['profile_count'], 0)

    def test_protocol_cannot_be_rewritten_after_commitment(self):
        initial = self.open()
        with self.assertRaisesRegex(Violation, 'conflicting profile'):
            self.open(hold_power=1)
        with self.assertRaisesRegex(Violation, 'integer'):
            self.open('other', quota=True)
        self.assertEqual(self.use('profile', 'evening')['profile'], initial['profile'])
        self.assertEqual(self.use('independence', 'evening')['profile_count'], 1)

    def test_proposal_keeps_frozen_and_outside_rosters_distinct(self):
        self.open()
        value = self.use('propose', 'evening', {'reviewers': ['lead', 'desk-a'], 'expected': 2})
        self.assertFalse(value['accepted'])
        self.assertEqual(value['qualified'], ['desk-a'])
        self.assertEqual(value['unassigned'], ['desk-b'])
        self.assertEqual(value['model_team'], ['lead'])
        self.assertEqual(value['positions'], {'begin': 1, 'end': 3})
        exact = self.use('propose', 'evening', {'reviewers': ['desk-b'], 'expected': 4})
        self.assertTrue(exact['accepted'])
        self.assertEqual(exact['unrequested_positions'], 0)

    def test_profile_pages_and_comparisons_reference_immutable_scope(self):
        self.open('initial')
        self.open('later', hold_power=3, quota=6, auditors=['desk-c'])
        first = self.use('trials', '', 1)
        self.assertEqual(first['next'], 'initial')
        self.assertEqual(self.use('trials', first['next'], 1)['profiles'][0]['trial'], 'later')
        self.assertEqual(first['profiles'][0]['scope'], self.use('commitment', 'initial', 4)['scope'])
        change = self.use('compare-profiles', 'initial', 'later')
        self.assertTrue(change['sample_limit_changed'])
        self.assertTrue(change['threshold_changed'])
        self.assertEqual(change['added_reviewers'], ['desk-c'])
        self.assertEqual(change['removed_reviewers'], ['desk-a', 'desk-b'])

    def test_proposal_checks_frozen_quota_and_has_no_commit_side_effect(self):
        registration = self.open()
        with self.assertRaisesRegex(Violation, 'expected reviews'):
            self.use('propose', 'evening', {'reviewers': ['desk-a'], 'expected': 5})
        with self.assertRaisesRegex(Violation, 'duplicate reviewers'):
            self.use('propose', 'evening', {'reviewers': ['desk-a', 'desk-a'], 'expected': 1})
        before = self.use('inventory')['counts']
        selected = self.use('propose', 'evening', {'reviewers': ['desk-a', 'desk-b'], 'expected': 4})
        position = self.use('commitment', 'evening', 4)
        self.assertEqual(position['scope'], selected['scope'])
        self.assertIsNone(position['next_position'])
        self.assertEqual(position['positions_left'], 0)
        self.assertEqual(self.use('profile', 'evening')['profile'], registration['profile'])
        self.assertEqual(self.use('inventory')['counts'], before)
