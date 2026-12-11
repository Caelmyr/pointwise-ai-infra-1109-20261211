"""End-to-end, clean-ledger acceptance replay for Breakerwatch.

The replay tells the same story the operator workbook asks for and records
every observable fact on one SQLite journal:

1. Two frozen four-sample materials at boundary power 2 (risk units ``4/1``):
   ``fail fail pass pass`` crosses at position 2 and keeps that first-crossing
   witness forever; ``fail pass fail pass`` ends at the same ``1/1`` reading
   but never reaches the boundary.  The crossing material is received out of
   order (second half first), re-read through a reopened ledger, witness
   verified and actually issued as a risk stop order.
2. The on-duty line's actual ``adopt`` uses the workbench's responsible
   default (``fallback``: two reference seats).  Pre-stop delivered candidate
   results stay readable; a candidate result computed but uncollected at
   stop time is settled ``withdrawn`` with the rack-gate reason; the new
   reference-pair layout serves live business and blocks probe until a later
   inspection placement.
3. An independently authorized operator practice stop drives the same
   collection gate without any statistics branch; both ``--policy`` kinds
   remain available as drills and never add physical seats.
4. Two probe generation-replacement archives end on the same physical
   inspection layout: the continuous-seat archive still hands out the
   original staged execution; the archive with a real candidate-seat
   interruption cannot hand out the waiting piece, while a re-executed
   piece after restoration can.  Repeated collections never replace an
   execution or emit a second delivery.

``run_replay`` returns a JSON-serialisable evidence report and raises
``Violation`` (CLI status 2) if any contract check fails.
"""
from contextlib import contextmanager

from .contracts import Violation
from .rehearsal import fixture
from .workshop import Desk

BOUNDARY_POWER = 2          # hold_power 2 == boundary 2**2 == 4/1 risk units
QUOTA = 4
REVIEWERS = ['desk-a', 'desk-b']
OPERATOR = 'lead'
REFERENCE = 'stable-a'
CANDIDATE = 'trial-b'

MAIN_LINE = 'watch'
CONTROL_LINE = 'handover'
HARBOR_LINE = 'harbor'
JETTY_LINE = 'jetty'

FFPP = ['fail', 'fail', 'pass', 'pass']
FPFP = ['fail', 'pass', 'fail', 'pass']

MAIN_STOP = 'stop-ffpp'
CONTROL_STOP = 'approved-drill'
CONTROL_INSPECTION = 'inspect-drill'
HARBOR_OPEN = 'harbor-inspect'
HARBOR_SWAP_ONE = 'harbor-swap-one'
HARBOR_SWAP_TWO = 'harbor-swap-two'
JETTY_OPEN = 'jetty-inspect'
JETTY_FREE = 'jetty-free'
JETTY_RESTORE = 'jetty-restore'


def line_record(name):
    return {'line': name, 'operator': OPERATOR, 'reference': REFERENCE, 'candidate': CANDIDATE}


def profile_record(trial):
    return {'trial': trial, 'hold_power': BOUNDARY_POWER, 'quota': QUOTA, 'auditors': list(REVIEWERS)}


@contextmanager
def reopened_desk(location):
    """A fresh journal connection, standing in for a restarted operator process."""
    with Desk(location) as desk:
        yield desk


