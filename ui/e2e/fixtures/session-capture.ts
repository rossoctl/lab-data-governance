import { expect, type APIRequestContext } from '@playwright/test';

export function captureFixture(request: APIRequestContext, instance: string) {
  return async (source: string, session: string, exchange: string, thread: string, model: string, {
    declared = [], calls = [], response = false, input = 'Inspect synthetic session activity', metadata = {},
  }: { declared?: string[]; calls?: string[]; response?: boolean; input?: unknown; metadata?: Record<string, string> } = {}) => {
    const producer = `/api/v1/sources/${source}/instances/${instance}/reviews`;
    const fields = {
      exchange_id: exchange, method: 'POST', url: 'https://provider.invalid/v1/responses',
      headers: {
        'User-Agent': ['codex/1.0'],
        'X-Codex-Turn-Metadata': [JSON.stringify({
          session_id: session, thread_id: thread, turn_id: exchange, agent_name: '/' + thread, ...metadata,
        })],
      },
    };
    const body = (value: unknown) => Buffer.from(JSON.stringify(value)).toString('base64');
    expect((await request.post(producer, { data: {
      ...fields, id: exchange + '-request', phase: 'request', state: 'pending',
      body_base64: body({
        model, input,
        tools: declared.map(name => ({ type: 'function', name })),
      }),
    } })).status()).toBe(201);
    if (!response && !calls.length) return;
    const id = exchange + '-response';
    expect((await request.post(producer, { data: {
      ...fields, id, phase: 'response', state: 'capturing', status_code: 200, content_type: 'application/json',
      body_base64: body({ object: 'response', id: exchange, model, status: 'completed', output: [
        { type: 'message', role: 'assistant', content: [{ type: 'output_text', text: 'Session response' }] },
        ...calls.map(name => ({
          type: 'function_call', id: 'item-' + name, call_id: 'call-' + name, name, arguments: '{}',
          ...(name === 'spawn_agent' ? { namespace: 'collaboration' } : {}),
        })),
      ] }),
    } })).status()).toBe(201);
    expect((await request.post(`${producer}/${id}/ready`, { data: {} })).status()).toBe(200);
  };
}
