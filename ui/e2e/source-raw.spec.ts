import { readFile } from 'node:fs/promises';
import { expect, test } from '@playwright/test';

const pieceSize = 1024 * 1024;

test('inspect an open diagnostic prefix in pieces and download its exact bytes', async ({ page, request }) => {
  test.skip(process.env.DG_CAPTURE_E2E !== '1', 'Requires a local DG API.');

  const instance = `browser-raw-${Date.now()}`;
  const reviews = `/api/v1/sources/cortex/instances/${instance}/reviews`;
  const first = Buffer.alloc(pieceSize, 0x20);
  // A valid character spans the piece boundary. The second piece then has a
  // genuinely invalid byte to distinguish replacement text from original bytes.
  first[pieceSize - 1] = 0xe2;
  const suffix = Buffer.from([0x82, 0xac, 0xff, 0x00, 0x41]);
  const body = Buffer.concat([first, suffix]);
  expect((await request.post(reviews, { data: {
    id: 'raw-response', exchange_id: 'raw-exchange', phase: 'response', state: 'capturing',
    method: 'POST', url: 'https://provider.invalid/v1/responses', headers: {},
    body_base64: body.toString('base64'),
  } })).status()).toBe(201);

  const diagnostics = await (await request.get('/api/sources/cortex/diagnostics')).json();
  const diagnostic = diagnostics.items.find((item: { producer_instance_id: string }) =>
    item.producer_instance_id === instance);
  expect(diagnostic).toBeTruthy();

  const ranges: string[] = [];
  page.on('request', request => {
    if (new URL(request.url()).pathname.endsWith('/raw')) ranges.push(request.headers().range ?? '');
  });
  await page.goto(diagnostic.links.self.replace('/api/', '/ui/'));
  await expect(page.getByRole('link', { name: 'Download Raw' })).toBeVisible();
  expect(ranges).toEqual([]);

  await page.getByRole('button', { name: 'Preview Raw' }).click();
  await expect(page.getByText('Partial prefix', { exact: true })).toBeVisible();
  await expect(page.getByText('Invalid UTF-8 bytes were replaced in this preview.')).toHaveCount(0);
  expect(ranges).toEqual(['bytes=0-1048575']);

  expect((await request.patch(`${reviews}/raw-response/capture`, { data: {
    chunk_base64: Buffer.from('later').toString('base64'),
  } })).status()).toBe(200);
  await page.getByRole('button', { name: 'Load next 1 MiB' }).click();
  await expect(page.getByText('Invalid UTF-8 bytes were replaced in this preview.')).toBeVisible();
  await expect(page.getByLabel('Raw text preview')).toContainText('€�');
  expect(ranges).toEqual(['bytes=0-1048575', 'bytes=1048576-2097151']);

  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('link', { name: 'Download Raw' }).click();
  const download = await downloadPromise;
  expect(await readFile(await download.path())).toEqual(body);
});