class Replay:
    def __init__(self, desk, location):
        self.desk = desk
        self.location = location
        self.report = {'entry': 'breakerwatch.replay', 'format': 1, 'db': location,
                       'boundary_units': '4/1', 'support': {'reviewers': list(REVIEWERS),
                                                            'hold_power': BOUNDARY_POWER,
                                                            'quota': QUOTA},
                       'checks': []}

    def check(self, name, condition, detail=None):
        entry = {'name': name, 'passed': bool(condition)}
        if detail is not None:
            entry['detail'] = detail
        self.report['checks'].append(entry)
        if not condition:
            raise Violation(f'replay check failed: {name}' + (f' :: {detail}' if detail else ''))
        return entry

    def run(self, action, line=None, *args):
        return self.desk.run(action, line, *args)

    def expect_violation(self, name, callable_, fragment):
        try:
            callable_()
        except Violation as exc:
            self.check(name, fragment in str(exc), {'error': str(exc), 'expected_fragment': fragment})
            return str(exc)
        raise Violation(f'replay check failed: {name} (expected Violation containing {fragment!r})')

    def job_record(self, line, job):
        return self.desk.store.require(line, 'jobs', job)

    def all_events(self, line):
        events, after = [], 0
        while True:
            page = self.run('events', line, after, 100)
            events.extend(page['events'])
            if page['next'] is None:
                return events
            after = page['next']

    def event_jobs(self, line, kind):
        return [event for event in self.all_events(line) if event['kind'] == kind]

    # ------------------------------------------------------------------ #
    def risk_materials(self):
        d = self.desk
        self.run('register', line_record(MAIN_LINE))
        self.run('open', MAIN_LINE, profile_record('ffpp'))
        self.run('open', MAIN_LINE, profile_record('fpfp'))

        ff = fixture(FFPP)
        fp = fixture(FPFP)

        # Receive the second half (positions 3,4) before the first half.
        first_packet = self.run('submit', MAIN_LINE, 'ffpp', {'reviews': [ff[2], ff[3]]})
        gaps_mid = self.run('gaps', MAIN_LINE, 'ffpp')
        second_packet = self.run('submit', MAIN_LINE, 'ffpp', {'reviews': [ff[0], ff[1]]})
        gaps_full = self.run('gaps', MAIN_LINE, 'ffpp')

        self.check('ffpp-first-packet-receives-3-4', first_packet['added'] == [3, 4], first_packet)
        self.check('ffpp-gap-keeps-late-items-hidden',
                   gaps_mid['prefix'] == 0 and gaps_mid['missing'] == [[1, 3]]
                   and gaps_mid['waiting_after_gap'] == 2, gaps_mid)
        self.check('ffpp-second-packet-fills-1-2', second_packet['added'] == [1, 2], second_packet)
        self.check('ffpp-prefix-contiguous', gaps_full['prefix'] == 4 and gaps_full['missing'] == [], gaps_full)

        report_ff = self.run('report', MAIN_LINE, 'ffpp')
        path_ff = self.run('path', MAIN_LINE, 'ffpp', 0, 4)
        trace_ff = self.run('trace', MAIN_LINE, 'ffpp')

        # The companion material is received as one complete packet; its
        # terminal reading matches FFPP but its path never reaches the line.
        fp_packet = self.run('submit', MAIN_LINE, 'fpfp', {'reviews': fp})
        self.check('fpfp-packet-receives-all-four', fp_packet['added'] == [1, 2, 3, 4], fp_packet)
        report_fp = self.run('report', MAIN_LINE, 'fpfp')
        path_fp = self.run('path', MAIN_LINE, 'fpfp', 0, 4)
        comparison = self.run('compare', MAIN_LINE, 'ffpp', 'fpfp')

        self.check('ffpp-terminal-reading-is-1/1', report_ff['terminal_units'] == '1/1',
                   report_ff['terminal_units'])
        self.check('ffpp-peak-is-boundary-4/1', report_ff['peak_units'] == '4/1',
                   report_ff['peak_units'])
        self.check('ffpp-first-crossing-at-position-2', report_ff['trigger'] == 2
                   and report_ff['witness']['sequence'] == 2
                   and report_ff['witness']['units'] == '4/1', report_ff['witness'])
        self.check('ffpp-crossing-survives-later-passes',
                   report_ff['status'] == 'hold' and report_ff['crossed'] is True
                   and report_ff['crossing_recovered'] is True,
                   {'status': report_ff['status'], 'recovered': report_ff['crossing_recovered']})
        self.check('ffpp-support-counts',
                   report_ff['failures'] == 2 and report_ff['passes'] == 2 and report_ff['reviewed'] == 4,
                   {'failures': report_ff['failures'], 'passes': report_ff['passes']})
        self.check('ffpp-exact-unit-path',
                   [point['units'] for point in path_ff['points']] == ['2/1', '4/1', '2/1', '1/1'],
                   [point['units'] for point in path_ff['points']])
        self.check('ffpp-crossing-interval-evidence',
                   trace_ff['above_intervals'] == [{'begin': 2, 'end': 3}], trace_ff['above_intervals'])

        self.check('fpfp-terminal-reading-also-1/1', report_fp['terminal_units'] == '1/1',
                   report_fp['terminal_units'])
        self.check('fpfp-peak-only-2/1', report_fp['peak_units'] == '2/1', report_fp['peak_units'])
        self.check('fpfp-never-reaches-boundary',
                   report_fp['trigger'] is None and report_fp['status'] == 'observing'
                   and report_fp['crossed'] is False, report_fp)
        self.check('fpfp-exact-unit-path',
                   [point['units'] for point in path_fp['points']] == ['2/1', '1/1', '2/1', '1/1'],
                   [point['units'] for point in path_fp['points']])
        self.check('same-terminal-totals-different-crossing',
                   comparison['same_totals'] is True and comparison['same_peak'] is False
                   and comparison['trigger_positions'] == [2, None], comparison)

        witness = {'witness': report_ff['witness_id'], 'trigger': report_ff['trigger']}
        witness_verify = self.run('verify-witness', MAIN_LINE, 'ffpp', witness)
        self.check('ffpp-witness-verifies-before-issuance',
                   witness_verify['valid'] is True and witness_verify['witness'] == report_ff['witness_id'],
                   witness_verify)

        # Reopen the ledger through a fresh connection and re-read the witness.
        if self.location == ':memory:':
            reopened_report = self.run('report', MAIN_LINE, 'ffpp')
            reopened_verify = self.run('verify-witness', MAIN_LINE, 'ffpp', witness)
            restart = {'mode': 'in-memory-same-connection'}
        else:
            with reopened_desk(self.location) as rd:
                reopened_report = rd.run('report', MAIN_LINE, 'ffpp')
                reopened_verify = rd.run('verify-witness', MAIN_LINE, 'ffpp', witness)
                reopened_gaps = rd.run('gaps', MAIN_LINE, 'ffpp')
            restart = {'mode': 'fresh-desktop-connection', 'database': self.location,
                       'reopened_prefix': reopened_gaps['prefix']}
        self.check('reopen-preserves-first-witness',
                   reopened_report['witness_id'] == report_ff['witness_id']
                   and reopened_report['trigger'] == 2
                   and reopened_report['terminal_units'] == '1/1',
                   {'witness_id': reopened_report['witness_id'], 'trigger': reopened_report['trigger']})
        self.check('reopened-witness-still-verifies', reopened_verify['valid'] is True, reopened_verify)

        # Actual issuance: only the crossing material can produce a risk order.
        hold_first = self.run('hold', MAIN_LINE, 'ffpp', MAIN_STOP)
        hold_retry = self.run('hold', MAIN_LINE, 'ffpp', MAIN_STOP)
        self.check('ffpp-stop-order-issued-on-first-witness',
                   hold_first['created'] is True
                   and hold_first['order']['kind'] == 'risk'
                   and hold_first['order']['source']['trigger'] == 2
                   and hold_first['order']['source']['witness'] == report_ff['witness_id'],
                   hold_first['order'])
        self.check('ffpp-stop-order-retry-is-identical',
                   hold_retry['created'] is False and hold_retry['order'] == hold_first['order'],
                   hold_retry)
        self.expect_violation('fpfp-cannot-issue-stop',
                              lambda: self.run('hold', MAIN_LINE, 'fpfp', 'stop-fpfp'),
                              'no qualified risk hold')

        self.report['risk_materials'] = {
            'ffpp': {'intake': {'first_packet': first_packet, 'gaps_mid': gaps_mid,
                                'second_packet': second_packet, 'gaps_full': gaps_full},
                     'report': report_ff, 'path_units': [p['units'] for p in path_ff['points']],
                     'trace': trace_ff, 'witness_check': witness_verify,
                     'hold': hold_first['order'], 'hold_retry_created': hold_retry['created']},
            'fpfp': {'intake': fp_packet, 'report': report_fp,
                     'path_units': [p['units'] for p in path_fp['points']],
                     'hold_attempt': {'order': 'stop-fpfp', 'rejected': True,
                                      'error': 'no qualified risk hold'}},
            'compare': comparison, 'restart': restart}
        self.report['first_evidence'] = {
            'line': MAIN_LINE, 'trial': 'ffpp', 'profile': report_ff['profile'],
            'boundary_units': '4/1', 'crossing_position': 2, 'crossing_units': '4/1',
            'witness_id': report_ff['witness_id'], 'crossing_marker': report_ff['crossing_marker'],
            'revealed_evidence': report_ff['evidence'],
            'support_counts': {'failures': report_ff['failures'], 'passes': report_ff['passes'],
                               'reviewed': report_ff['reviewed']},
            'order_certificate': hold_first['order']['certificate'],
            'order_source': hold_first['order']['source']}

    # ------------------------------------------------------------------ #
    def same_case_takeover(self):
        d = self.desk
        # --- Before the stop: a delivered candidate live result is history.
        early = d.run('infer', MAIN_LINE, {'job': 'early-live', 'lane': 'live',
                                            'text': 'failure watch anomaly'})
        self.check('pre-stop-candidate-live-delivered',
                   early['state'] == 'delivered'
                   and early['delivery']['outputs'][0]['role'] == 'candidate'
                   and early['delivery']['outputs'][0]['revision'] == CANDIDATE
                   and early['delivery']['outputs'][0]['category'] == 'alert',
                   early['delivery']['outputs'])
        early_digest = early['delivery']['delivery']

        # A second candidate live execution is computed but never collected
        # before the takeover -- the incident from the shift report.
        d.run('start', MAIN_LINE, {'job': 'late-live', 'lane': 'live', 'text': 'watch cool quiet'})
        late_ready = d.run('compute', MAIN_LINE, 'late-live')
        self.check('late-live-staged-ready', late_ready['state'] == 'ready'
                   and late_ready['delivery'] is None, late_ready['state'])

        # Paired same-input inspection is available on the normal rack too.
        pair_before = d.run('infer', MAIN_LINE, {'job': 'pair-before', 'lane': 'probe',
                                                 'text': 'watch cool quiet'})
        self.check('pre-stop-paired-inspection-delivered',
                   [o['role'] for o in pair_before['delivery']['outputs']] == ['reference', 'candidate']
                   and [o['seat'] for o in pair_before['delivery']['outputs']] == ['compute-1', 'compute-2']
                   and [o['category'] for o in pair_before['delivery']['outputs']] == ['stable', 'alert'],
                   pair_before['delivery']['outputs'])

        # --- Actual adoption of the formal stop with the owned default.
        self.check('risk-default-is-fallback', Desk.RISK_DEFAULT_POLICY == 'fallback',
                   {'RISK_DEFAULT_POLICY': Desk.RISK_DEFAULT_POLICY})
        adopted = d.run('adopt', MAIN_LINE, MAIN_STOP)
        installed = adopted['installed']
        self.check('risk-adopt-installs-reference-pair',
                   adopted['created'] is True and adopted['active_generation'] == 1
                   and installed['policy'] == 'fallback' and installed['order'] == MAIN_STOP
                   and [(s['seat'], s['role'], s['revision']) for s in installed['seats']] ==
                   [('compute-1', 'reference', REFERENCE), ('compute-2', 'reference', REFERENCE)],
                   {'generation': installed['generation'], 'policy': installed['policy'],
                    'seats': installed['seats']})
        rack_after = d.run('rack', MAIN_LINE)
        self.check('post-stop-live-routes-to-two-references',
                   rack_after['seat_counts'] == {'reference': 2, 'candidate': 0}
                   and rack_after['paths']['live']['eligible'] is True
                   and rack_after['paths']['live']['models'] == ['reference']
                   and rack_after['paths']['probe']['eligible'] is False,
                   {'seat_counts': rack_after['seat_counts'], 'paths': rack_after['paths']})

        # --- The uncollected pre-stop candidate answer must not go out now.
        late_collect = d.run('collect', MAIN_LINE, 'late-live')
        late_repeat = d.run('collect', MAIN_LINE, 'late-live')
        self.check('stale-candidate-result-settled-withdrawn',
                   late_collect['state'] == 'withdrawn' and late_collect['created'] is True
                   and late_collect['delivery'] is None
                   and late_collect['withdrawal']['reason'] == 'seat-arrangement-interrupted'
                   and late_collect['withdrawal']['interrupted_generation'] == 1
                   and late_collect['withdrawal']['interrupting_order'] == MAIN_STOP
                   and late_collect['withdrawal']['seat'] == 'compute-2'
                   and late_collect['withdrawal']['expected'] == {'role': 'candidate', 'revision': CANDIDATE}
                   and late_collect['withdrawal']['actual'] == {'role': 'reference', 'revision': REFERENCE},
                   late_collect['withdrawal'])
        self.check('withdrawn-repeat-reads-same-reason',
                   late_repeat['created'] is False and late_repeat['state'] == 'withdrawn'
                   and late_repeat['withdrawal'] == late_collect['withdrawal'], late_repeat)
        withdrawn_events = [e for e in self.event_jobs(MAIN_LINE, 'job-withdrawn')
                            if e['detail'].get('job') == 'late-live']
        self.check('single-withdrawal-event-for-late-live', len(withdrawn_events) == 1,
                   [e['position'] for e in withdrawn_events])

        # --- Already delivered history remains readable and non-replaceable.
        early_read = d.run('job', MAIN_LINE, 'early-live')
        early_again = d.run('collect', MAIN_LINE, 'early-live')
        pair_read = d.run('job', MAIN_LINE, 'pair-before')
        pair_again = d.run('collect', MAIN_LINE, 'pair-before')
        self.check('pre-stop-candidate-delivery-read-back',
                   early_read['state'] == 'delivered'
                   and early_read['delivery']['delivery'] == early_digest, early_read['delivery'])
        self.check('delivered-repeat-does-not-reemit',
                   early_again['created'] is False
                   and early_again['delivery']['delivery'] == early_digest, early_again)
        self.check('pre-stop-pair-delivery-read-back',
                   pair_read['state'] == 'delivered'
                   and pair_read['delivery'] == pair_before['delivery'], pair_read['delivery'])
        self.check('pair-repeat-keeps-original-execution',
                   pair_again['created'] is False and pair_again['delivery'] == pair_before['delivery'],
                   pair_again)

        # --- New live business on the reference pair is collectible now.
        after_live = d.run('infer', MAIN_LINE, {'job': 'after-failover-live', 'lane': 'live',
                                                 'text': 'ready cool quiet'})
        self.check('post-stop-reference-live-delivered',
                   after_live['state'] == 'delivered' and after_live['generation'] == 1
                   and len(after_live['delivery']['outputs']) == 1
                   and after_live['delivery']['outputs'][0]['role'] == 'reference'
                   and after_live['delivery']['outputs'][0]['seat'] == 'compute-1'
                   and after_live['delivery']['outputs'][0]['revision'] == REFERENCE
                   and after_live['delivery']['outputs'][0]['category'] == 'stable',
                   after_live['delivery']['outputs'])

        # --- Manual inspection cannot run on a reference-only rack: wait next round.
        probe_error = self.expect_violation(
            'post-stop-probe-blocked',
            lambda: d.run('infer', MAIN_LINE, {'job': 'after-probe', 'lane': 'probe',
                                               'text': 'watch cool quiet'}),
            'paired inspection requires one reference and one candidate seat')
        self.expect_violation('blocked-probe-leaves-no-job-record',
                               lambda: d.run('job', MAIN_LINE, 'after-probe'), 'unknown jobs record')

        # A risk order cannot accept a placement override; the default stands.
        self.expect_violation('risk-order-rejects-policy-override',
                               lambda: d.run('adopt', MAIN_LINE, MAIN_STOP, 'inspection'),
                               'only a practice order accepts a placement override')
        rack_still = d.run('rack', MAIN_LINE)
        self.check('risk-default-unchanged-after-override-rejection',
                   rack_still['generation'] == 1 and rack_still['order'] == MAIN_STOP
                   and rack_still['policy'] == 'fallback', rack_still)

        receipt = d.run('receipt', MAIN_LINE, MAIN_STOP)
        history = d.run('notice-history', MAIN_LINE, MAIN_STOP)
        authorities = d.run('authorities', MAIN_LINE)
        self.check('risk-receipt-links-first-witness-and-generation',
                   receipt['applied'] is True and receipt['active'] is True
                   and receipt['generation'] == 1
                   and receipt['authority']['review_position'] == 2
                   and receipt['authority']['witness'] == self.report['first_evidence']['witness_id'],
                   receipt)
        self.check('risk-notice-history-linked', history['linked'] is True
                   and history['issue_event']['position'] < history['adoption_event']['position'],
                   {'issue': history['issue_event']['position'],
                    'adoption': history['adoption_event']['position']})
        self.check('main-authority-counts',
                   authorities['authorities']['risk'] == {'issued': 1, 'adopted': 1}
                   and authorities['authorities']['practice'] == {'issued': 0, 'adopted': 0},
                   authorities)

        self.report['same_case_takeover'] = {
            'default_policy': Desk.RISK_DEFAULT_POLICY,
            'early_live': {'job': 'early-live', 'delivery': early['delivery'],
                           'event': 'delivered-before-stop'},
            'late_live': {'job': 'late-live', 'staged_execution': late_ready['execution'],
                          'collect': late_collect, 'repeat_collect': late_repeat},
            'pair_before_stop': {'job': 'pair-before', 'delivery': pair_before['delivery']},
            'adoption': adopted, 'rack_after': rack_after,
            'after_failover_live': after_live,
            'after_probe_blocked': {'job': 'after-probe', 'error': probe_error},
            'receipt': receipt, 'notice_history': history, 'authorities': authorities}

    # ------------------------------------------------------------------ #
    def practice_control(self):
        d = self.desk
        d.run('register', line_record(CONTROL_LINE))
        exercise = {'order': CONTROL_STOP, 'operator': OPERATOR,
                    'reason': 'operator approved practice stop - control path'}
        issued = d.run('order', CONTROL_LINE, exercise)['order']
        check_before = d.run('check-order', CONTROL_LINE, issued)
        self.check('practice-order-verified-without-statistics',
                   check_before['known'] is True
                   and check_before['disposition'] == 'exact-local-order'
                   and check_before['applied'] is False
                   and check_before['kind'] == 'practice', check_before)

        d.run('start', CONTROL_LINE, {'job': 'drill-stale', 'lane': 'live', 'text': 'watch anomaly'})
        d.run('compute', CONTROL_LINE, 'drill-stale')
        adopted = d.run('adopt', CONTROL_LINE, CONTROL_STOP)  # no --policy: workbench default
        collected = d.run('collect', CONTROL_LINE, 'drill-stale')
        check_after = d.run('check-order', CONTROL_LINE, issued)
        self.check('practice-stop-uses-same-collection-gate',
                   adopted['installed']['policy'] == 'fallback'
                   and collected['state'] == 'withdrawn'
                   and collected['withdrawal']['reason'] == 'seat-arrangement-interrupted'
                   and collected['withdrawal']['interrupting_order'] == CONTROL_STOP,
                   {'adopt_policy': adopted['installed']['policy'], 'collect': collected})
        self.check('practice-order-shows-applied-after-adoption',
                   check_after['known'] is True and check_after['applied'] is True, check_after)

        second = {'order': CONTROL_INSPECTION, 'operator': OPERATOR,
                  'reason': 'paired inspection practice placement'}
        d.run('order', CONTROL_LINE, second)
        inspection_adopt = d.run('adopt', CONTROL_LINE, CONTROL_INSPECTION, 'inspection')
        drill_pair = d.run('infer', CONTROL_LINE, {'job': 'drill-pair', 'lane': 'probe',
                                                    'text': 'watch cool quiet'})
        layouts = d.run('layouts', CONTROL_LINE, 0, 10)
        seat_counts = {gen['generation']: len(gen['seats']) for gen in layouts['generations']}
        self.check('two-practice-policies-keep-exactly-two-seats',
                   seat_counts == {0: 2, 1: 2, 2: 2}, seat_counts)
        self.check('inspection-practice-runs-paired-comparison',
                   inspection_adopt['installed']['policy'] == 'inspection'
                   and [o['role'] for o in drill_pair['delivery']['outputs']] == ['reference', 'candidate']
                   and drill_pair['state'] == 'delivered', drill_pair['delivery']['outputs'])
        self.report['practice_control'] = {
            'order': issued, 'check_before': check_before,
            'adoption': adopted, 'drill_stale_collect': collected, 'check_after': check_after,
            'inspection_adoption': inspection_adopt, 'drill_pair': drill_pair,
            'seat_counts_by_generation': seat_counts}

    # ------------------------------------------------------------------ #
    def generation_archives(self):
        d = self.desk
        self._archive_continuous()
        self._archive_interrupted()

        harbor_rack = d.run('rack', HARBOR_LINE)
        jetty_rack = d.run('rack', JETTY_LINE)
        harbor_seats = [{'seat': s['seat'], 'role': s['role'], 'revision': s['revision']}
                        for s in harbor_rack['seats']]
        jetty_seats = [{'seat': s['seat'], 'role': s['role'], 'revision': s['revision']}
                       for s in jetty_rack['seats']]
        self.check('two-archives-end-on-same-physical-layout',
                   harbor_rack['generation'] == 3 and jetty_rack['generation'] == 3
                   and harbor_rack['policy'] == jetty_rack['policy'] == 'inspection'
                   and harbor_seats == jetty_seats == [
                       {'seat': 'compute-1', 'role': 'reference', 'revision': REFERENCE},
                       {'seat': 'compute-2', 'role': 'candidate', 'revision': CANDIDATE}],
                   {'harbor_seats': harbor_seats, 'jetty_seats': jetty_seats})
        self.check('same-physical-layout-distinct-manifests',
                   harbor_rack['layout'] != jetty_rack['layout']
                   and harbor_rack['order'] == HARBOR_SWAP_TWO
                   and jetty_rack['order'] == JETTY_RESTORE,
                   {'harbor_layout': harbor_rack['layout'], 'jetty_layout': jetty_rack['layout']})

        for line in (HARBOR_LINE, JETTY_LINE):
            audit = d.run('audit', line)
            page = d.run('page-check', line, 0, 100)
            self.check(f'{line}-journal-intact',
                       audit['fingerprint_intact'] is True and page['verified'] == audit['clock'],
                       {'audit': audit, 'page_verified': page['verified']})

    def _practice(self, line, name, reason):
        return self.run('order', line, {'order': name, 'operator': OPERATOR, 'reason': reason})['order']

    def _archive_continuous(self):
        d = self.desk
        d.run('register', line_record(HARBOR_LINE))
        self._practice(HARBOR_LINE, HARBOR_OPEN, 'inspection arrangement for waiting pair')
        open_adopt = d.run('adopt', HARBOR_LINE, HARBOR_OPEN, 'inspection')
        self.check('harbor-starts-on-inspection-gen1', open_adopt['active_generation'] == 1
                   and open_adopt['installed']['policy'] == 'inspection')

        d.run('start', HARBOR_LINE, {'job': 'harbor-pair', 'lane': 'probe', 'text': 'watch cool quiet'})
        ready = d.run('compute', HARBOR_LINE, 'harbor-pair')
        original = self.job_record(HARBOR_LINE, 'harbor-pair')['run']
        self.check('harbor-pair-computed-and-staged', ready['state'] == 'ready'
                   and len(original['outputs']) == 2, ready['state'])

        self._practice(HARBOR_LINE, HARBOR_SWAP_ONE, 'first replacement preserves comparison seats')
        swap_one = d.run('adopt', HARBOR_LINE, HARBOR_SWAP_ONE, 'inspection')
        self._practice(HARBOR_LINE, HARBOR_SWAP_TWO, 'second replacement preserves comparison seats')
        swap_two = d.run('adopt', HARBOR_LINE, HARBOR_SWAP_TWO, 'inspection')
        self.check('harbor-two-replacements-keep-seat-bindings',
                   [(s['seat'], s['role'], s['revision']) for s in swap_one['installed']['seats']]
                   == [(s['seat'], s['role'], s['revision']) for s in swap_two['installed']['seats']]
                   == [('compute-1', 'reference', REFERENCE), ('compute-2', 'candidate', CANDIDATE)],
                   {'gen2': swap_one['installed']['seats'], 'gen3': swap_two['installed']['seats']})

        collected = d.run('collect', HARBOR_LINE, 'harbor-pair')
        repeated = d.run('collect', HARBOR_LINE, 'harbor-pair')
        verified = d.run('verify-delivery', HARBOR_LINE, 'harbor-pair',
                         {'delivery': collected['delivery']['delivery']})
        delivered_events = [e for e in self.event_jobs(HARBOR_LINE, 'job-delivered')
                            if e['detail'].get('job') == 'harbor-pair']
        withdrawn_events = [e for e in self.event_jobs(HARBOR_LINE, 'job-withdrawn')
                             if e['detail'].get('job') == 'harbor-pair']
        self.check('harbor-old-pair-collected-on-original-execution',
                   collected['state'] == 'delivered' and collected['created'] is True
                   and collected['delivery']['execution'] == original['execution']
                   and collected['delivery']['outputs'] == original['outputs']
                   and verified['matches'] is True,
                   {'collected_execution': collected['delivery']['execution'],
                    'original_execution': original['execution'], 'verified': verified})
        self.check('harbor-repeat-collect-is-idempotent',
                   repeated['created'] is False and repeated['delivery'] == collected['delivery'], repeated)
        self.check('harbor-single-delivery-event',
                   len(delivered_events) == 1 and not withdrawn_events,
                   {'delivered': [e['position'] for e in delivered_events],
                    'withdrawn': [e['position'] for e in withdrawn_events]})
        self.report.setdefault('archives', {})['harbor'] = {
            'open_adoption': open_adopt, 'swap_one_generation': swap_one['active_generation'],
            'swap_two_generation': swap_two['active_generation'],
            'original_execution': original['execution'], 'original_outputs': original['outputs'],
            'collect': collected, 'repeat_collect_created': repeated['created'],
            'delivery_verify': verified,
            'delivery_event_positions': [e['position'] for e in delivered_events]}

    def _archive_interrupted(self):
        d = self.desk
        d.run('register', line_record(JETTY_LINE))
        self._practice(JETTY_LINE, JETTY_OPEN, 'inspection arrangement for waiting pair')
        open_adopt = d.run('adopt', JETTY_LINE, JETTY_OPEN, 'inspection')
        self.check('jetty-starts-on-inspection-gen1', open_adopt['active_generation'] == 1)

        d.run('start', JETTY_LINE, {'job': 'jetty-pair', 'lane': 'probe', 'text': 'watch cool quiet'})
        d.run('compute', JETTY_LINE, 'jetty-pair')
        original = self.job_record(JETTY_LINE, 'jetty-pair')['run']

        # Actually vacate the candidate seat and run a reference live request.
        self._practice(JETTY_LINE, JETTY_FREE, 'free candidate seat for a reference live request')
        freed = d.run('adopt', JETTY_LINE, JETTY_FREE, 'fallback')
        self.check('jetty-candidate-seat-freed-at-gen2',
                   freed['active_generation'] == 2 and freed['installed']['policy'] == 'fallback'
                   and [(s['seat'], s['role']) for s in freed['installed']['seats']] ==
                   [('compute-1', 'reference'), ('compute-2', 'reference')], freed['installed']['seats'])
        ref_live = d.run('infer', JETTY_LINE, {'job': 'jetty-ref-live', 'lane': 'live',
                                                'text': 'ready cool quiet'})
        self.check('jetty-reference-live-runs-during-interruption',
                   ref_live['state'] == 'delivered' and ref_live['generation'] == 2
                   and ref_live['delivery']['outputs'][0]['role'] == 'reference'
                   and ref_live['delivery']['outputs'][0]['category'] == 'stable',
                   ref_live['delivery']['outputs'])

        # Restore the same inspection arrangement.
        self._practice(JETTY_LINE, JETTY_RESTORE, 'restore paired inspection arrangement')
        restored = d.run('adopt', JETTY_LINE, JETTY_RESTORE, 'inspection')
        self.check('jetty-restores-inspection-gen3',
                   restored['active_generation'] == 3 and restored['installed']['policy'] == 'inspection'
                   and [(s['seat'], s['role'], s['revision']) for s in restored['installed']['seats']] ==
                   [('compute-1', 'reference', REFERENCE), ('compute-2', 'candidate', CANDIDATE)],
                   restored['installed']['seats'])

        # The waiting piece was staged before the real interruption: it cannot go out.
        old_collect = d.run('collect', JETTY_LINE, 'jetty-pair')
        old_repeat = d.run('collect', JETTY_LINE, 'jetty-pair')
        old_events = [e for e in self.event_jobs(JETTY_LINE, 'job-withdrawn')
                      if e['detail'].get('job') == 'jetty-pair']
        self.check('jetty-waiting-pair-denied-after-interruption',
                   old_collect['state'] == 'withdrawn' and old_collect['delivery'] is None
                   and old_collect['withdrawal']['reason'] == 'seat-arrangement-interrupted'
                   and old_collect['withdrawal']['interrupted_generation'] == 2
                   and old_collect['withdrawal']['interrupting_order'] == JETTY_FREE
                   and old_collect['withdrawal']['seat'] == 'compute-2',
                   old_collect['withdrawal'])
        self.check('jetty-denied-repeat-keeps-reason',
                   old_repeat['created'] is False and old_repeat['withdrawal'] == old_collect['withdrawal'],
                   old_repeat)
        self.check('jetty-single-withdrawal-event', len(old_events) == 1,
                   [e['position'] for e in old_events])

        # A fresh same-field execution after restoration is collectible.
        redo = d.run('infer', JETTY_LINE, {'job': 'jetty-pair-redo', 'lane': 'probe',
                                            'text': 'watch cool quiet'})
        redo_repeat = d.run('collect', JETTY_LINE, 'jetty-pair-redo')
        self.check('jetty-redone-pair-delivered-after-restore',
                   redo['state'] == 'delivered' and redo['generation'] == 3
                   and [o['role'] for o in redo['delivery']['outputs']] == ['reference', 'candidate']
                   and redo['delivery']['execution'] != original['execution']
                   and redo['delivery']['outputs'] == original['outputs'],
                   {'redo_execution': redo['delivery']['execution'],
                    'original_execution': original['execution']})
        self.check('jetty-redo-repeat-idempotent',
                   redo_repeat['created'] is False and redo_repeat['delivery'] == redo['delivery'],
                   redo_repeat)
        redo_events = [e for e in self.event_jobs(JETTY_LINE, 'job-delivered')
                       if e['detail'].get('job') == 'jetty-pair-redo']
        ref_events = [e for e in self.event_jobs(JETTY_LINE, 'job-delivered')
                      if e['detail'].get('job') == 'jetty-ref-live']
        self.check('jetty-distinct-delivery-segments',
                   len(redo_events) == 1 and len(ref_events) == 1,
                   {'redo': [e['position'] for e in redo_events],
                    'ref_live': [e['position'] for e in ref_events]})
        self.report.setdefault('archives', {})['jetty'] = {
            'open_adoption': open_adopt, 'freed_adoption': freed,
            'ref_live_during_break': ref_live, 'restore_adoption': restored,
            'old_pair_collect': old_collect, 'old_pair_repeat_created': old_repeat['created'],
            'redo_pair': redo, 'redo_repeat_created': redo_repeat['created'],
            'original_execution': original['execution'], 'original_outputs': original['outputs']}

    # ------------------------------------------------------------------ #
    def reopen_readback(self, rd):
        """Read the decisive facts back through a brand-new process connection."""
        def job(line, name):
            return rd.run('job', line, name)

        ff_report = rd.run('report', MAIN_LINE, 'ffpp')
        watch_rack = rd.run('rack', MAIN_LINE)
        stop_receipt = rd.run('receipt', MAIN_LINE, MAIN_STOP)
        control_rack = rd.run('rack', CONTROL_LINE)
        harbor_rack = rd.run('rack', HARBOR_LINE)
        jetty_rack = rd.run('rack', JETTY_LINE)
        readback = {
            'risk_ffpp': {'trigger': ff_report['trigger'], 'witness_id': ff_report['witness_id'],
                          'terminal_units': ff_report['terminal_units'], 'status': ff_report['status']},
            'watch_rack': {'generation': watch_rack['generation'], 'policy': watch_rack['policy'],
                           'order': watch_rack['order'],
                           'seats': [{'seat': s['seat'], 'role': s['role'], 'revision': s['revision']}
                                     for s in watch_rack['seats']]},
            'stop_receipt': {'applied': stop_receipt['applied'], 'active': stop_receipt['active'],
                             'generation': stop_receipt['generation'],
                             'review_position': stop_receipt['authority']['review_position'],
                             'witness': stop_receipt['authority']['witness']},
            'jobs': {
                'early-live': {'state': job(MAIN_LINE, 'early-live')['state'],
                              'delivery': job(MAIN_LINE, 'early-live')['delivery']['delivery']},
                'late-live': {'state': job(MAIN_LINE, 'late-live')['state'],
                              'reason': job(MAIN_LINE, 'late-live')['withdrawal']['reason']},
                'after-failover-live': {'state': job(MAIN_LINE, 'after-failover-live')['state']},
                'handover/drill-stale': {'state': job(CONTROL_LINE, 'drill-stale')['state'],
                                         'reason': job(CONTROL_LINE, 'drill-stale')['withdrawal']['reason']},
                'harbor/harbor-pair': {'state': job(HARBOR_LINE, 'harbor-pair')['state'],
                                       'delivery': job(HARBOR_LINE, 'harbor-pair')['delivery']['delivery']},
                'jetty/jetty-pair': {'state': job(JETTY_LINE, 'jetty-pair')['state'],
                                     'reason': job(JETTY_LINE, 'jetty-pair')['withdrawal']['reason']},
                'jetty/jetty-pair-redo': {'state': job(JETTY_LINE, 'jetty-pair-redo')['state']}},
            'control_rack': {'generation': control_rack['generation'], 'policy': control_rack['policy']},
            'harbor_rack': {'generation': harbor_rack['generation'], 'policy': harbor_rack['policy']},
            'jetty_rack': {'generation': jetty_rack['generation'], 'policy': jetty_rack['policy']},
            'audits': {line: rd.run('audit', line) for line in
                       (MAIN_LINE, CONTROL_LINE, HARBOR_LINE, JETTY_LINE)}}
        self.check('reopen-readback-all-decisive-states',
                   readback['risk_ffpp'] == {'trigger': 2, 'witness_id': self.report['first_evidence']['witness_id'],
                                             'terminal_units': '1/1', 'status': 'hold'}
                   and readback['watch_rack']['generation'] == 1
                   and readback['watch_rack']['policy'] == 'fallback'
                   and readback['stop_receipt']['review_position'] == 2
                   and readback['jobs']['late-live']['reason'] == 'seat-arrangement-interrupted'
                   and readback['jobs']['harbor/harbor-pair']['state'] == 'delivered'
                   and readback['jobs']['jetty/jetty-pair']['state'] == 'withdrawn'
                   and readback['jobs']['jetty/jetty-pair-redo']['state'] == 'delivered'
                   and all(a['fingerprint_intact'] for a in readback['audits'].values()),
                   readback)
        return readback


def run_replay(location):
    """Execute the full acceptance replay on ``location`` and return its report."""
    with Desk(location) as desk:
        replay = Replay(desk, location)
        replay.risk_materials()
        replay.same_case_takeover()
        replay.practice_control()
        replay.generation_archives()
        in_process_readback = replay.reopen_readback(desk)
        replay.report['final_readback_in_process'] = in_process_readback

    if location == ':memory:':
        replay.report['restart_proof'] = {'mode': 'in-memory-single-connection'}
        replay.report['reopen_readback'] = in_process_readback
    else:
        with reopened_desk(location) as rd:
            replay.report['reopen_readback'] = replay.reopen_readback(rd)
        replay.report['restart_proof'] = {'mode': 'fresh-desktop-connection', 'database': location}

    replay.report['ok'] = all(check['passed'] for check in replay.report['checks'])
    return replay.report
