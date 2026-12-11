"""Immutable risk orders and independently authorized practice orders."""
from ..contracts import Violation, checked_digest, digest, fields, name, text


def model_order(line, notice, source):
    name(notice, 'order')
    record = {'line': line, 'order': notice, 'kind': 'risk', 'source': source}
    return {'certificate': digest('seat-hold', record), **record}


def practice_order(line, raw):
    fields(raw, 'order operator reason')
    record = {'line': line, 'order': name(raw['order'], 'order'), 'kind': 'practice',
              'source': {'operator': name(raw['operator'], 'operator'),
                         'reason': text(raw['reason'], 'reason', 240)}}
    return {'certificate': digest('seat-hold', record), **record}


def verify(order, line):
    fields(order, 'certificate line order kind source')
    checked_digest(order['certificate'], 'order certificate')
    if order['line'] != line:
        raise Violation('order belongs to another inference line')
    body = {key: value for key, value in order.items() if key != 'certificate'}
    if digest('seat-hold', body) != order['certificate']:
        raise Violation('order identity changed')
    name(order['order'], 'order')
    validate_source(order['kind'], order['source'])
    return body


def describe_source(order):
    source = order['source']
    if order['kind'] == 'practice':
        return {'operator': source['operator'], 'reason': source['reason'], 'supports_activation': True}
    checked_digest(source['profile'], 'review profile')
    checked_digest(source['witness'], 'crossing witness')
    return {'trial': source['trial'], 'review_position': source['trigger'], 'witness': source['witness'],
            'supports_activation': True}


def validate_source(kind, source):
    from ..contracts import bounded

    if kind == 'practice':
        fields(source, 'operator reason')
        name(source['operator'], 'operator')
        text(source['reason'], 'reason', 240)
    elif kind == 'risk':
        fields(source, 'trial profile witness trigger')
        name(source['trial'], 'trial')
        checked_digest(source['profile'], 'review profile')
        checked_digest(source['witness'], 'risk witness')
        bounded(source['trigger'], 'first crossing', 1, 256)
    else:
        raise Violation('unknown notice authority')
    return source


def inspection(order, external):
    comparisons = {}
    for label in ('line', 'order', 'kind', 'source', 'certificate'):
        comparisons[label] = order[label] == external[label]
    if all(comparisons.values()):
        disposition = 'exact-local-order'
    elif comparisons['line'] and comparisons['order']:
        disposition = 'conflicting-order'
    else:
        disposition = 'different-order'
    return {'disposition': disposition, 'matches': comparisons}
