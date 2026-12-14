#!/usr/bin/env python3
"""Exercise bounded capture controls and public reads against the isolated preview."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import time
from uuid import uuid4

import httpx

from smoke import diagnostics


def check(api, method, path, status, timing, **kwargs):
    started = time.monotonic()
    reply = api.request(method, path, **kwargs)
    timing.append((method, path.rsplit('/', 1)[-1], reply.status_code,
                   round(1000 * (time.monotonic() - started), 2)))
    assert reply.status_code == status, (method, path, status, reply.status_code)
    return reply


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin', required=True)
    args = parser.parse_args()
    instance = 'control-' + uuid4().hex
    path = f'/api/v1/sources/cortex/instances/{instance}/reviews'
    cap = 256 * 1024
    event = b'event: response.completed\ndata: {"type":"response.completed","response":{"output":[]}}\n\n'
    chunk = b'\x00same\xff'
    timing = []
    evidence = {}
    with httpx.Client(base_url=args.origin, timeout=10, trust_env=False) as api:
        def send(phase_id, exchange, raw, **fields):
            return {
                'id': phase_id, 'exchange_id': exchange,
                'phase': 'request', 'state': 'pending', 'method': 'POST',
                'url': 'https://provider.invalid/v1/responses',
                'headers': {'X-Codex-Session-Id': [instance], 'Thread-Id': ['control-thread']},
                'body_base64': base64.b64encode(raw).decode(),
                **fields,
            }

        def diagnostic(phase):
            return next(row for row in diagnostics(args.origin, instance).values()
                        if row['reported_phase_id'] == phase)

        def record(row, expected):
            raw = api.get(row['links']['raw'])
            assert raw.status_code == 200 and raw.content == expected
            result = {'bytes': len(expected), 'sha256': hashlib.sha256(expected).hexdigest(),
                      'transport_eof': row.get('transport_eof_observed'), 'links': row['links']}
            evidence[row['reported_phase_id']] = result
            return result

        request = send('request', 'stream', b'{"input":"small stream fixture"}')
        check(api, 'POST', path, 201, timing, json=request)
        check(api, 'POST', path, 200, timing, json=request)
        check(api, 'POST', path, 409, timing, json=request | {'body_base64': 'Cg=='})
        wait = check(api, 'GET', f'{path}/request/decision?wait_seconds=25', 200, timing)
        assert wait.json()['action'] == 'allow'
        unknown = f'/api/v1/sources/cortex/instances/{instance}-unknown/reviews/request/decision'
        check(api, 'GET', unknown, 404, timing)

        for phase, exchange, action in [('response', 'stream', 'ready'), ('cancelled', 'other', 'cancel')]:
            review = f'{path}/{phase}'
            response = send(phase, exchange, event, phase='response', state='capturing',
                            status_code=200, content_type='text/event-stream')
            check(api, 'POST', path, 201, timing, json=response)
            for _ in range(2):
                check(api, 'PATCH', review + '/capture', 200, timing,
                      json={'chunk_base64': base64.b64encode(chunk).decode()})
            open_response = diagnostic(phase)
            assert not open_response['transport_eof_observed'] and open_response['native_leg'] is False
            check(api, 'GET', review + '/decision?wait_seconds=0', 202, timing)
            check(api, 'POST', review + '/' + action, 200, timing, json={})
            check(api, 'POST', review + '/' + action, 200, timing, json={})
            ended = diagnostic(phase)
            assert ended['transport_eof_observed'] is (action == 'ready')
            assert ended['id'] == open_response['id']
            record(ended, event + chunk + chunk)
            read_range = api.get(ended['links']['raw'], headers={'Range': f'bytes={len(event)}-'})
            assert read_range.status_code == 206 and read_range.content == chunk + chunk
        allowed = check(api, 'GET', f'{path}/response/decision?wait_seconds=25', 200, timing)
        assert allowed.json()['action'] == 'allow'

        for name, size in [('at-cap', cap), ('above-cap', cap + 1)]:
            raw = b'{"model":"fixture","input":"Willow by the creek."}'.ljust(size)
            envelope = send(name, name, raw)
            check(api, 'POST', path, 201, timing, json=envelope)
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                row = diagnostic(name)
                if row['processing']['state'] == 'complete':
                    break
                time.sleep(0.25)
            else:
                raise AssertionError(f'{name} did not finish processing')
            status = row['interpretation']['status']
            assert (status == 'limited') is (name == 'above-cap'), (name, status)
            assert row['permission']['action'] == 'allow'
            details = record(row, raw)
            details['interpretation'] = status
            content = api.get(row['links']['content']).json()['data']
            if name == 'above-cap':
                assert content['status'] == 'limited' and content['source']['examined_bytes'] == 0
                assert content['items'] == [] and content['projection'] == 'unavailable'
            else:
                assert content['status'] == 'complete' and content['source']['examined_bytes'] == cap

    print(json.dumps({'instance': instance, 'controls_ms': timing, 'captures': evidence}, indent=2))


if __name__ == '__main__':
    main()
