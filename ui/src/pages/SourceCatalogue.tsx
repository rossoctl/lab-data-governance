import { useCallback, useEffect, useRef, type MouseEvent, type ReactNode } from 'react';
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import {
  Alert, Button, DescriptionList, DescriptionListDescription, DescriptionListGroup, DescriptionListTerm,
  Flex, Skeleton, Stack, StackItem, Title,
} from '@patternfly/react-core';
import { TimesIcon } from '@patternfly/react-icons';
import { Table, Tbody, Td, Th, Thead, Tr } from '@patternfly/react-table';

import { rowProps } from '../components/flow/rowChrome';
import { sourceName, sourceUiPath, useSourcePage, useSourceRead, type CatalogueItem } from '../lib/sourceRead';

type CatalogueParent = {
  pathname: string;
  search: string;
  parent?: CatalogueParent;
};

type CatalogueState = {
  catalogueParent?: CatalogueParent;
  focusDestination?: string;
  restoreCatalogueFocus?: string;
};

export function BackToCatalogue({ to, kind }: { to: string; kind: 'source' | 'session' }) {
  const state = useLocation().state as CatalogueState | null;
  const parent = state?.catalogueParent;
  const parentPath = parent?.pathname.replace(/\/$/, '');
  const matches = parentPath === to || (kind === 'session' && parentPath === `${to}/sessions`);
  const address = matches && parent ? parent.pathname + parent.search : undefined;
  const returnState: CatalogueState | undefined = address && parent ? {
    catalogueParent: parent.parent,
    restoreCatalogueFocus: address,
  } : undefined;
  return <Link to={address ?? to} state={returnState}>Back to {kind}s</Link>;
}

function Observed({ value }: { value?: string | null }) {
  return value ? <time dateTime={value}>{new Date(value).toLocaleString()}</time> : '—';
}

function sourceType(value?: string) {
  return value === 'cortex' ? 'Cortex' : value ?? '—';
}

function count(value: number | undefined, unit: string) {
  return value === undefined ? '—' : `${value.toLocaleString()} ${unit}${value === 1 ? '' : 's'}`;
}

function Loading({ label }: { label: string }) {
  return (
    <div role="status" aria-label={label} className="dg-catalogue-loading">
      <Skeleton width="65%" screenreaderText={label} />
      <Skeleton width="90%" />
      <Skeleton width="75%" />
    </div>
  );
}

