"""Configuration for a fixed binary quality-review stream."""
from dataclasses import dataclass

from ..contracts import Violation, bounded, digest, fields, name


@dataclass(frozen=True)
class Profile:
    hold_power: int
    quota: int
    auditors: tuple[str, ...]
    trial: str

    def wire(self):
        return {'trial': self.trial, 'hold_power': self.hold_power, 'quota': self.quota,
                'auditors': list(self.auditors)}

    @property
    def key(self):
        return digest('frozen-review-profile', self.wire())


def read_profile(raw):
    fields(raw, 'trial hold_power quota auditors')
    registered = raw['auditors']
    if type(registered) is not list or not 1 <= len(registered) <= 16:
        raise Violation('an inspection needs 1..16 independent reviewer names')
    auditors = tuple(sorted(name(value, 'reviewer') for value in registered))
    if len(set(auditors)) != len(auditors):
        raise Violation('duplicate reviewer in profile')
    return Profile(bounded(raw['hold_power'], 'risk threshold power', 1, 16),
                   bounded(raw['quota'], 'observation quota', 1, 256), auditors, name(raw['trial'], 'trial'))


def reviewer_permissions(profile):
    return [{'reviewer': worker, 'submit': True, 'shares_model_seats': False}
            for worker in profile.auditors]


def inspect_change(left, right):
    return {'same_trial': left.trial == right.trial, 'threshold_changed': left.hold_power != right.hold_power,
            'sample_limit_changed': left.quota != right.quota,
            'added_reviewers': sorted(set(right.auditors) - set(left.auditors)),
            'removed_reviewers': sorted(set(left.auditors) - set(right.auditors))}


def scope_identity(line, profile):
    return digest('review-scope', {'line': line['line'], 'reference': line['reference'],
                                   'candidate': line['candidate'], 'profile': profile.key})


def reviewer_diff(profile, selected):
    current = set(profile.auditors)
    requested = set(selected)
    return {'qualified': sorted(current & requested), 'outside_profile': sorted(requested - current),
            'unassigned': sorted(current - requested)}


def proposal(raw, profile):
    fields(raw, 'reviewers expected')
    roster = raw['reviewers']
    if type(roster) is not list or not 1 <= len(roster) <= 16:
        raise Violation('reviewer roster needs 1..16 names')
    named = [name(item, 'reviewer') for item in roster]
    if len(set(named)) != len(named):
        raise Violation('review proposal uses duplicate reviewers')
    return named, bounded(raw['expected'], 'expected reviews', 1, profile.quota)
