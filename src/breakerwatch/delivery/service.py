"""Start, execute and collect an actual model result under a rack layout."""
from ..contracts import Violation, bounded, name
from ..topology.service import eligible
from .inference import execution, request, signed_delivery, verify_execution


def start(store, line, layout, raw):
    work = request(raw)
    key = work['job']
    previous = store.read(line, 'jobs', key)
    if previous is not None:
        if previous['work'] != work:
            raise Violation('job id already describes another request')
        return {'created': False, **status(previous)}
    roles = eligible(layout, work['lane'])
    job = {'work': work, 'generation': layout['generation'], 'layout': layout['layout'], 'roles': list(roles),
           'state': 'queued', 'run': None, 'delivery': None, 'withdrawal': None}
    store.append(line, 'jobs', key, job)
    store.event(line, 'job-started', {'job': key, 'generation': layout['generation'], 'lane': work['lane']})
    return {'created': True, **status(job)}


def take(store, line, key):
    return store.require(line, 'jobs', name(key, 'job'))


def compute(store, line, layout, key):
    job = take(store, line, key)
    if job['state'] != 'queued':
        return {'computed': False, **status(job)}
    if job['layout'] != layout['layout']:
        raise Violation('job is no longer on the active rack')
    roles = eligible(layout, job['work']['lane'])
    receipt = execution(layout, roles, job['work'])
    job.update(state='ready', run=receipt)
    store.replace(line, 'jobs', key, job)
    store.event(line, 'job-ready', {'job': key, 'execution': receipt['execution']})
    return {'computed': True, **status(job)}


def delivery_allowed(job, layout, store, line):
    allowed, _, _ = collection_decision(store, line, job, layout)
    return allowed


def collection_decision(store, line, job, layout):
    """Independently decide whether a staged execution may make its first handoff.

    The reader never trusts the risk branch: eligibility is reconstructed
    from the immutable rack generations and the execution receipt. Two
    conditions must hold:

    * the seat bindings (seat identity, role and model revision) used by
      the original execution are preserved in every rack generation that
      followed it -- a real rearrangement (for example freeing the candidate
      seat to run a reference live job) interrupts a waiting paired piece
      forever, even if the final layout is restored identically;
    * the active layout still routes the job's lane to the same model
      roles that produced the receipt. A stopped candidate cannot deliver a
      live answer merely because its seat was later restored for inspection.

    Returns ``(allowed, reason, evidence)``; ``reason`` is ``None`` when the
    result is qualified to leave the rack.
    """
    run = job.get('run') or {}
    run_generation = run.get('generation', job.get('generation'))
    produced = [{'seat': item['seat'], 'role': item['role'], 'revision': item['revision']}
               for item in run.get('outputs', [])]
    required = {item['seat']: {'role': item['role'], 'revision': item['revision']} for item in produced}

    for generation in range(run_generation + 1, layout['generation'] + 1):
        later = store.require(line, 'rack', f'gen-{generation:010}')
        seats = {seat['seat']: seat for seat in later['seats']}
        for seat_id, expected in required.items():
            actual_seat = seats.get(seat_id)
            actual = None if actual_seat is None else {
                'role': actual_seat['role'], 'revision': actual_seat['revision']}
            if actual != expected:
                return False, 'seat-arrangement-interrupted', {
                    'interrupted_generation': generation,
                    'interrupting_order': later.get('order'),
                    'seat': seat_id, 'expected': expected, 'actual': actual,
                    'staged_generation': run_generation, 'active_generation': layout['generation']}

    try:
        routed = list(eligible(layout, job['work']['lane']))
    except Violation as exc:
        return False, 'lane-no-longer-routable', {
            'lane': job['work']['lane'], 'detail': str(exc),
            'active_policy': layout['policy'], 'active_generation': layout['generation'],
            'produced_roles': [item['role'] for item in produced]}
    if routed != [item['role'] for item in produced]:
        return False, 'routing-role-change', {
            'lane': job['work']['lane'], 'produced_roles': [item['role'] for item in produced],
            'active_roles': routed, 'active_policy': layout['policy'],
            'active_generation': layout['generation']}
    return True, None, {'active_generation': layout['generation'],
                        'routed_roles': routed, 'seats': produced}


def collect(store, line, layout, key):
    job = take(store, line, key)
    if job['state'] in ('delivered', 'withdrawn'):
        return {'created': False, **status(job)}
    if job['state'] != 'ready':
        raise Violation('job is not ready for collection')
    if not verify_execution(job['work'], job['run']):
        raise Violation('execution is not bound to this request')
    allowed, reason, gate_evidence = collection_decision(store, line, job, layout)
    if allowed:
        item = signed_delivery(job['work'], job['run'])
        job.update(state='delivered', delivery=item)
        detail = {'job': key, 'delivery': item['delivery']}
    else:
        detail = {'job': key, 'reason': reason,
                  'lost_generation': job['generation'],
                  'active_generation': layout['generation'], **gate_evidence}
        job.update(state='withdrawn', withdrawal=detail)
    store.replace(line, 'jobs', key, job)
    store.event(line, f"job-{job['state']}", detail)
    return {'created': True, **status(job)}


def status(job):
    return {'job': job['work']['job'], 'lane': job['work']['lane'], 'state': job['state'],
            'generation': job['generation'], 'layout': job['layout'], 'roles': job['roles'],
            'execution': job['run']['execution'] if job['run'] is not None else None,
            'delivery': job['delivery'], 'withdrawal': job['withdrawal']}


def list_jobs(store, line, after='', limit=20):
    if after:
        name(after, 'job cursor')
    bounded(limit, 'job count', 1, 100)
    rows = store.items(line, 'jobs', after, limit + 1)
    page = [status(job) for job in rows[:limit]]
    return {'jobs': page, 'next': page[-1]['job'] if len(rows) > limit else None}


def inspect_execution(store, line, layout, key):
    from .inference import response_check

    job = take(store, line, key)
    summary = status(job)
    stored = job['run']
    present = stored is not None
    checked = verify_execution(job['work'], stored) if present else None
    receipt = response_check(job['work'], stored, job['delivery'])
    return {**summary, 'bound_to_active_rack': job['layout'] == layout['layout'],
            'has_execution': present, 'execution_matches_request': checked, 'delivery_status': receipt}


def describe_lane(store, line, layout, lane):
    if lane not in ('live', 'probe'):
        raise Violation('lane must be live or probe')
    from collections import Counter

    jobs = [job for job in store.items(line, 'jobs', limit=10**9) if job['work']['lane'] == lane]
    current = [job for job in jobs if job['generation'] == layout['generation']]
    total = Counter(job['state'] for job in jobs)
    active = Counter(job['state'] for job in current)
    return {'line': line, 'lane': lane, 'active_generation': layout['generation'],
            'total_states': dict(sorted(total.items())), 'active_states': dict(sorted(active.items())),
            'older_jobs': len(jobs) - len(current)}


def verify_delivery(store, line, key, raw):
    from ..contracts import checked_digest, fields

    fields(raw, 'delivery')
    item = take(store, line, key)
    claimed = checked_digest(raw['delivery'], 'delivery fingerprint')
    if item['delivery'] is None:
        return {'job': key, 'present': False, 'matches': False, 'state': item['state']}
    receipt = item['delivery']
    expect = signed_delivery(item['work'], item['run'])
    return {'job': key, 'present': True, 'matches': receipt == expect and receipt['delivery'] == claimed,
            'state': item['state'], 'generation': receipt['generation']}
