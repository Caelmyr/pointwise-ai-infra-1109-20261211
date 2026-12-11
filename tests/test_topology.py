from breakerwatch.contracts import Violation

from support import Shift


class TestRack(Shift):
    def test_default_candidate_service_with_exact_two_seats(self):
        initial = self.use('rack')
        self.assertEqual(initial['generation'], 0)
        self.assertEqual(initial['seat_counts'], {'reference': 1, 'candidate': 1})
        self.assertEqual(initial['paths']['live']['models'], ['candidate'])
        self.assertEqual(initial['paths']['probe']['models'], ['reference', 'candidate'])
        self.assertEqual(self.use('seats', 'candidate')['seats'], ['compute-2'])

    def test_adoption_changes_actual_capacity(self):
        self.practice()
        installed = self.use('adopt', 'notice')['installed']
        rack = self.use('rack')
        self.assertEqual(rack['seat_counts'], {'reference': 2, 'candidate': 0})
        self.assertEqual(rack['paths']['live']['models'], ['reference'])
        self.assertFalse(rack['paths']['probe']['eligible'])
        self.assertEqual(installed['layout'], rack['layout'])
        after = self.use('adoption', 'notice')
        self.assertTrue(after['active'])
        self.assertEqual(self.use('seats', 'reference')['seats'], ['compute-1', 'compute-2'])

    def test_retried_notice_preserves_newer_rack_generation(self):
        self.practice('one')
        older = self.use('adopt', 'one')['installed']
        self.practice('two')
        newer = self.use('adopt', 'two')['installed']
        retry = self.use('adopt', 'one')
        self.assertFalse(retry['created'])
        self.assertEqual(retry['installed'], older)
        self.assertEqual(retry['active_generation'], newer['generation'])
        self.assertEqual(self.use('rack')['order'], 'two')

    def test_unknown_order_does_not_advance_generation(self):
        with self.assertRaisesRegex(Violation, 'unknown orders record'):
            self.use('adopt', 'lost')
        self.assertEqual(self.use('rack')['generation'], 0)
        self.assertEqual(self.use('inventory')['counts']['rack'], 2)

    def test_generation_pages_and_fingerprints_survive_switch(self):
        base = self.use('rack')
        self.practice()
        self.use('adopt', 'notice')
        start = self.use('layouts', 0, 1)
        self.assertEqual(start['next'], 1)
        self.assertEqual(start['generations'][0]['layout'], base['layout'])
        checked = self.use('verify-layout', {'generation': 0, 'layout': base['layout']})
        self.assertTrue(checked['matches'])
        self.assertFalse(checked['currently_active'])
        self.assertIsNone(self.use('layouts', 1, 1)['next'])

    def test_real_seat_switch_is_reflected_in_comparison(self):
        self.practice()
        self.use('adopt', 'notice')
        comparison = self.use('same-rack', 0, 1)
        self.assertEqual(comparison['changed'], [{'seat': 'compute-2', 'before': 'trial-b', 'after': 'stable-a'}])
        self.assertEqual(comparison['unchanged'], ['compute-1'])
        self.assertFalse(comparison['routing_changes']['probe']['kept'])
        self.assertEqual(comparison['routing_changes']['live']['to'], ['reference'])
        self.assertEqual(self.use('seat-changes', 'candidate')['removed'], ['compute-2'])
        self.assertEqual(self.use('seat-changes', 'reference')['added'], ['compute-2'])

    def test_practice_override_reproduces_both_physical_layouts(self):
        self.practice('inspection')
        self.use('adopt', 'inspection', 'inspection')
        state = self.use('rack')
        self.assertFalse(state['paths']['live']['eligible'])
        self.assertTrue(state['paths']['probe']['eligible'])
        self.practice('ref-only')
        self.use('adopt', 'ref-only', 'fallback')
        self.assertEqual(self.use('rack')['seat_counts'], {'reference': 2, 'candidate': 0})
        with self.assertRaisesRegex(Violation, 'another placement'):
            self.use('adopt', 'inspection', 'fallback')

    def test_equal_physical_layouts_have_distinct_generation_manifests(self):
        self.practice('morning')
        first = self.use('adopt', 'morning', 'inspection')['installed']
        self.practice('afternoon')
        second = self.use('adopt', 'afternoon', 'inspection')['installed']
        self.assertEqual(first['seats'], second['seats'])
        self.assertNotEqual(first['layout'], second['layout'])
        stale = self.use('verify-layout', {'generation': 1, 'layout': second['layout']})
        self.assertFalse(stale['matches'])
        self.assertFalse(stale['currently_active'])
        active = self.use('verify-layout', {'generation': 2, 'layout': second['layout']})
        self.assertTrue(active['matches'])
        self.assertTrue(active['currently_active'])
        self.assertEqual(self.use('seat-changes', 'candidate')['retained'], ['compute-2'])
