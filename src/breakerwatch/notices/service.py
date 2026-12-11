"""Issue and reconcile durable notices before rack actuation."""
from ..contracts import Violation, bounded, name
from ..protocols.service import authorize
from .identity import describe_source, model_order, practice_order, verify


def put(store, line, order):
    item = order['order']
    created = store.append(line, 'orders', item, order)
    if created:
        store.event(line, 'order-issued', {'order': item, 'certificate': order['certificate']})
    return {'order': order, 'created': created}


def issue_risk(store, line, notice, source):
    return put(store, line, model_order(line, notice, source))


def issue_practice(store, line, raw):
    order = practice_order(line, raw)
    authorize(store, line, order['source']['operator'])
    return put(store, line, order)


def lookup(store, line, ref):
    item = store.require(line, 'orders', name(ref, 'order'))
    verify(item, line)
    return item


def catalog(store, line, active, after='', limit=20):
    if after:
        name(after, 'after order')
    bounded(limit, 'order limit', 1, 100)
    candidates = store.items(line, 'orders', after, limit + 1)
    page = candidates[:limit]
    return {'line': line, 'active_order': active,
            'orders': [{**order, 'currently_applied': order['order'] == active}
                       for order in page if verify(order, line)],
            'next': page[-1]['order'] if len(candidates) > limit else None}


def receipt(store, line, ref, installed):
    order = lookup(store, line, ref)
    current = installed.get('order')
    previous = store.read(line, 'rack', 'for-' + ref)
    if previous and previous['certificate'] != order['certificate']:
        raise Violation('notice adoption references another order revision')
    return {'record': order, 'authority': describe_source(order),
            'applied': previous is not None, 'active': ref == current,
            'generation': previous['generation'] if previous is not None else None}


def compare(store, line, left, right):
    a, b = lookup(store, line, left), lookup(store, line, right)
    return {'left': a['certificate'], 'right': b['certificate'],
            'same_order': a['order'] == b['order'], 'same_authority': a['kind'] == b['kind'],
            'same_source': a['source'] == b['source'],
            'left_authority': describe_source(a), 'right_authority': describe_source(b)}


def check_external(store, line, raw):
    from .identity import inspection

    verified = verify(raw, line)
    prior = store.read(line, 'orders', raw['order'])
    if prior is None:
        return {'order': raw['order'], 'certificate': raw['certificate'], 'known': False,
                'disposition': 'not-issued-here', 'applied': False}
    compare = inspection(prior, raw)
    applied = store.read(line, 'rack', 'for-' + raw['order'])
    matched = compare['disposition'] == 'exact-local-order'
    return {'order': raw['order'], 'certificate': raw['certificate'], **compare,
            'known': matched, 'applied': matched and bool(applied), 'kind': verified['kind']}


def adoption_history(store, line, ref):
    selected = lookup(store, line, ref)
    hits = []
    start = 0
    while True:
        page = store.timeline(line, start, 100)
        for event in page['events']:
            detail = event['detail']
            if detail.get('order') == ref:
                hits.append(event)
        if not page['next']:
            break
        start = page['next']
    initial = next((event for event in hits if event['kind'] == 'order-issued'), None)
    activation = next((event for event in hits if event['kind'] == 'rack-adopted'), None)
    return {'order': ref, 'certificate': selected['certificate'], 'issue_event': initial,
            'adoption_event': activation, 'linked': bool(initial and activation and
                                                       initial['position'] < activation['position'])}


def authorities(store, line):
    from collections import Counter

    orders = store.items(line, 'orders', limit=10**9)
    coded = Counter(order['kind'] for order in orders)
    adopted = [order for order in orders if store.read(line, 'rack', 'for-' + order['order']) is not None]
    adopted_counts = Counter(item['kind'] for item in adopted)
    return {'line': line, 'authorities': {kind: {'issued': coded[kind], 'adopted': adopted_counts[kind]}
                                          for kind in ('risk', 'practice')}}


def outstanding(store, line):
    orders = store.items(line, 'orders', limit=10**9)
    available = []
    for entry in orders:
        verify(entry, line)
        if store.read(line, 'rack', 'for-' + entry['order']) is None:
            available.append({'order': entry['order'], 'certificate': entry['certificate'], 'kind': entry['kind']})
    return {'line': line, 'pending': available, 'count': len(available)}
