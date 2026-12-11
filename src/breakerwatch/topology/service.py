"""Atomic placement and readback of rack generations."""
from ..contracts import Violation, bounded, name
from .capacity import build, eligible, paths, seat_count


def initialize(store, line):
    initial = build(line, 0, 'normal')
    store.append(line['line'], 'rack', 'active', initial)
    store.append(line['line'], 'rack', 'gen-0000000000', initial)
    return initial


def current(store, line):
    return store.require(line, 'rack', 'active')


def adopt(store, line, order, policy):
    ident = line['line']
    current_layout = current(store, ident)
    previous = store.read(ident, 'rack', 'for-' + order['order'])
    if previous is not None:
        if (previous['policy'], previous['certificate']) != (policy, order['certificate']):
            raise Violation('order is already bound to another placement')
        return {'created': False, 'installed': previous, 'active_generation': current_layout['generation']}
    generation = current_layout['generation'] + 1
    selected = build(line, generation, policy, order)
    store.append(ident, 'rack', 'for-' + order['order'], selected)
    store.append(ident, 'rack', f'gen-{generation:010}', selected)
    store.replace(ident, 'rack', 'active', selected)
    store.event(ident, 'rack-adopted', {'generation': generation, 'order': order['order'], 'layout': selected['layout']})
    return {'created': True, 'installed': selected, 'active_generation': generation}


def show(layout):
    return {**layout, 'seat_counts': seat_count(layout), 'paths': paths(layout)}


def history(store, line, start=0, limit=20):
    bounded(start, 'starting generation', 0, 10**9)
    bounded(limit, 'generation page limit', 1, 100)
    current_number = current(store, line)['generation']
    stop = min(current_number + 1, start + limit)
    return {'line': line, 'active_generation': current_number, 'next': stop if stop <= current_number else None,
            'generations': [show(store.require(line, 'rack', f'gen-{gen:010}')) for gen in range(start, stop)]}


def locate(layout, role):
    name(role, 'model role')
    result = [seat['seat'] for seat in layout['seats'] if seat['role'] == role]
    return {'role': role, 'seats': result, 'layout': layout['layout'], 'generation': layout['generation']}


def generation_at(store, line, generation):
    from .capacity import verify

    index = bounded(generation, 'generation', 0, 10**9)
    item = store.require(line, 'rack', f'gen-{index:010}')
    return verify(item)


def compare_generations(store, line, left, right):
    from .capacity import difference

    source = generation_at(store, line, left)
    target = generation_at(store, line, right)
    return {'line': line, 'from_generation': source['generation'], 'to_generation': target['generation'],
            'same_certificate': source['certificate'] == target['certificate'], **difference(source, target)}


def station_report(store, line, generation):
    trace = generation_at(store, line, generation)
    newest = current(store, line)
    check = trace['layout'] == newest['layout']
    return {**show(trace), 'active': check, 'next_generation': trace['generation'] + 1 if not check else None,
            'initial_placement': trace['generation'] == 0}


def after_order(store, line, order):
    name(order, 'order')
    selected = store.require(line, 'rack', 'for-' + order)
    record = generation_at(store, line, selected['generation'])
    if selected != record:
        raise Violation('order points to an inconsistent rack generation')
    return {'order': order, **station_report(store, line, selected['generation'])}


def check_manifest(store, line, raw):
    from ..contracts import checked_digest, fields

    fields(raw, 'generation layout')
    sought = raw['generation']
    claimed = checked_digest(raw['layout'], 'manifest layout')
    stored = generation_at(store, line, sought)
    active = current(store, line)
    return {'generation': sought, 'matches': stored['layout'] == claimed, 'layout': stored['layout'],
            'currently_active': active['generation'] == sought,
            'active_layout': active['layout']}


def lane_transition(store, line, role):
    active = current(store, line)
    current_seats = locate(active, role)['seats']
    if active['generation'] == 0:
        return {'generation': 0, 'role': role, 'previous': [], 'current': current_seats,
                'retained': [], 'removed': [], 'added': current_seats}
    previous = generation_at(store, line, active['generation'] - 1)
    before = locate(previous, role)['seats']
    return {'generation': active['generation'], 'role': role, 'previous': before,
            'current': current_seats, 'retained': sorted(set(before).intersection(current_seats)),
            'removed': sorted(set(before).difference(current_seats)),
            'added': sorted(set(current_seats).difference(before))}
