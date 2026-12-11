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
    return job['run']['generation'] == job['generation']


def collect(store, line, layout, key):
    job = take(store, line, key)
    if job['state'] in ('delivered', 'withdrawn'):
        return {'created': False, **status(job)}
    if job['state'] != 'ready':
        raise Violation('job is not ready for collection')
    if not verify_execution(job['work'], job['run']):
        raise Violation('execution is not bound to this request')
    if delivery_allowed(job, layout, store, line):
        item = signed_delivery(job['work'], job['run'])
        job.update(state='delivered', delivery=item)
        detail = {'job': key, 'delivery': item['delivery']}
    else:
        detail = {'job': key, 'lost_generation': job['generation'], 'active_generation': layout['generation']}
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
