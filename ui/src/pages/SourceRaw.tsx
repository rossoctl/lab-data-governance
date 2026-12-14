import { useEffect, useRef, useState } from 'react';
import { Alert, Button, Flex, FlexItem, Label, Stack, StackItem } from '@patternfly/react-core';

import { sourceResponse } from '../lib/sourceRead';

const pieceSize = 1024 * 1024;
const previewStyle = { whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', maxHeight: '24rem', overflow: 'auto' } as const;

type Preview = {
  url: string;
  size: number;
  captured: number;
  complete: boolean;
  start: number;
  loaded: number;
  text: string;
  decodingError: boolean;
};

export function SourceRaw({ url, complete }: { url: string; complete: boolean }) {
  const [preview, setPreview] = useState<Preview>();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string>();
  const pending = useRef<AbortController>();
  const decoders = useRef({ text: new TextDecoder(), check: new TextDecoder('utf-8', { fatal: true }) });

  useEffect(() => () => pending.current?.abort(), []);

  const download = preview?.url ?? url;
  const partial = !(preview?.complete ?? complete);

  async function loadPiece(start: number) {
    if (pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setLoading(true);
    setError(undefined);
    try {
      const reply = await fetch(download, {
        signal: controller.signal,
        headers: { Range: `bytes=${start}-${start + pieceSize - 1}` },
      });
      const size = Number(reply.headers.get('X-Raw-Prefix-Bytes') ?? NaN);
      const captured = Number(reply.headers.get('X-Captured-Bytes') ?? NaN);
      const token = reply.headers.get('X-Raw-Prefix-Token');
      const empty = reply.status === 416 && size === 0;
      if (!empty) await sourceResponse(reply);
      const end = Math.min(start + pieceSize, size);
      if (!token || !Number.isInteger(size) || !Number.isInteger(captured) || captured < size ||
          (!empty && (reply.status !== 206 || reply.headers.get('Content-Range') !== `bytes ${start}-${end - 1}/${size}`))) {
        throw new Error('Raw range is unavailable.');
      }
      const pinned = new URL(download, window.location.origin);
      const previousToken = pinned.searchParams.get('prefix_token');
      if (previousToken && previousToken !== token) throw new Error('Raw prefix changed. Refresh the capture and try again.');
      pinned.searchParams.set('prefix_token', token);
      const bytes = empty ? new ArrayBuffer(0) : await reply.arrayBuffer();
      if (bytes.byteLength !== end - start) throw new Error('Raw range ended before the requested bytes arrived.');
      if (controller.signal.aborted) return;

      if (!start) {
        decoders.current = { text: new TextDecoder(), check: new TextDecoder('utf-8', { fatal: true }) };
      }
      const options = { stream: end < size };
      let decodingError = Boolean(start && preview?.decodingError);
      if (!decodingError) {
        try {
          decoders.current.check.decode(bytes, options);
        } catch (error) {
          if (!(error instanceof TypeError)) throw error;
          decodingError = true;
        }
      }
      const text = decoders.current.text.decode(bytes, options);
      setPreview({
        url: pinned.pathname + pinned.search, size, captured, complete: reply.headers.get('X-Raw-Prefix-Complete') === 'true',
        start, loaded: end, text, decodingError,
      });
    } catch (problem) {
      if (!controller.signal.aborted) {
        const message = typeof problem === 'object' && problem !== null && 'message' in problem
          ? String(problem.message) : 'Raw preview could not be loaded.';
        setError(message);
      }
    } finally {
      if (pending.current === controller) pending.current = undefined;
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  return (
    <Stack hasGutter>
      <StackItem>
        <Flex alignItems={{ default: 'alignItemsCenter' }} spaceItems={{ default: 'spaceItemsMd' }}>
          {(!preview || preview.size > pieceSize) && (
            <FlexItem>
              <Button variant="secondary" onClick={() => void loadPiece(0)} isDisabled={loading}>
                {preview ? 'First piece' : 'Preview Raw'}
              </Button>
            </FlexItem>
          )}
          <FlexItem><a href={download} download>Download Raw</a></FlexItem>
          {partial && <FlexItem><Label>Partial prefix</Label></FlexItem>}
        </Flex>
      </StackItem>
      {loading && <StackItem><p role="status">Loading Raw bytes…</p></StackItem>}
      {error && <StackItem><Alert isInline variant="danger" title={error} /></StackItem>}
      {preview && (
        <>
          <StackItem>
            <p role="status">
              {preview.size === 0 ? 'No bytes captured in this prefix.' : (
                <>{(preview.start + 1).toLocaleString()}–{preview.loaded.toLocaleString()} of {preview.size.toLocaleString()} prefix bytes</>
              )}
              {preview.captured > preview.size && <> · {preview.captured.toLocaleString()} bytes captured</>}
            </p>
          </StackItem>
          {preview.decodingError && (
            <StackItem><Alert isInline variant="warning" title="Invalid UTF-8 bytes were replaced in this preview." /></StackItem>
          )}
          {preview.size > 0 && (
            <StackItem><pre aria-label="Raw text preview" tabIndex={0} style={previewStyle}>{preview.text}</pre></StackItem>
          )}
          {preview.loaded < preview.size && (
            <StackItem>
              <Button variant="secondary" onClick={() => void loadPiece(preview.loaded)} isDisabled={loading}>
                Load next 1 MiB
              </Button>
            </StackItem>
          )}
        </>
      )}
    </Stack>
  );
}