export function SourceCatalogue({ url, kind }: { url: string; kind: 'source' | 'session' }) {
  const isSource = kind === 'source';
  const catalogue = isSource ? 'Sources' : 'Sessions';
  const details = isSource ? 'Source details' : 'Session details';
  const panelId = 'source-catalogue-details';
  const navigate = useNavigate();
  const { pathname, search, key, state } = useLocation();
  const navigation = state as CatalogueState | null;
  const [parameters, setParameters] = useSearchParams();
  const [page, setPage] = useSourcePage(url, 'catalogue_page');
  const list = useSourceRead<CatalogueItem>(page ?? url);
  const selected = parameters.get('selected');
  const validSelection = selected && (isSource
    ? selected !== 'events' && /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(selected)
    : /^[a-f0-9]{32}$/.test(selected));
  const detail = useSourceRead<CatalogueItem>(validSelection ? `${url}/${selected}` : undefined);
  const missing = !validSelection || detail.error?.status === 404 || detail.error?.status === 410 ||
    (detail.isSuccess && !detail.data.data);
  const item = missing ? undefined : detail.data?.data;
  const openLink = detail.data?.links.self;
  const rows = list.data?.items ?? [];
  const next = list.isError ? undefined : list.data?.links.next;
  const selectedButton = useRef<HTMLButtonElement>(null);
  const listRegion = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLElement | null>(null);
  const focusOnOpen = useRef(false);
  const restoredKey = useRef<string>();
  const attachPanel = useCallback((element: HTMLElement | null) => {
    panel.current = element;
    if (element && focusOnOpen.current) {
      element.focus();
      focusOnOpen.current = false;
    }
  }, []);

  useEffect(() => {
    if (navigation?.restoreCatalogueFocus !== pathname + search || list.isPending || restoredKey.current === key) return;
    (selectedButton.current ?? listRegion.current)?.focus();
    restoredKey.current = key;
  }, [navigation, pathname, search, key, list.isPending]);

  function openState(id: string, destination: string): CatalogueState {
    const resume = new URLSearchParams(parameters);
    resume.set('selected', id);
    return {
      catalogueParent: { pathname, search: `?${resume}`, parent: navigation?.catalogueParent },
      focusDestination: destination,
    };
  }

  function select(id?: string) {
    const next = new URLSearchParams(parameters);
    if (id) next.set('selected', id);
    else next.delete('selected');
    setParameters(next, { preventScrollReset: true, state });
  }

  function selectRow(event: MouseEvent, id: string) {
    if (event.detail > 1) return;
    const native = event.nativeEvent;
    const moveFocus = event.detail === 0 || ('pointerType' in native && native.pointerType === 'touch');
    if (id === selected) {
      if (moveFocus) panel.current?.focus();
      return;
    }
    focusOnOpen.current = moveFocus;
    select(id);
  }

  function close() {
    (selectedButton.current ?? listRegion.current)?.focus();
    select();
  }

  const columns = isSource
    ? ['Source', 'Type', 'Sessions', 'Last observed']
    : ['Session', 'Threads', 'Exchanges', 'Last observed'];
  const fields: [string, ReactNode][] = [];
  if (item) {
    if (isSource) {
      fields.push(['Type', sourceType(item.source_type)], ['Source ID', <code>{item.id}</code>],
        ['Sessions', count(item.counts?.sessions, 'session')]);
    } else {
      fields.push(['Reported session ID', <code>{item.reported_id ?? '—'}</code>],
        ['Threads', count(item.counts?.threads, 'thread')], ['Exchanges', count(item.counts?.exchanges, 'exchange')]);
    }
    fields.push(['First observed', <Observed value={item.first_observed_at} />],
      ['Last observed', <Observed value={item.last_observed_at} />]);
    if (isSource && item.harness?.name) {
      fields.push(['Reported harness', [item.harness.name, item.harness.version].filter(Boolean).join(' ')]);
    }
  }

  return (
    <div className="dg-catalogue">
      <div className="dg-catalogue-list" ref={listRegion} tabIndex={-1} role="region" aria-label={catalogue}>
        <Stack hasGutter>
          {list.isPending && <StackItem><Loading label={`Loading ${catalogue.toLowerCase()}`} /></StackItem>}
          {list.isError && (
            <StackItem>
              <Alert isInline variant={list.error.status === 409 ? 'warning' : 'danger'} title={list.error.message}>
                {page && <Button variant="secondary" onClick={() => setPage()}>Restart list</Button>}
              </Alert>
            </StackItem>
          )}
          {list.data && (
            <StackItem>
              {rows.length ? (
                <Table aria-label={catalogue} variant="compact" gridBreakPoint="grid-md">
                  <Thead><Tr>{columns.map(column => <Th key={column}>{column}</Th>)}</Tr></Thead>
                  <Tbody>
                    {rows.map(row => {
                      const active = row.id === selected;
                      const destination = sourceUiPath(row.links?.self ?? `${url}/${row.id}`);
                      return (
                        <Tr key={row.id} {...rowProps(active)} className="dg-catalogue-row" aria-selected={active}
                          onClick={event => selectRow(event, row.id)} onDoubleClick={() => navigate(destination, { state: openState(row.id, destination) })}>
                          <Td dataLabel={columns[0]} modifier="breakWord">
                            <Button variant="link" isInline aria-expanded={active}
                              aria-controls={active ? panelId : undefined} innerRef={active ? selectedButton : undefined}>
                              {isSource ? sourceName(row) : row.reported_id ?? row.id}
                            </Button>
                          </Td>
                          <Td dataLabel={columns[1]}>
                            {isSource ? sourceType(row.source_type) : count(row.counts?.threads, 'thread')}
                          </Td>
                          <Td dataLabel={columns[2]}>
                            {isSource ? count(row.counts?.sessions, 'session') : count(row.counts?.exchanges, 'exchange')}
                          </Td>
                          <Td dataLabel={columns[3]}><Observed value={row.last_observed_at} /></Td>
                        </Tr>
                      );
                    })}
                  </Tbody>
                </Table>
              ) : <p>No {catalogue.toLowerCase()} observed.</p>}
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
        <aside key={selected} id={panelId} aria-label={details} className="dg-catalogue-panel" tabIndex={-1}
          ref={attachPanel} onKeyDown={event => {
            if (event.key === 'Escape') close();
          }}>
          <div className="dg-catalogue-panel-heading">
            <Title headingLevel="h3" size="lg">{isSource && item ? sourceName(item) : details}</Title>
            <Button variant="plain" aria-label="Close details" onClick={close}><TimesIcon /></Button>
          </div>
          {missing ? (
            <Alert isInline variant="warning" title={`Selected ${kind} is unavailable.`} />
          ) : detail.isPending ? (
            <Loading label={`Loading ${kind} details`} />
          ) : (
            <Stack hasGutter>
              {detail.isError && (
                <StackItem><Alert isInline variant="warning" title={detail.error.message} /></StackItem>
              )}
              {item && (
                <StackItem>
                  <DescriptionList isCompact>
                    {fields.map(([label, value]) => (
                      <DescriptionListGroup key={label}>
                        <DescriptionListTerm>{label}</DescriptionListTerm>
                        <DescriptionListDescription>{value}</DescriptionListDescription>
                      </DescriptionListGroup>
                    ))}
                  </DescriptionList>
                </StackItem>
              )}
              {item && openLink && (
                <StackItem>
                  <Link to={sourceUiPath(openLink)} className="pf-v5-c-button pf-m-primary"
                    state={openState(item.id, sourceUiPath(openLink))}>
                    Open {kind}
                  </Link>
                </StackItem>
              )}
            </Stack>
          )}
        </aside>
      )}
    </div>
  );
}
