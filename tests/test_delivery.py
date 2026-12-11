from breakerwatch.contracts import Violation

from support import Shift


class TestInference(Shift):
    def test_computing_does_not_publish_payload(self):
        self.start()
        first = self.use('compute', 'item')
        self.assertTrue(first['computed'])
        self.assertEqual(first['state'], 'ready')
        self.assertIsNone(first['delivery'])
        self.assertIsNone(self.use('job', 'item')['delivery'])
        offered = self.use('collect', 'item')
        self.assertEqual(offered['delivery']['outputs'][0]['category'], 'alert')
        self.assertEqual(offered['delivery']['outputs'][0]['revision'], 'trial-b')

    def test_probe_executes_distinct_models(self):
        paired = self.use('infer', self.job(lane='probe'))
        outputs = paired['delivery']['outputs']
        self.assertEqual([item['seat'] for item in outputs], ['compute-1', 'compute-2'])
        self.assertEqual([item['category'] for item in outputs], ['stable', 'alert'])
        self.assertEqual(paired['state'], 'delivered')
        self.assertTrue(self.use('delivery-check', 'item')['execution_matches_request'])

    def test_job_inputs_and_retry_preserve_authoritative_reply(self):
        old = self.use('infer', self.job())
        again = self.use('infer', self.job())
        self.assertFalse(again['created'])
        self.assertEqual(again['delivery'], old['delivery'])
        with self.assertRaisesRegex(Violation, 'already describes another request'):
            self.use('infer', {**self.job(), 'text': 'cool'})
        self.assertEqual(self.use('verify-delivery', 'item', {'delivery': old['delivery']['delivery']})['matches'], True)
        self.assertFalse(self.use('verify-delivery', 'item', {'delivery': '5' * 64})['matches'])

    def test_queued_job_cannot_compute_in_other_generation(self):
        self.start()
        self.practice()
        self.use('adopt', 'notice')
        with self.assertRaisesRegex(Violation, 'no longer on the active rack'):
            self.use('compute', 'item')
        view = self.use('job', 'item')
        self.assertEqual(view['state'], 'queued')
        self.assertIsNone(view['execution'])

    def test_forbidden_lane_does_not_leave_a_work_item(self):
        self.practice()
        self.use('adopt', 'notice')
        with self.assertRaisesRegex(Violation, 'requires one reference and one candidate'):
            self.use('infer', self.job('needs-probe', 'probe'))
        with self.assertRaisesRegex(Violation, 'unknown jobs record'):
            self.use('job', 'needs-probe')
        fallback = self.use('infer', self.job('live'))
        self.assertEqual(fallback['delivery']['outputs'][0]['category'], 'stable')
        self.assertEqual(fallback['delivery']['outputs'][0]['role'], 'reference')

    def test_history_retains_delivered_receipt_after_adoption(self):
        success = self.use('infer', self.job())
        self.practice()
        self.use('adopt', 'notice')
        self.assertEqual(self.use('job', 'item')['delivery'], success['delivery'])
        self.assertFalse(self.use('collect', 'item')['created'])
        state = self.use('lane', 'live')
        self.assertEqual(state['older_jobs'], 1)
        self.assertEqual(state['total_states'], {'delivered': 1})
        self.assertEqual(state['active_states'], {})

    def test_new_same_rack_probe_is_a_distinct_consumable_result(self):
        first = self.use('infer', self.job('first', 'probe'))
        self.practice('routine')
        self.use('adopt', 'routine', 'inspection')
        second = self.use('infer', self.job('second', 'probe'))
        self.assertEqual(first['delivery']['outputs'], second['delivery']['outputs'])
        self.assertEqual(first['generation'], 0)
        self.assertEqual(second['generation'], 1)
        self.assertNotEqual(first['delivery']['execution'], second['delivery']['execution'])
        self.assertNotEqual(first['delivery']['delivery'], second['delivery']['delivery'])
        roles = self.use('delivery-check', 'second')['delivery_status']['output_roles']
        self.assertEqual(roles, ['reference', 'candidate'])
        self.assertEqual(self.use('lane', 'probe')['older_jobs'], 1)
