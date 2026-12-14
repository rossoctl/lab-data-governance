import { useCallback, useRef, type MouseEvent, type ReactNode } from 'react';
import { useLocation, useSearchParams } from 'react-router-dom';
import { Alert, Button, Flex, Spinner, Stack, StackItem } from '@patternfly/react-core';
import { TimesIcon } from '@patternfly/react-icons';
import { Table, Tbody, Td, Th, Thead, Tr } from '@patternfly/react-table';

import { rowProps } from '../components/flow/rowChrome';
import { useSourcePage, useSourceRead } from '../lib/sourceRead';

type Phase = 'request' | 'response';
type CaptureRow = {
  id: string;
  reported_id: string;
  producer_instance_id: string;
  phases: Record<Phase, { saved: boolean }>;
  response_state: string;
  last_observed_at: string;
};

const captureKey = /^[A-Za-z0-9_.-]{1,128}:[A-Za-z0-9_-]{1,683}$/;
const columns = ['Exchange', 'Producer instance', 'Response', 'Last observed'];
const panelId = 'source-capture-details';

export function SourceCaptures({ url, renderExchange }: {
  url: string;
  renderExchange: (url: string) => ReactNode;
}) {
  const { state } = useLocation();
  const [parameters, setParameters] = useSearchParams();
  const [page, setPage] = useSourcePage(url, 'catalogue_page');
  const list = useSourceRead<CaptureRow>(page ?? url);
  const selected = parameters.get('selected');
  const next = list.isError ? undefined : list.data?.links.next;
  const total = list.data?.page?.total;
  const selectedButton = useRef<HTMLButtonElement>(null);
  const listRegion = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLElement | null>(null);
  const focusOnOpen = useRef(false);
  const attachPanel = useCallback((element: HTMLElement | null) => {
    panel.current = element;
    if (element && focusOnOpen.current) {
      focusOnOpen.current = false;
      element.focus();
    }
  }, []);

  function select(row?: CaptureRow) {
    const updated = new URLSearchParams(parameters);
    for (const parameter of ['phase', 'request_source_value', 'response_source_value', 'history_page']) {
      updated.delete(parameter);
    }
    if (row) {
      updated.set('selected', row.id);
      updated.set('phase', row.phases.request.saved ? 'request' : 'response');
    } else {
      updated.delete('selected');
    }
    setParameters(updated, { state, preventScrollReset: true });
  }

  function selectRow(event: MouseEvent, row: CaptureRow) {
    const native = event.nativeEvent;
    const moveFocus = event.detail === 0 || ('pointerType' in native && native.pointerType === 'touch');
    if (row.id === selected) {
      if (moveFocus) panel.current?.focus();
      return;
    }
    focusOnOpen.current = moveFocus;
    select(row);
  }

  function close() {
    (selectedButton.current ?? listRegion.current)?.focus();
    select();
  }

  return (
    <div className="dg-catalogue">
      <div className="dg-catalogue-list" ref={listRegion} tabIndex={-1} role="region" aria-label="Captures">
        <Stack hasGutter>
          {list.isPending && <StackItem><Spinner aria-label="Loading captures" /></StackItem>}
          {list.isError && (
            <StackItem>
              <Alert isInline variant={list.error.status === 409 ? 'warning' : 'danger'} title={list.error.message}>
                {page && <Button variant="secondary" onClick={() => setPage()}>Restart list</Button>}
              </Alert>
            </StackItem>
          )}
          {total !== undefined && <StackItem><p>{total.toLocaleString()} {total === 1 ? 'exchange' : 'exchanges'}</p></StackItem>}
          {list.data && (
            <StackItem>
              {list.data.items?.length ? (
                <Table aria-label="Captures" variant="compact" gridBreakPoint="grid-md">
                  <Thead><Tr>{columns.map(column => <Th key={column}>{column}</Th>)}</Tr></Thead>
                  <Tbody>
                    {list.data.items.map(row => {
                      const active = row.id === selected;
                      const response = row.response_state.replace(/_/g, ' ');
                      return (
                        <Tr key={row.id} {...rowProps(active)} className="dg-catalogue-row" aria-selected={active}
                          onClick={event => selectRow(event, row)}>
                          <Td dataLabel={columns[0]} modifier="breakWord">
                            <Button variant="link" isInline aria-expanded={active}
                              aria-controls={active ? panelId : undefined} innerRef={active ? selectedButton : undefined}>
                              {row.reported_id}
                            </Button>
                          </Td>
                          <Td dataLabel={columns[1]} modifier="breakWord">{row.producer_instance_id}</Td>
                          <Td dataLabel={columns[2]}>{response.charAt(0).toUpperCase() + response.slice(1)}</Td>
                          <Td dataLabel={columns[3]}>
                            <time dateTime={row.last_observed_at}>{new Date(row.last_observed_at).toLocaleString()}</time>
                          </Td>
                        </Tr>
                      );
                    })}
                  </Tbody>
                </Table>
              ) : <p>No captures observed.</p>}
            </StackItem>
          )}
          {((page && !list.isError) || next) && (
            <StackItem>
              <Flex gap={{ default: 'gapSm' }}>
                {page && <Button variant="secondary" onClick={() => setPage()}>First page</Button>}
                {next && <Button variant="secondary" onClick={() => setPage(next)}>Next page</Button>}
              </Flex>
            </StackItem>
          )}
        </Stack>
      </div>
      {selected !== null && (
        <aside key={selected} id={panelId} aria-label="Exchange details" className="dg-catalogue-panel" tabIndex={-1}
          ref={attachPanel} onKeyDown={event => {
            if (event.key === 'Escape') close();
          }}>
          <div className="dg-catalogue-panel-heading">
            <Button variant="plain" aria-label="Close details" onClick={close}><TimesIcon /></Button>
          </div>
          {captureKey.test(selected)
            ? renderExchange(`${url}/${selected}`)
            : <Alert isInline variant="warning" title="Selected exchange is unavailable." />}
        </aside>
      )}
    </div>
  );
}
