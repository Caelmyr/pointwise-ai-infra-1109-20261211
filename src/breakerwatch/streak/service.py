"""Risk reports on contiguous, frozen review evidence."""
from itertools import chain

from ..ballots.service import contiguous
from ..contracts import Violation, bounded, digest
from .ledger import count_summary, evidence_for, scan, threshold_margin, units


def first_crossing(points, threshold):
    """The first checkpoint whose exact risk units reach the boundary.

    Crossing is an immutable historical fact: later passes may move the
    current reading back below the boundary, but they never move this
    position or its witness identity.
    """
    return next((point for point in points if point.exponent >= threshold), None)


def trigger(points, threshold):
    # Retained as the semantic entry point used by older callers.
    return first_crossing(points, threshold)


def qualification(profile, observations):
    rows = contiguous(observations)
    points = list(scan(rows))
    last = points[-1] if points else None
    peak = max(chain((0,), (item.exponent for item in points)))
    crossing = first_crossing(points, profile.hold_power)
    recovered = crossing is not None and (last is None or last.exponent < profile.hold_power)
    result = {'trial': profile.trial, 'profile': profile.key, 'evidence': evidence_for(profile, rows),
              'trigger': crossing.sequence if crossing else None,
              'witness': crossing.wire() if crossing else None,
              'crossed': crossing is not None,
              'crossing_recovered': recovered,
              'peak_units': units(peak), 'status': 'hold' if crossing else ('observing' if rows else 'no-evidence'),
              **count_summary(last, rows), **threshold_margin(profile, last)}
    if crossing:
        marker = {'profile': profile.key, 'through': crossing.sequence,
                  'ballots': [row.id for row in rows[:crossing.sequence]]}
        result['witness_id'] = digest('risk-crossing', marker)
        result['crossing_marker'] = marker
    else:
        result['witness_id'] = None
        result['crossing_marker'] = None
    return result


def path(profile, observations, after=0, limit=32):
    bounded(after, 'sequence cursor', 0, 256)
    bounded(limit, 'path page size', 1, 100)
    rows = contiguous(observations)
    points = [point for point in scan(rows) if point.sequence > after]
    return {'trial': profile.trial, 'revealed_through': len(rows), 'points': [item.wire() for item in points[:limit]],
            'next': points[limit-1].sequence if len(points) > limit else None}


def require_hold(profile, observations):
    result = qualification(profile, observations)
    if result['trigger'] is None:
        raise Violation('no qualified risk hold')
    return {'trial': profile.trial, 'profile': profile.key, 'witness': result['witness_id'],
            'trigger': result['trigger']}


def review_change(left, right):
    totals = ('failures', 'passes', 'reviewed', 'terminal_units')
    return {'left': left['trial'], 'right': right['trial'],
            'same_totals': all(left[field] == right[field] for field in totals),
            'same_peak': left['peak_units'] == right['peak_units'],
            'same_outcome': left['status'] == right['status'],
            'trigger_positions': [left['trigger'], right['trigger']],
            'digests': [left['evidence'], right['evidence']]}


def frontier(profile, observations):
    prefix = contiguous(observations)
    points = list(scan(prefix))
    margins = threshold_margin(profile, points[-1] if points else None)
    remaining = profile.quota - len(prefix)
    return {'trial': profile.trial, 'positions_remaining': remaining,
            'bound_reachable': margins['net_fails_to_threshold'] <= remaining,
            'remaining_at_terminal': margins['net_fails_to_threshold'],
            'next_required': len(prefix) + 1 if remaining else None}


def trace(profile, observations):
    from .ledger import behavior, drawdowns

    rows = contiguous(observations)
    points = list(scan(rows))
    return {'trial': profile.trial, 'prefix_digest': evidence_for(profile, rows),
            **behavior(points, profile.hold_power), 'drawdown': drawdowns(points)}


def verify_witness(profile, observations, raw):
    from ..contracts import checked_digest, fields

    fields(raw, 'witness trigger')
    index = bounded(raw['trigger'], 'crossing position', 1, profile.quota)
    provided = checked_digest(raw['witness'], 'crossing witness')
    current = qualification(profile, observations)
    if current['trigger'] != index:
        return {'valid': False, 'reason': 'wrong crossing position', 'actual': current['trigger']}
    return {'valid': current['witness_id'] == provided, 'reason': 'digest comparison',
            'actual': current['trigger'], 'witness': current['witness_id']}


def snippet(profile, observations, first, last):
    bounded(first, 'first position', 1, profile.quota)
    bounded(last, 'last position', first, profile.quota)
    points = list(scan(contiguous(observations)))
    span = points[first - 1:last]
    return {'trial': profile.trial, 'within_reveal': len(points) >= last,
            'from_units': units(points[first-2].exponent) if 1 < first <= len(points) + 1 else '1/1',
            'to_units': units(span[-1].exponent) if span else None,
            'positions': [point.wire() for point in span]}


def checkpoint_compare(profile, observations, first, second):
    earlier = snippet(profile, observations, first, first)
    later = snippet(profile, observations, second, second)
    if second < first:
        raise Violation('second checkpoint precedes the first')
    known = earlier['within_reveal'] and later['within_reveal']
    outcomes = later['positions'][0] if known else None
    before = earlier['positions'][0] if known else None
    movement = {'fails': outcomes['fails'] - before['fails'], 'passes': outcomes['passes'] - before['passes']} if known else None
    return {'trial': profile.trial, 'from_units': earlier['to_units'], 'to_units': later['to_units'],
            'comparable': known, 'new_reviews': movement}
