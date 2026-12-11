"""Local deterministic inference and immutable execution witnesses."""
from collections import Counter
import re

from ..contracts import Violation, digest, fields, name, text

TOKEN = re.compile(r'[a-z]+')
LEXICON = {'watch': 'alert', 'anomaly': 'alert', 'failure': 'alert',
           'cool': 'stable', 'ready': 'stable', 'quiet': 'stable'}


def request(raw):
    fields(raw, 'job lane text')
    job = name(raw['job'], 'job')
    lane = raw['lane']
    if lane not in ('live', 'probe'):
        raise Violation('lane must be live or probe')
    return {'job': job, 'lane': lane, 'text': text(raw['text'], 'inference text', 2048)}


def run(role, source):
    terms = TOKEN.findall(source.casefold())
    recognized = [LEXICON[token] for token in terms if token in LEXICON]
    if role == 'candidate':
        selection = recognized[0] if recognized else 'unknown'
    else:
        votes = Counter(recognized)
        selection = 'alert' if votes['alert'] > votes['stable'] else ('stable' if votes['stable'] else 'unknown')
    return {'category': selection, 'matched_terms': len(recognized)}


def outputs(layout, roles, work):
    result = []
    for role in roles:
        seats = [seat for seat in layout['seats'] if seat['role'] == role]
        if not seats:
            raise Violation(f'layout has no {role} seat')
        observed = run(role, work['text'])
        result.append({'revision': seats[0]['revision'], 'role': role,
                       'seat': seats[0]['seat'], **observed})
    return result


def execution(layout, roles, work):
    results = outputs(layout, roles, work)
    record = {'job': work['job'], 'request': digest('inference-request', work), 'lane': work['lane'],
              'generation': layout['generation'], 'layout': layout['layout'], 'outputs': results}
    return {**record, 'execution': digest('inference-execution', record)}


def signed_delivery(work, processing):
    record = {'job': work['job'], 'lane': work['lane'], 'execution': processing['execution'],
              'generation': processing['generation'], 'outputs': processing['outputs']}
    return {**record, 'delivery': digest('completed-inference', record)}


def verify_execution(work, artifact):
    expected_fields = 'job request lane generation layout outputs execution'
    fields(artifact, expected_fields)
    body = {field: value for field, value in artifact.items() if field != 'execution'}
    if digest('inference-execution', body) != artifact['execution']:
        raise Violation('execution fingerprint mismatch')
    original = digest('inference-request', work)
    return artifact['request'] == original and artifact['job'] == work['job'] and artifact['lane'] == work['lane']


def response_check(work, artifact, stored_delivery):
    if stored_delivery is None:
        return {'present': False, 'valid': None, 'output_roles': []}
    wanted = signed_delivery(work, artifact)
    return {'present': True, 'valid': stored_delivery == wanted,
            'output_roles': [result['role'] for result in stored_delivery['outputs']]}
