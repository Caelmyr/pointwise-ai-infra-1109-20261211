"""Command-line operator console."""
import argparse
from pathlib import Path
import sqlite3
import sys

from .contracts import Violation, parse_json, stable
from .httpd import serve
from .rehearsal import bench, demo, fuzz
from .workshop import Desk


COMMANDS = {
    'register': 'file', 'line': 'line', 'open': 'line file', 'profile': 'line trial',
    'compare-profiles': 'line left right', 'submit': 'line trial file', 'reviews': 'line trial after:i limit:i',
    'review': 'line trial sequence:i', 'gaps': 'line trial', 'report': 'line trial', 'path': 'line trial after:i limit:i',
    'frontier': 'line trial', 'compare': 'line left right', 'hold': 'line trial order', 'order': 'line file',
    'receipt': 'line order', 'orders': 'line after limit:i', 'compare-orders': 'line left right', 'adopt': 'line order policy',
    'rack': 'line', 'layouts': 'line start:i limit:i', 'seats': 'line role', 'start': 'line file', 'compute': 'line job',
    'collect': 'line job', 'job': 'line job', 'jobs': 'line after limit:i', 'infer': 'line file',
    'events': 'line after:i limit:i', 'inventory': 'line', 'serve': 'host port:i', 'demo': '',
    'bench': 'rows:i runs:i', 'fuzz': 'seed:i cases:i', 'trials': 'line after limit:i',
    'propose': 'line trial file', 'commitment': 'line trial position:i', 'submit-preview': 'line trial file',
    'reviewer': 'line trial reviewer', 'trace': 'line trial', 'verify-witness': 'line trial file',
    'snippet': 'line trial first:i last:i', 'check-order': 'line file', 'notice-history': 'line order',
    'authorities': 'line', 'layout': 'line generation:i', 'same-rack': 'line left:i right:i',
    'adoption': 'line order', 'delivery-check': 'line job', 'lane': 'line lane',
    'audit': 'line', 'event': 'line position:i', 'lines': 'after limit:i', 'movement': 'line trial first:i last:i',
    'page-check': 'line after:i limit:i', 'independence': 'line trial', 'source': 'line trial digest',
    'pending': 'line', 'verify-delivery': 'line job file', 'verify-layout': 'line file', 'seat-changes': 'line role',
    'replay': '',
}
OPTIONS = dict(after='', limit=20, start=0, host='127.0.0.1', port=22650, rows=128, runs=12, seed=1606, cases=50, policy=None)


def decode_file(filename):
    with Path(filename).open('rb') as read:
        data = read.read(262145)
    if len(data) > 262144:
        raise Violation('request larger than 256 KiB')
    return parse_json(data)


def argument_layout():
    parser = argparse.ArgumentParser(prog='breakerwatch')
    parser.add_argument('--db', default='state/shift.sqlite')
    sub = parser.add_subparsers(dest='command', required=True)
    for command, layout in COMMANDS.items():
        node = sub.add_parser(command)
        for column in layout.split():
            key, _, form = column.partition(':')
            kind = int if form == 'i' else str
            if key in OPTIONS:
                default = 0 if form == 'i' and key == 'after' else OPTIONS[key]
                allowed = ('fallback', 'inspection') if key == 'policy' else None
                node.add_argument('--' + key, type=kind, default=default, choices=allowed)
            else:
                node.add_argument(key, type=kind)
    return parser


def dispatch(args):
    command = args.command
    if command == 'bench':
        return bench(args.rows, args.runs)
    if command == 'fuzz':
        return fuzz(args.seed, args.cases)
    if command == 'serve':
        return serve(args.host, args.port, args.db)
    if command == 'replay':
        from .replay import run_replay
        return run_replay(args.db)
    ordered = [column.partition(':')[0] for column in COMMANDS[command].split()]
    values = [decode_file(args.file) if key == 'file' else getattr(args, key) for key in ordered]
    with Desk(args.db) as desk:
        return demo(desk) if command == 'demo' else desk.run(command, *values)


def main(raw=None):
    args = argument_layout().parse_args(raw)
    try:
        data = dispatch(args)
        if data is not None:
            print(stable(data))
    except (Violation, OSError, sqlite3.Error) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
