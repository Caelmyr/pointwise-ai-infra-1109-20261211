"""Wire format and identities of independent runtime observations."""
from dataclasses import dataclass

from ..contracts import Violation, bounded, checked_digest, digest, fields, name


@dataclass(frozen=True)
class Ballot:
    sequence: int
    reviewer: str
    outcome: str
    source: str

    def wire(self):
        return {'sequence': self.sequence, 'reviewer': self.reviewer, 'outcome': self.outcome,
                'source': self.source}

    @property
    def id(self):
        return digest('quality-ballot', self.wire())


def read(raw, profile):
    fields(raw, 'sequence reviewer outcome source')
    index = bounded(raw['sequence'], 'sequence', 1, profile.quota)
    reviewer = name(raw['reviewer'], 'reviewer')
    if reviewer not in profile.auditors:
        raise Violation('reviewer is outside this frozen profile')
    outcome = raw['outcome']
    if outcome not in ('pass', 'fail'):
        raise Violation('review outcome must be pass or fail')
    return Ballot(index, reviewer, outcome, checked_digest(raw['source'], 'source fingerprint'))


def envelope(raw, profile):
    fields(raw, 'reviews')
    rows = raw['reviews']
    if type(rows) is not list or not 1 <= len(rows) <= 256:
        raise Violation('a review packet requires 1..256 items')
    result = []
    for physical, raw in enumerate(rows, 1):
        try:
            result.append(read(raw, profile))
        except Violation as exc:
            raise Violation(f'review item {physical}: {exc}') from exc
    return result


def slot(trial, index):
    return f'{trial}:{index:04}'


def source_slot(trial, payload):
    return f'{trial}:source:{payload}'
