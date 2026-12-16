#!/usr/bin/env python3
"""Overlap three configured synthetic tool turns and verify their public evidence."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import subprocess
import threading
import time
from urllib.error import HTTPError
from uuid import uuid4

from smoke import diagnostics, producer_identity, read, run_kube


def document(origin, link):
    return json.loads(read(origin, link)[1])


def facts(detail):
    return detail['source_facts'][detail['data']['id']]


def inspect_tool(origin, rows, marker):
    for phase, raw in rows:
        if phase['affected_leg'] != 'response':
            continue
        for line in raw.splitlines():
            if not line.startswith(b'data: {'):
                continue
            event = json.loads(line[6:])
            if event['type'] != 'response.output_item.done':
                continue
            item = event['item']
            if item['type'] != 'custom_tool_call' or item.get('name') != 'exec' or marker not in item.get('input', ''):
                continue
            call = item['call_id']
            for later, later_raw in rows:
                if later['affected_leg'] != 'request' or later['created_at'] <= phase['created_at']:
                    continue
                matching_output = [x['output'] for x in json.loads(later_raw)['input']
                                   if x['type'] == 'custom_tool_call_output' and x['call_id'] == call]
                if matching_output:
                    return tool_evidence(origin, later, phase, call, marker, matching_output[0])
    raise AssertionError('The configured turn had no later exact tool return')


def tool_evidence(origin, reporter, proposal, call, marker, output):
    assert any(part.get('text') == marker for part in output)
    exchange = document(origin, reporter['links']['interaction'])
    related = next(x for x in facts(exchange)['evidence']['items']
                   if x['evidence_kind'] == 'related_report' and x['reported_call_id'] == call)
    detail = document(origin, related['links']['interaction'])
    evidence = facts(detail)['evidence']['items']
    assert any(x['reported_call_id'] == call and x['source']['capture_id'] == proposal['id']
               for x in evidence if x['evidence_kind'] == 'proposed' and x['origin_leg'] == 'response')
    reports = [x for x in evidence if x['evidence_kind'] == 'reported' and x['origin_leg'] == 'request'
               and x['reported_call_id'] == call and x['source']['capture_id'] == reporter['id']]
    returned = next(x for x in reports if document(origin, x['links']['value'])['data']['value'] == output)
    legs = {row['leg_type']: row['payload_hash'] for row in detail['data']['legs']}
    assert set(legs) == {'request', 'response'} and all(legs.values())
    return {'link': detail['links']['self'], 'call_id': call, 'tool_entity': detail['data']['callee_entity_id'],
            'tool_name': facts(detail)['target']['display_name'], 'hashes': legs,
            'caller': returned['original_caller_entity_id'], 'reporter': returned['reporter_entity_id'],
            'proposing_capture': proposal['id'], 'reporting_capture': reporter['id']}


def turn(origin, pod, barrier):
    source, instance = producer_identity(pod)
    before = diagnostics(origin, instance, source_id=source)
    marker = 'dg-cohort-' + uuid4().hex[:12]
    prompt = (f"Use the functions.exec JavaScript tool exactly once to execute text('{marker}'). "
              "Use only the built-in text function, with no shell or other tool. "
              "After reading the tool result, reply exactly with the printed token.")
    barrier.wait(timeout=20)
    started = time.time()
    events = run_kube([
        'exec', pod, '-c', 'codex', '--', '/usr/local/bin/harness-shell', '-c',
        'cd "$HOME/workspace" && exec codex exec --skip-git-repo-check --json "$1"', 'cohort-tool', prompt,
    ], timeout=120)
    completed = time.time()
    events = [json.loads(line) for line in events.splitlines() if line.startswith('{')]
    thread, = [event['thread_id'] for event in events if event['type'] == 'thread.started']
    assert any(event.get('item', {}).get('text') == marker for event in events)
    snapshot = {}
    for _ in range(60):
        snapshot = {k: x for k, x in diagnostics(origin, instance, source_id=source).items() if k not in before}
        if len(snapshot) >= 4 and all(x['processing']['state'] == 'complete' for x in snapshot.values()):
            break
        time.sleep(0.5)
    else:
        raise AssertionError('The configured turn did not reach durable capture completion')

    rows = []
    receipts = []
    sessions = set()
    for entry in sorted(snapshot.values(), key=lambda x: x['created_at']):
        assert entry['source_id'] == source and entry['producer_instance_id'] == instance
        assert entry['permission']['action'] == 'allow' and entry['cancelled_at'] is None
        assert entry['paired_capture_id'] in snapshot and snapshot[entry['paired_capture_id']]['paired_capture_id'] == entry['id']
        if entry['affected_leg'] == 'response':
            assert entry['transport_eof_observed']
        headers, raw, _ = read(origin, entry['links']['raw'])
        assert len(raw) == entry['body_bytes'] and headers['x-capture-complete'] == 'true'
        if entry['affected_leg'] == 'request':
            metadata = json.loads(json.loads(raw)['client_metadata']['x-codex-turn-metadata'])
            assert metadata['thread_id'] == thread
            sessions.add(metadata['session_id'])
        rows.append((entry, raw))
        receipts.append({k: entry[k] for k in ('affected_leg', 'created_at', 'completed_at', 'body_bytes', 'links')}
                        | {'sha256': sha256(raw).hexdigest()})
    session, = sessions
    first_request = next(x for x, _ in rows if x['affected_leg'] == 'request')
    paired = snapshot[first_request['paired_capture_id']]
    return {'pod': pod, 'source_id': source, 'instance': instance, 'session': session, 'thread': thread,
            'cli_started': started, 'cli_completed': completed, 'tool': inspect_tool(origin, rows, marker),
            'captures': receipts, 'first_exchange': [first_request['created_at'], paired['completed_at']],
            'phase_id': first_request['reported_phase_id']}


def kube(*args):
    return subprocess.check_output(['kubectl', '--context', 'kind-dg', *args], text=True, timeout=10)


def sample(node, names, finished, peaks):
    while not finished.is_set():
        data = json.loads(kube('get', '--raw', f'/api/v1/nodes/{node}/proxy/stats/summary'))
        for pod in data['pods']:
            ref = pod['podRef']
            if not ((ref['namespace'] == 'harnesses' and ref['name'] in names)
                    or (ref['namespace'] == 'data-governance' and ref['name'].startswith('dg399-preview-'))):
                continue
            for container in pod['containers']:
                key = ref['name'] + '/' + container['name']
                cpu = container.get('cpu', {}).get('usageNanoCores', 0) / 1_000_000
                mem = container.get('memory', {}).get('workingSetBytes', 0) / 1_048_576
                last = peaks.get(key, [0, 0, 0])
                peaks[key] = [max(last[0], round(cpu, 1)), max(last[1], round(mem, 1)), last[2] + 1]
        finished.wait(2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin', required=True)
    parser.add_argument('pods', nargs=3)
    args = parser.parse_args()
    if len(set(args.pods)) != 3 or any(not re.fullmatch(r'codex-cortex-pilot-[a-z0-9-]+', x) for x in args.pods):
        parser.error('supply three distinct disposable codex-cortex-pilot-* pods')
    node, = json.loads(kube('get', 'nodes', '-o', 'json'))['items']
    start = datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
    finished = threading.Event()
    peaks = {}
    barrier = threading.Barrier(3)
    with ThreadPoolExecutor(max_workers=4) as workers:
        measurement = workers.submit(sample, node['metadata']['name'], set(args.pods), finished, peaks)
        try:
            pending = [workers.submit(turn, args.origin, pod, barrier) for pod in args.pods]
            runs = [run.result() for run in pending]
        finally:
            finished.set()
        measurement.result()
    for key in ('instance', 'session', 'thread'):
        assert len({row[key] for row in runs}) == 3
    assert len({row['tool']['tool_name'] for row in runs}) == 1
    sources = {row['source_id'] for row in runs}
    tool_ids = {row['tool']['tool_entity'] for row in runs}
    source_tools = {(row['source_id'], row['tool']['tool_entity']) for row in runs}
    assert len(sources) == len(tool_ids) == len(source_tools)
    overlap_start = max(row['first_exchange'][0] for row in runs)
    overlap_end = min(row['first_exchange'][1] for row in runs)
    overlap = (datetime.fromisoformat(overlap_end) - datetime.fromisoformat(overlap_start)).total_seconds()
    assert overlap > 0
    wrong_instance = runs[1]['instance']
    unknown = f"/api/v1/sources/{runs[0]['source_id']}/instances/{wrong_instance}/reviews/{runs[0]['phase_id']}/decision"
    try:
        read(args.origin, unknown)
    except HTTPError as exc:
        assert exc.code == 404
    else:
        raise AssertionError('A different producer instance could look up the control')
    log = kube('-n', 'data-governance', 'logs', 'deployment/dg399-preview-api', '-c', 'ui', '--since-time=' + start)
    stats = {}
    for run in runs:
        pattern = (rf'"(GET|POST|PATCH) /api/v1/sources/{run["source_id"]}/instances/{run["instance"]}'
                   r'/reviews([^ ]*) (HTTP/1\.1)" (\d+)')
        controls = Counter()
        for method, path, protocol, status in re.findall(pattern, log):
            last = path.split('?')[0].rsplit('/', 1)[-1] or 'create'
            controls[f'{method} {last} {protocol} {status}'] += 1
        phases = len(run['captures'])
        assert controls['POST create HTTP/1.1 201'] == phases
        assert controls['GET decision HTTP/1.1 200'] == phases
        assert controls['POST ready HTTP/1.1 200'] == phases // 2
        assert controls['PATCH capture HTTP/1.1 200'] >= phases // 2
        stats[run['pod']] = dict(controls)
    print(json.dumps({'runs': runs, 'first_exchange_overlap_seconds': round(overlap, 3),
                      'controls': stats, 'cross_instance_wait_status': 404,
                      'peak_cpu_millicores_memory_working_set_mib_samples': peaks}, indent=2))


if __name__ == '__main__':
    main()
