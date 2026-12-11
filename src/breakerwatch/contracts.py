"""Shared public input and stable identity rules."""
import hashlib
import json
import re

NAME = re.compile(r'[a-z][a-z0-9-]{0,47}\Z')


class Violation(ValueError):
    """The request conflicts with a business contract."""


def name(value, caption='name'):
    if type(value) is not str or not NAME.fullmatch(value):
        raise Violation(f'invalid {caption}')
    return value


def bounded(value, caption, least, most):
    if type(value) is not int or not least <= value <= most:
        raise Violation(f'{caption} must be an integer in [{least}, {most}]')
    return value


def fields(value, expected):
    if type(value) is not dict or value.keys() != set(expected.split()):
        raise Violation(f'expected fields {expected}')
    return value


def text(value, caption, maximum):
    if type(value) is not str or not value or len(value) > maximum:
        raise Violation(f'{caption} must contain 1..{maximum} characters')
    if any(0xD800 <= ord(unit) <= 0xDFFF for unit in value):
        raise Violation(f'{caption} contains invalid code points')
    return value


def stable(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)


def digest(genre, value):
    return hashlib.sha256((genre + '\n' + stable(value)).encode('ascii')).hexdigest()


def checked_digest(value, caption='digest'):
    if type(value) is not str or len(value) != 64 or re.fullmatch('[0-9a-f]{64}', value) is None:
        raise Violation(f'invalid {caption}')
    return value


def parse_json(data):
    def unique(pairs):
        value = dict(pairs)
        if len(pairs) != len(value):
            raise Violation('duplicate JSON key')
        return value

    def nonfinite(token):
        raise Violation(f'unsupported JSON value {token}')

    try:
        return json.loads(data, object_pairs_hook=unique, parse_constant=nonfinite)
    except (json.JSONDecodeError, UnicodeError, RecursionError) as exc:
        raise Violation('malformed JSON') from exc
