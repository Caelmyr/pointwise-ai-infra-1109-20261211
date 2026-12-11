"""Physical two-seat inference layouts and their eligible execution paths."""
from collections import Counter

from ..contracts import Violation, digest

POLICIES = ('fallback', 'inspection')
INITIAL = ('reference', 'candidate')


def choices(policy):
    if policy == 'fallback':
        return ('reference', 'reference')
    if policy == 'inspection':
        return INITIAL
    raise Violation('policy must be fallback or inspection')


def build(line, generation, policy, order=None):
    model_roles = INITIAL if policy == 'normal' else choices(policy)
    seats = [{'seat': f'compute-{i}', 'role': role, 'revision': line[role]}
             for i, role in enumerate(model_roles, 1)]
    core = {'line': line['line'], 'generation': generation, 'policy': policy, 'seats': seats,
            'order': order['order'] if order else None, 'certificate': order['certificate'] if order else None}
    return {**core, 'layout': digest('physical-inference-layout', core)}


def eligible(layout, lane):
    roles = Counter(seat['role'] for seat in layout['seats'])
    if lane == 'live':
        if layout['policy'] == 'normal' and roles['candidate'] == 1:
            return ('candidate',)
        if roles['reference'] == 2:
            return ('reference',)
        raise Violation('live reference service requires two reference seats')
    if lane == 'probe':
        if roles['reference'] == roles['candidate'] == 1:
            return ('reference', 'candidate')
        raise Violation('paired inspection requires one reference and one candidate seat')
    raise Violation('lane must be live or probe')


def seat_count(layout):
    counts = Counter(item['role'] for item in layout['seats'])
    return {role: counts[role] for role in INITIAL}


def paths(layout):
    result = {}
    for lane in ('live', 'probe'):
        try:
            result[lane] = {'eligible': True, 'models': list(eligible(layout, lane)), 'reason': None}
        except Violation as exc:
            result[lane] = {'eligible': False, 'models': [], 'reason': str(exc)}
    return result


def difference(prior, active):
    previous = {seat['seat']: seat['revision'] for seat in prior['seats']}
    roles = {seat['seat']: seat['role'] for seat in prior['seats']}
    switched = []
    unchanged = []
    for seat in active['seats']:
        position = seat['seat']
        if roles.get(position) != seat['role'] or previous.get(position) != seat['revision']:
            switched.append({'seat': position, 'before': previous.get(position), 'after': seat['revision']})
        else:
            unchanged.append(position)
    from_paths, to_paths = paths(prior), paths(active)
    changes = {}
    for lane in to_paths:
        changes[lane] = {'from': from_paths[lane]['models'], 'to': to_paths[lane]['models'],
                         'kept': from_paths[lane]['models'] == to_paths[lane]['models']}
    return {'changed': switched, 'unchanged': unchanged, 'routing_changes': changes}


def verify(layout):
    core = {field: value for field, value in layout.items() if field != 'layout'}
    if digest('physical-inference-layout', core) != layout['layout']:
        raise Violation('rack layout fingerprint mismatch')
    seats = layout['seats']
    if [position['seat'] for position in seats] != ['compute-1', 'compute-2']:
        raise Violation('rack does not contain the two expected seat identities')
    expected = INITIAL if layout['policy'] == 'normal' else choices(layout['policy'])
    if tuple(position['role'] for position in seats) != expected:
        raise Violation('seat count or arrangement disagrees with the policy')
    return layout
