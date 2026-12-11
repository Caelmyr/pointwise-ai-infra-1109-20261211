"""Open and inspect immutable supervision protocols."""
from ..contracts import Violation, fields, name
from .rules import inspect_change, read_profile, reviewer_permissions


def register_line(store, raw):
    fields(raw, 'line operator reference candidate')
    line = name(raw['line'], 'line')
    operator = name(raw['operator'], 'operator')
    reference = name(raw['reference'], 'reference revision')
    candidate = name(raw['candidate'], 'candidate revision')
    if reference == candidate or operator in (reference, candidate):
        raise Violation('operator and model revisions need distinct names')
    record = {'line': line, 'operator': operator, 'reference': reference, 'candidate': candidate}
    created = store.append(line, 'line', line, record)
    if created:
        store.event(line, 'registered', {'operator': operator})
    return {'created': created, **record}


def line_contract(store, line):
    name(line, 'line')
    return store.require(line, 'line', line)


def describe_line(store, line):
    raw = line_contract(store, line)
    profiles = store.items(line, 'profile')
    return {**raw, 'profile_count': len(profiles), 'trials': [item['trial'] for item in profiles],
            'registry': store.inventory(line)}


def authorize(store, line, operator):
    spec = line_contract(store, line)
    if name(operator, 'operator') != spec['operator']:
        raise Violation('operator does not manage this line')
    return spec


def create_profile(store, line, raw):
    spec = line_contract(store, line)
    profile = read_profile(raw)
    local = {spec['operator'], spec['reference'], spec['candidate']}
    if local.intersection(profile.auditors):
        raise Violation('profile reviewers must be independent of the model team')
    limit = store.inventory(line)['counts']['profile']
    if limit >= 64 and store.read(line, 'profile', profile.trial) is None:
        raise Violation('line profile capacity reached')
    created = store.append(line, 'profile', profile.trial, profile.wire())
    if created:
        store.event(line, 'profile-opened', {'trial': profile.trial, 'profile': profile.key})
    return {'created': created, **describe_profile(profile)}


def profile_at(store, line, trial):
    line_contract(store, line)
    return read_profile(store.require(line, 'profile', name(trial, 'trial')))


def describe_profile(profile):
    return {**profile.wire(), 'profile': profile.key, 'permissions': reviewer_permissions(profile),
            'sequence': {'first': 1, 'last': profile.quota}, 'encoding': 'binary-review-v1'}


def compare_profiles(store, line, left, right):
    source = profile_at(store, line, left)
    target = profile_at(store, line, right)
    return {'left': source.key, 'right': target.key, **inspect_change(source, target)}


def review_proposal(store, line, trial, raw):
    from .rules import proposal, reviewer_diff, scope_identity

    registered = line_contract(store, line)
    plan = profile_at(store, line, trial)
    selected, expected = proposal(raw, plan)
    verdict = reviewer_diff(plan, selected)
    owners = sorted(set(selected).intersection(registered[n] for n in ('operator', 'reference', 'candidate')))
    return {'trial': plan.trial, 'scope': scope_identity(registered, plan), **verdict,
            'model_team': owners, 'accepted': not (verdict['outside_profile'] or owners),
            'positions': {'begin': 1, 'end': expected + 1}, 'unrequested_positions': plan.quota - expected}


def directory(store, line, after='', limit=20):
    from ..contracts import bounded
    from .rules import scope_identity

    registered = line_contract(store, line)
    if after:
        name(after, 'trial cursor')
    bounded(limit, 'profile page count', 1, 64)
    entries = store.items(line, 'profile', after, limit + 1)
    profiles = [read_profile(item) for item in entries[:limit]]
    return {'line': line, 'next': profiles[-1].trial if len(entries) > limit else None,
            'profiles': [{'trial': entry.trial, 'scope': scope_identity(registered, entry),
                          'commitments': entry.quota, 'reviewers': len(entry.auditors),
                          'risk_threshold_power': entry.hold_power} for entry in profiles]}


def commitment(store, line, trial, position):
    from ..contracts import bounded
    from .rules import scope_identity

    registered = line_contract(store, line)
    plan = profile_at(store, line, trial)
    index = bounded(position, 'commitment', 1, plan.quota)
    return {'trial': trial, 'position': index, 'scope': scope_identity(registered, plan),
            'assigned': list(plan.auditors), 'positions_left': plan.quota - index,
            'next_position': index + 1 if index < plan.quota else None}


def seat_review_conflict(store, line, trial):
    plan = profile_at(store, line, trial)
    register = line_contract(store, line)
    seen = [plan.trial for item in store.items(line, 'profile')
            if item['trial'] == trial and read_profile(item).key == plan.key]
    return {'line': line, 'trial': trial, 'versions': [register['reference'], register['candidate']],
            'profile_count': len(seen), 'frozen_reviewers': list(plan.auditors),
            'reviewer_independence': not set(plan.auditors).intersection(register.values())}
