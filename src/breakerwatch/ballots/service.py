"""Atomic receipt of out-of-order reviews and committed sequence views."""
from collections import Counter
from itertools import groupby

from ..contracts import Violation, bounded, digest
from .wire import envelope, read, slot, source_slot


def record(store, line, profile, raw):
    items = envelope(raw, profile)
    trial = profile.trial
    adds, retries = [], []
    for ballot in items:
        target = slot(trial, ballot.sequence)
        source = source_slot(trial, ballot.source)
        collision = store.read(line, 'ballot', source)
        if collision is not None and collision['sequence'] != ballot.sequence:
            raise Violation('source reused at another committed position')
        if store.append(line, 'ballot', target, ballot.wire()):
            store.append(line, 'ballot', source, {'sequence': ballot.sequence})
            adds.append(ballot.sequence)
        else:
            retries.append(ballot.sequence)
    if adds:
        store.event(line, 'reviews-received', {'trial': trial, 'added': sorted(adds)})
    return {'trial': trial, 'added': sorted(adds), 'retries': sorted(retries)}


def view(store, line, profile):
    trial = profile.trial
    result = []
    for index in range(1, profile.quota + 1):
        payload = store.read(line, 'ballot', slot(trial, index))
        if payload is not None:
            result.append(read(payload, profile))
    return result


def contiguous(observations):
    confirmed = []
    for expected, observation in enumerate(observations, 1):
        if expected != observation.sequence:
            break
        confirmed.append(observation)
    return confirmed


def collapse_missing(missing):
    spans = []
    for _, family in groupby(enumerate(missing), key=lambda item: item[1] - item[0]):
        values = [value for _, value in family]
        spans.append([values[0], values[-1] + 1])
    return spans


def receipt_summary(profile, observations):
    roster = Counter(item.reviewer for item in observations)
    occupied = {item.sequence for item in observations}
    prefix = contiguous(observations)
    missing = [index for index in range(1, profile.quota + 1) if index not in occupied]
    return {'trial': profile.trial, 'received': len(observations), 'prefix': len(prefix),
            'waiting_after_gap': len(observations) - len(prefix), 'missing': collapse_missing(missing),
            'reviewers': {name: roster[name] for name in profile.auditors},
            'visible_digest': digest('visible-reviews', [item.id for item in prefix])}


def page(profile, observations, after, amount):
    bounded(after, 'after', 0, 256)
    bounded(amount, 'page size', 1, 100)
    confirmed = len(contiguous(observations))
    candidates = [item for item in observations if item.sequence > after]
    listed = candidates[:amount]
    return {'trial': profile.trial, 'verified_prefix': confirmed,
            'next': listed[-1].sequence if len(candidates) > amount else None,
            'reviews': [{**item.wire(), 'ballot': item.id, 'revealed': item.sequence <= confirmed}
                        for item in listed]}


def review_at(store, line, profile, sequence):
    bounded(sequence, 'sequence', 1, profile.quota)
    payload = store.require(line, 'ballot', slot(profile.trial, sequence))
    row = read(payload, profile)
    linked = store.require(line, 'ballot', source_slot(profile.trial, row.source))
    if linked['sequence'] != sequence:
        raise Violation('observation identity does not match its commitment')
    return {**row.wire(), 'ballot': row.id}


def dry_run(store, line, profile, payload):
    rows = envelope(payload, profile)
    trial = profile.trial
    changes, repeats, rejected = {}, [], []
    sources = {}
    for item in rows:
        position = item.sequence
        recorded = changes.get(position) or store.read(line, 'ballot', slot(trial, position))
        owner = sources.get(item.source) or store.read(line, 'ballot', source_slot(trial, item.source))
        if owner is not None and owner['sequence'] != position:
            rejected.append({'sequence': position, 'reason': 'source-reused'})
        elif recorded is not None:
            if recorded == item.wire():
                repeats.append(position)
            else:
                rejected.append({'sequence': position, 'reason': 'different-review'})
        else:
            changes[position] = item.wire()
            sources[item.source] = {'sequence': position}
    return {'trial': trial, 'would_add': sorted(changes), 'repeats': sorted(repeats),
            'conflicts': rejected, 'committable': not rejected}


def by_reviewer(profile, observations, reviewer):
    if reviewer not in profile.auditors:
        raise Violation('reviewer is not registered on this trial')
    early = len(contiguous(observations))
    parcel = [row for row in observations if row.reviewer == reviewer]
    disclosed = [row for row in parcel if row.sequence <= early]
    return {'reviewer': reviewer, 'trial': profile.trial, 'filed': len(parcel),
            'revealed': len(disclosed), 'positions': [row.sequence for row in parcel],
            'revealed_fails': sum(row.outcome == 'fail' for row in disclosed)}


def source_trace(store, line, profile, value):
    from ..contracts import checked_digest

    digest = checked_digest(value, 'source fingerprint')
    pointer = store.require(line, 'ballot', source_slot(profile.trial, digest))
    row = review_at(store, line, profile, pointer['sequence'])
    if row['source'] != digest:
        raise Violation('reverse source lookup does not match observation')
    return {'trial': profile.trial, 'source': digest, 'review': row}
