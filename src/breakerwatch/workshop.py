"""Public use cases. Votes, holds and delivery actions run against one journal."""
from .ballots import service as ballots
from .contracts import Violation
from .delivery import service as delivery
from .journal.service import Store
from .notices import service as notices
from .protocols import service as protocols
from .streak import service as streak
from .topology import service as topology


class Desk:
    # The on-duty operator's responsible default for a witness-verified stop
    # order: take the two-seat rack over onto two reference seats, keeping
    # live business on the trusted reference revision and pulling the
    # candidate out of live service. Paired inspection stays available only
    # through an independently authorized practice order with
    # --policy inspection; practice drills never replace this default.
    RISK_DEFAULT_POLICY = 'fallback'
    PRACTICE_DEFAULT_POLICY = 'fallback'

    def __init__(self, location):
        self.store = Store(location)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.store.__exit__(*args)

    def default_policy(self, order):
        if order['kind'] == 'risk':
            return self.RISK_DEFAULT_POLICY
        return self.PRACTICE_DEFAULT_POLICY

    def run(self, action, line=None, *args):
        writes = {'register', 'open', 'submit', 'order', 'hold', 'adopt', 'start', 'compute', 'collect', 'infer'}
        with self.store.transaction(write=action in writes):
            if action == 'register':
                metadata = protocols.register_line(self.store, line)
                if metadata['created']:
                    topology.initialize(self.store, metadata)
                return metadata
            if action == 'lines':
                return self.store.lines(line, *args)
            spec = protocols.line_contract(self.store, line)
            return self.perform(action, spec, *args)

    def perform(self, action, spec, *args):
        line = spec['line']
        store = self.store
        if action in {'profile', 'reviews', 'review', 'gaps', 'submit', 'report', 'path', 'frontier', 'hold', 'submit-preview', 'reviewer', 'trace', 'verify-witness', 'snippet', 'movement', 'source'}:
            profile = protocols.profile_at(store, line, args[0])
            output = self.evidence(action, line, profile, *args[1:])
            return output
        if action == 'compare':
            def report(trial):
                profile = protocols.profile_at(store, line, trial)
                return streak.qualification(profile, ballots.view(store, line, profile))

            return streak.review_change(*(report(name) for name in args))
        if action == 'open':
            return protocols.create_profile(store, line, *args)
        if action == 'line':
            return protocols.describe_line(store, line)
        if action == 'compare-profiles':
            return protocols.compare_profiles(store, line, *args)
        if action == 'order':
            return notices.issue_practice(store, line, *args)
        if action in ('propose', 'trials', 'commitment', 'independence'):
            tools = {'propose': protocols.review_proposal, 'trials': protocols.directory,
                     'commitment': protocols.commitment, 'independence': protocols.seat_review_conflict}
            return tools[action](store, line, *args)
        if action in ('check-order', 'notice-history', 'authorities', 'pending'):
            tools = {'check-order': notices.check_external, 'notice-history': notices.adoption_history,
                     'authorities': notices.authorities, 'pending': notices.outstanding}
            return tools[action](store, line, *args)
        if action == 'event':
            return store.event_at(line, *args)
        if action == 'page-check':
            return store.verify_range(line, *args)
        if action == 'audit':
            return store.verify_journal(line)
        if action == 'compare-orders':
            return notices.compare(store, line, *args)
        if action == 'events':
            return store.timeline(line, *args)
        if action == 'inventory':
            return store.inventory(line)
        if action == 'job':
            return delivery.status(delivery.take(store, line, *args))
        if action == 'jobs':
            return delivery.list_jobs(store, line, *args)
        layout = topology.current(store, line)
        if action == 'adopt':
            order = notices.lookup(store, line, args[0])
            override = args[1] if len(args) > 1 else None
            if override is not None and order['kind'] != 'practice':
                raise Violation('only a practice order accepts a placement override')
            chosen = override if override is not None else self.default_policy(order)
            return topology.adopt(store, spec, order, chosen)
        if action == 'orders':
            return notices.catalog(store, line, layout['order'], *args)
        if action == 'receipt':
            return notices.receipt(store, line, *args, layout)
        if action == 'rack':
            return topology.show(layout)
        if action == 'layouts':
            return topology.history(store, line, *args)
        if action in ('layout', 'same-rack', 'adoption', 'verify-layout'):
            tools = {'layout': topology.station_report, 'same-rack': topology.compare_generations,
                     'adoption': topology.after_order, 'verify-layout': topology.check_manifest}
            return tools[action](store, line, *args)
        if action == 'verify-delivery':
            return delivery.verify_delivery(store, line, *args)
        if action == 'delivery-check':
            return delivery.inspect_execution(store, line, layout, *args)
        if action == 'lane':
            return delivery.describe_lane(store, line, layout, *args)
        if action == 'seat-changes':
            return topology.lane_transition(store, line, *args)
        if action == 'seats':
            return topology.locate(layout, *args)
        if action == 'infer':
            started = delivery.start(store, line, layout, *args)
            delivery.compute(store, line, layout, started['job'])
            return delivery.collect(store, line, layout, started['job'])
        drivers = {'start': delivery.start, 'compute': delivery.compute, 'collect': delivery.collect}
        return drivers[action](store, line, layout, *args)

    def evidence(self, action, line, profile, *args):
        store = self.store
        if action == 'profile':
            return protocols.describe_profile(profile)
        if action == 'submit':
            return ballots.record(store, line, profile, *args)
        if action == 'submit-preview':
            return ballots.dry_run(store, line, profile, *args)
        if action == 'source':
            return ballots.source_trace(store, line, profile, *args)
        if action == 'review':
            return ballots.review_at(store, line, profile, *args)
        observations = ballots.view(store, line, profile)
        if action == 'hold':
            return notices.issue_risk(store, line, args[0], streak.require_hold(profile, observations))
        readers = {'reviews': ballots.page, 'gaps': ballots.receipt_summary, 'report': streak.qualification,
                   'path': streak.path, 'frontier': streak.frontier, 'trace': streak.trace,
                   'verify-witness': streak.verify_witness, 'snippet': streak.snippet,
                   'reviewer': ballots.by_reviewer, 'movement': streak.checkpoint_compare}
        return readers[action](profile, observations, *args)
