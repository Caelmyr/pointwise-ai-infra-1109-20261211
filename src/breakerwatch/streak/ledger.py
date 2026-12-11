"""Exact display of a binary risk account and its history."""
from dataclasses import dataclass

from ..contracts import digest


@dataclass(frozen=True)
class Checkpoint:
    sequence: int
    fails: int
    passes: int
    exponent: int
    ballot: str

    def wire(self):
        return {'sequence': self.sequence, 'fails': self.fails, 'passes': self.passes,
                'units': units(self.exponent), 'ballot': self.ballot}


def units(power):
    if power >= 0:
        return f'{1 << power}/1'
    return f'1/{1 << -power}'


def scan(rows):
    failures, successes = 0, 0
    for row in rows:
        failures += row.outcome == 'fail'
        successes += row.outcome == 'pass'
        yield Checkpoint(row.sequence, failures, successes, failures - successes, row.id)


def evidence_for(profile, rows):
    material = {'profile': profile.key, 'revealed': [row.id for row in rows]}
    return digest('revealed-risk-evidence', material)


def threshold_margin(profile, checkpoint):
    exponent = checkpoint.exponent if checkpoint else 0
    deficit = profile.hold_power - exponent
    return {'terminal_units': units(exponent), 'threshold_units': units(profile.hold_power),
            'terminal_below_trigger': deficit > 0, 'net_fails_to_threshold': max(0, deficit)}


def count_summary(point, rows):
    return {'failures': point.fails if point else 0, 'passes': point.passes if point else 0,
            'reviewed': len(rows)}


def behavior(points, threshold):
    visits = [point.sequence for point in points if point.exponent >= threshold]
    runs = []
    start = None
    for point in points:
        above = point.exponent >= threshold
        if above and start is None:
            start = point.sequence
        if not above and start is not None:
            runs.append({'begin': start, 'end': point.sequence})
            start = None
    if start is not None:
        runs.append({'begin': start, 'end': None})
    return {'visits_at_limit': visits, 'above_intervals': runs, 'records': len(points)}


def drawdowns(points):
    crest = 0
    magnitude = 0
    observed_at = None
    for point in points:
        crest = max(crest, point.exponent)
        setback = crest - point.exponent
        if setback > magnitude:
            magnitude = setback
            observed_at = point.sequence
    return {'factor': units(magnitude), 'position': observed_at}
