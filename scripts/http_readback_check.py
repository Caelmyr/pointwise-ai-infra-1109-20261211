#!/usr/bin/env python3
"""Assert the decisive Breakerwatch replay facts through the HTTP reader.

Stdlib only. Usage: scripts/http_readback_check.py http://127.0.0.1:22651
Exits non-zero when any read-back contradicts the ledger replay.
"""
import json
import sys
from urllib.request import urlopen

BASE = sys.argv[1].rstrip('/') if len(sys.argv) > 1 else 'http://127.0.0.1:22651'
failures = []
checked = []


def get(path):
    with urlopen(BASE + path, timeout=5) as response:
        if response.status != 200:
            raise AssertionError(f'{path} returned {response.status}')
        return json.loads(response.read().decode('ascii'))


def expect(name, condition, detail=None):
    checked.append(name)
    if not condition:
        failures.append({'check': name, 'detail': detail})


health = get('/healthz')
expect('healthz-ready', health == {'state': 'ready'}, health)

ff = get('/risk/watch/ffpp')
expect('http-ffpp-first-crossing',
       ff['trigger'] == 2 and ff['status'] == 'hold' and ff['crossed'] is True
       and ff['terminal_units'] == '1/1' and ff['peak_units'] == '4/1'
       and ff['failures'] == 2 and ff['passes'] == 2 and len(ff['witness_id']) == 64,
       {k: ff.get(k) for k in ('trigger', 'status', 'terminal_units', 'peak_units', 'witness_id')})

fp = get('/risk/watch/fpfp')
expect('http-fpfp-never-crosses',
       fp['trigger'] is None and fp['status'] == 'observing'
       and fp['terminal_units'] == '1/1' and fp['peak_units'] == '2/1',
       {k: fp.get(k) for k in ('trigger', 'status', 'terminal_units', 'peak_units')})

rack = get('/rack/watch')
expect('http-watch-fallback-rack',
       rack['generation'] == 1 and rack['policy'] == 'fallback' and rack['order'] == 'stop-ffpp'
       and rack['seat_counts'] == {'reference': 2, 'candidate': 0}
       and rack['paths']['live']['models'] == ['reference']
       and rack['paths']['probe']['eligible'] is False,
       {'generation': rack['generation'], 'policy': rack['policy'], 'seat_counts': rack['seat_counts']})

early = get('/result/watch/early-live')
expect('http-prestop-delivery-history',
       early['state'] == 'delivered' and bool(early['delivery']['delivery'])
       and early['delivery']['outputs'][0]['role'] == 'candidate', early['state'])

late = get('/result/watch/late-live')
expect('http-stale-staged-candidate-withdrawn',
       late['state'] == 'withdrawn' and late['delivery'] is None
       and late['withdrawal']['reason'] == 'seat-arrangement-interrupted'
       and late['withdrawal']['interrupting_order'] == 'stop-ffpp', late.get('withdrawal'))

after = get('/result/watch/after-failover-live')
expect('http-poststop-reference-live',
       after['state'] == 'delivered' and after['generation'] == 1
       and after['delivery']['outputs'][0]['role'] == 'reference', after['state'])

receipt = get('/receipt/watch/stop-ffpp')
expect('http-risk-receipt-witness',
       receipt['applied'] is True and receipt['active'] is True and receipt['generation'] == 1
       and receipt['authority']['review_position'] == 2, receipt.get('authority'))

harbor = get('/result/harbor/harbor-pair')
jetty_old = get('/result/jetty/jetty-pair')
jetty_redo = get('/result/jetty/jetty-pair-redo')
# The job view keeps the execution's frozen generation: the harbor pair was
# executed on inspection generation 1 and collected at active generation 3.
expect('http-harbor-old-pair-delivered',
       harbor['state'] == 'delivered' and harbor['generation'] == 1
       and [o['role'] for o in harbor['delivery']['outputs']] == ['reference', 'candidate'],
       {'state': harbor['state'], 'job_generation': harbor['generation']})
expect('http-jetty-interrupted-pair-withdrawn',
       jetty_old['state'] == 'withdrawn'
       and jetty_old['generation'] == 1
       and jetty_old['withdrawal']['reason'] == 'seat-arrangement-interrupted'
       and jetty_old['withdrawal']['interrupting_order'] == 'jetty-free', jetty_old.get('withdrawal'))
expect('http-jetty-redone-pair-delivered',
       jetty_redo['state'] == 'delivered' and jetty_redo['generation'] == 3, jetty_redo['state'])

harbor_rack = get('/rack/harbor')
jetty_rack = get('/rack/jetty')
same_seats = ([(s['seat'], s['role'], s['revision']) for s in harbor_rack['seats']]
              == [(s['seat'], s['role'], s['revision']) for s in jetty_rack['seats']]
              == [('compute-1', 'reference', 'stable-a'), ('compute-2', 'candidate', 'trial-b')])
expect('http-two-archives-same-final-layout',
       harbor_rack['generation'] == jetty_rack['generation'] == 3
       and harbor_rack['policy'] == jetty_rack['policy'] == 'inspection' and same_seats,
       {'harbor': harbor_rack['seats'], 'jetty': jetty_rack['seats']})

activity = get('/activity/watch?after=0&limit=20')
positions = [event['position'] for event in activity['events']]
expect('http-activity-page-contiguous', positions == list(range(1, 21)), positions)

print(json.dumps({'base': BASE, 'checked': len(checked), 'failures': failures,
                  'ok': not failures}, sort_keys=True))
if failures:
    sys.exit(1)
