from breakerwatch.contracts import Violation
from breakerwatch.rehearsal import fixture

from support import Shift


class TestOrders(Shift):
    def test_practice_requires_line_operator(self):
        with self.assertRaisesRegex(Violation, 'does not manage'):
            self.use('order', {'order': 'exercise', 'operator': 'desk-a', 'reason': 'outside request'})
        self.assertEqual(self.use('orders', '', 20)['orders'], [])
        issued = self.practice('exercise')
        self.assertEqual(self.use('receipt', 'exercise')['record'], issued)
        self.assertEqual(self.use('receipt', 'exercise')['authority']['operator'], 'lead')

    def test_risk_receipt_links_frozen_witness(self):
        self.open()
        self.use('submit', 'evening', {'reviews': fixture(['fail', 'fail'])})
        first = self.use('hold', 'evening', 'cut')
        self.assertTrue(first['created'])
        self.assertFalse(self.use('hold', 'evening', 'cut')['created'])
        record = self.use('receipt', 'cut')
        self.assertEqual(record['authority']['review_position'], 2)
        self.assertEqual(first['order']['source']['witness'], record['authority']['witness'])
        self.assertIsNone(record['generation'])

    def test_notice_identity_binds_authority_and_content(self):
        order = self.practice()
        replay = self.use('check-order', order)
        self.assertTrue(replay['known'])
        self.assertFalse(replay['applied'])
        with self.assertRaisesRegex(Violation, 'order identity changed'):
            self.use('check-order', {**order, 'source': {**order['source'], 'reason': 'rewritten'}})
        with self.assertRaisesRegex(Violation, 'conflicting orders identity'):
            self.use('order', {'order': 'notice', 'operator': 'lead', 'reason': 'another exercise'})
        self.assertEqual(self.use('receipt', 'notice')['record'], order)

    def test_audit_journal_recovers_issue_and_adoption(self):
        self.practice()
        pending = self.use('notice-history', 'notice')
        self.assertFalse(pending['linked'])
        self.assertIsNone(pending['adoption_event'])
        self.use('adopt', 'notice')
        audit = self.use('notice-history', 'notice')
        self.assertTrue(audit['linked'])
        self.assertLess(audit['issue_event']['position'], audit['adoption_event']['position'])
        self.assertEqual(self.use('receipt', 'notice')['generation'], 1)

    def test_filter_pending_does_not_hide_unadopted_only(self):
        self.practice('alpha')
        self.practice('beta')
        self.use('adopt', 'alpha')
        self.assertEqual(self.use('pending')['count'], 1)
        self.assertEqual(self.use('pending')['pending'][0]['order'], 'beta')
        view = self.use('authorities')['authorities']
        self.assertEqual(view['practice'], {'issued': 2, 'adopted': 1})
        self.assertEqual(view['risk'], {'issued': 0, 'adopted': 0})

    def test_order_directory_uses_stable_cursor_and_active_status(self):
        self.practice('second')
        self.practice('first')
        self.use('adopt', 'first')
        first = self.use('orders', '', 1)
        second = self.use('orders', first['next'], 1)
        self.assertTrue(first['orders'][0]['currently_applied'])
        self.assertEqual(second['orders'][0]['order'], 'second')
        self.assertFalse(second['orders'][0]['currently_applied'])
        comparison = self.use('compare-orders', 'first', 'second')
        self.assertTrue(comparison['same_authority'])
        self.assertFalse(comparison['same_order'])

    def test_valid_external_order_does_not_authorize_another_archive(self):
        from breakerwatch.rehearsal import LINE
        from breakerwatch.workshop import Desk

        probe = self.practice()
        with Desk(':memory:') as replica:
            replica.run('register', LINE)
            independent = replica.run('check-order', 'wing', probe)
            self.assertEqual(independent['disposition'], 'not-issued-here')
            self.assertFalse(independent['known'])
            self.assertFalse(independent['applied'])
            with self.assertRaisesRegex(Violation, 'unknown orders record'):
                replica.run('adopt', 'wing', probe['order'])
            self.assertEqual(replica.run('rack', 'wing')['generation'], 0)

    def test_statistical_order_preserves_its_policy_entry(self):
        self.open()
        self.use('submit', 'evening', {'reviews': fixture(['fail', 'fail'])})
        self.use('hold', 'evening', 'verified')
        with self.assertRaisesRegex(Violation, 'only a practice order'):
            self.use('adopt', 'verified', 'inspection')
        self.assertEqual(self.use('rack')['generation'], 0)
        receipt = self.use('receipt', 'verified')
        self.assertFalse(receipt['applied'])
        self.assertEqual(receipt['record']['kind'], 'risk')
