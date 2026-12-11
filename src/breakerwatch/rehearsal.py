"""Fast offline rehearsal and review-fold diagnostics."""
from math import ceil
from random import Random
from time import perf_counter
import tracemalloc

from .ballots.service import read
from .contracts import bounded, digest
from .protocols.service import read_profile
from .streak.service import qualification

LINE = {'line': 'wing', 'operator': 'lead', 'reference': 'stable-a', 'candidate': 'trial-b'}
PROFILE = {'trial': 'evening', 'hold_power': 2, 'quota': 4, 'auditors': ['desk-a', 'desk-b']}


def fixture(values):
    return [{'sequence': i, 'reviewer': 'desk-a' if i % 2 else 'desk-b', 'outcome': outcome,
             'source': digest('synthetic-review-source', i)} for i, outcome in enumerate(values, 1)]


def demo(desk):
    desk.run('register', LINE)
    name = LINE['line']
    desk.run('open', name, PROFILE)
    desk.run('submit', name, 'evening', {'reviews': fixture(['pass', 'fail', 'pass', 'pass'])})
    report = desk.run('report', name, 'evening')
    work = {'job': 'warmup', 'lane': 'live', 'text': 'watch cool quiet'}
    did = desk.run('infer', name, work)
    return {'report': report, 'inference': did, 'rack': desk.run('rack', name)}


def bench(n, runs):
    bounded(n, 'batch count', 1, 256)
    bounded(runs, 'runs', 1, 100)
    profile = read_profile({**PROFILE, 'quota': n})
    observations = [read(raw, profile) for raw in fixture('pass' if i % 2 else 'fail' for i in range(n))]
    elapsed = []
    tracemalloc.start()
    try:
        for _ in range(runs):
            now = perf_counter()
            result = qualification(profile, observations)
            elapsed.append(perf_counter() - now)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    total = sum(elapsed)
    return {'reviews': n, 'runs': runs, 'seconds': total, 'reviews_per_second': n * runs / total,
            'p95_ms': sorted(elapsed)[ceil(.95 * runs)-1] * 1000, 'peak_bytes': peak,
            'reviewed': result['reviewed']}


def fuzz(seed, cases):
    bounded(cases, 'cases', 1, 500)
    rng = Random(seed)
    for _ in range(cases):
        size = rng.randrange(2, 32)
        profile = read_profile({**PROFILE, 'quota': size})
        data = [read(record, profile) for record in fixture(rng.choice(('pass', 'fail')) for _ in range(size))]
        all_at_once = qualification(profile, data)
        rng.shuffle(data)
        batched = {}
        for end in range(0, size, 3):
            for ballot in data[end:end+3]:
                batched[ballot.sequence] = ballot
        reordered = qualification(profile, [batched[serial] for serial in sorted(batched)])
        if all_at_once != reordered:
            raise AssertionError('transport reordering changed the full reveal')
    return {'cases': cases, 'seed': seed, 'consistent': cases}
