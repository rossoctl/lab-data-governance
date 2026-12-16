import { useEffect, useRef, type ReactNode } from 'react';
import { Link, useLocation, useNavigate, useNavigationType, useSearchParams } from 'react-router-dom';
import {
  Alert, Button, DescriptionList, DescriptionListDescription, DescriptionListGroup, DescriptionListTerm,
  Flex, Skeleton, Stack, StackItem, Title,
} from '@patternfly/react-core';
import { TimesIcon } from '@patternfly/react-icons';
import { Table, Tbody, Td, Th, Thead, Tr } from '@patternfly/react-table';

import { rowProps } from '../components/flow/rowChrome';
import { sourceName, sourceUiPath, useSourcePage, useSourceRead, type CatalogueItem } from '../lib/sourceRead';

import { useCataloguePanel } from './useCataloguePanel';

const PAGE_PARAMETER = 'catalogue_page';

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
  const parentPath = parent && sourceUiPath(parent.pathname.replace(/\/$/, ''));
  const address = parentPath === to && parent ? parentPath + parent.search : undefined;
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

export function SourceCatalogue({ url, kind }: { url: string; kind: 'source' | 'session' | 'thread' }) {
  const isSource = kind === 'source';
  const isThread = kind === 'thread';
  const label = { source: 'Source', session: 'Session', thread: 'Thread' }[kind];
  const catalogue = label + 's';
  const details = label + ' details';
  const panelId = 'source-catalogue-details';
  const navigate = useNavigate();
  const { pathname, search, key, state } = useLocation();
  const historyTraversal = useNavigationType() === 'POP';
  const navigation = state as CatalogueState | null;
  const [parameters, setParameters] = useSearchParams();
  const [page, setPage] = useSourcePage(url, PAGE_PARAMETER);
  const list = useSourceRead<CatalogueItem>(page ?? url);
  const selected = parameters.get('selected');
  const validSelection = selected && (isSource
    ? selected !== 'events' && /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(selected)
    : /^[a-f0-9]{32}$/.test(selected));
  const detail = useSourceRead<CatalogueItem>(validSelection ? `${url}/${selected}` : undefined);
  const missing = !validSelection || detail.error?.status === 404 || detail.error?.status === 410 ||
    (detail.isSuccess && !detail.data.data);
  const item = missing ? undefined : detail.data?.data;
  const openLink = isThread ? detail.data?.links.exchanges : detail.data?.links.self;
  const rows = list.data?.items ?? [];
  const next = list.isError ? undefined : list.data?.links.next;
  const { selectedButton, listRegion, attachPanel, focusList, selectRow } = useCataloguePanel();
  const restoredKey = useRef<string>();
  const restoreFocus = navigation?.restoreCatalogueFocus === pathname + search ||
    (historyTraversal && Boolean(validSelection));
  const staleSelection = page && validSelection && list.error?.status === 409 && list.error.code === 'read_changed';
  const recoveryUrl = staleSelection && item ? `${page}&restore=${encodeURIComponent(selected)}` : undefined;
  const recovery = useSourceRead<CatalogueItem>(recoveryUrl, { onDemand: true });

  useEffect(() => {
    if (list.isPending || list.isFetching || (staleSelection && detail.isPending)) return;
    if (recoveryUrl) {
      if (recovery.isPending) return;
      const current = recovery.data?.links.current;
      if (current && current !== page) {
        const next = new URLSearchParams(parameters);
        next.set(PAGE_PARAMETER, current);
        setParameters(next, {
          replace: true, preventScrollReset: true,
          state: restoreFocus ? { ...navigation, restoreCatalogueFocus: `${pathname}?${next}` } : state,
        });
        return;
      }
    }
    if (restoreFocus && restoredKey.current !== key) {
      focusList();
      restoredKey.current = key;
    }
  }, [list.isPending, list.isFetching, staleSelection, detail.isPending, recoveryUrl, recovery.isPending, recovery.data,
    page, parameters, setParameters, restoreFocus, navigation, state, pathname, key, focusList]);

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

  function close() {
    focusList();
    select();
  }

  const columns = {
    source: ['Type', 'Sessions'],
    session: ['Threads', 'Exchanges'],
    thread: ['Exchanges'],
  }[kind];
  const fields: [string, ReactNode][] = [];
  if (item) {
    if (isSource) {
      fields.push(['Type', sourceType(item.source_type)], ['Source ID', <code>{item.id}</code>],
        ['Sessions', count(item.counts?.sessions, 'session')]);
    } else {
      fields.push([`Reported ${kind} ID`, <code>{item.reported_id ?? '—'}</code>]);
      if (!isThread) fields.push(['Threads', count(item.counts?.threads, 'thread')]);
      fields.push(['Exchanges', count(item.counts?.exchanges, 'exchange')]);
    }
    fields.push(['First observed', <Observed value={item.first_observed_at} />],
      ['Last observed', <Observed value={item.last_observed_at} />]);
    if (isThread && item.parent_thread_id) {
      fields.push(['Parent thread', <code>{item.parent_thread_id}</code>]);
    }
    if (isSource && item.harness) {
      const harness = item.harness;
      const observations = harness.name ? [harness] : harness.claims?.items ?? [];
      const labels = [...new Set(observations.map(({ name, version }) => [name, version].filter(Boolean).join(' ')))];
      if (labels.length) {
        fields.push(['Reported harness', labels.length === 1 ? labels[0] : (
          <ul>{labels.map(label => <li key={label}>{label}</li>)}</ul>
        )]);
      }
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
                  <Thead><Tr><Th>{label}</Th>{columns.map(column => <Th key={column}>{column}</Th>)}<Th>Last observed</Th></Tr></Thead>
                  <Tbody>
                    {rows.map(row => {
                      const active = row.id === selected;
                      const destination = sourceUiPath(row.links?.self ?? `${url}/${row.id}`);
                      return (
                        <Tr key={row.id} {...rowProps(active)} className="dg-catalogue-row" aria-selected={active}
                          onClick={event => selectRow(event, active, () => select(row.id))}
                          onDoubleClick={isThread ? undefined : () => navigate(destination, { state: openState(row.id, destination) })}>
                          <Td dataLabel={label} modifier="breakWord">
                            <Button variant="link" isInline aria-expanded={active}
                              aria-controls={active ? panelId : undefined} innerRef={active ? selectedButton : undefined}>
                              {isSource ? sourceName(row) : (isThread ? row.agent_name : undefined) ?? row.reported_id ?? row.id}
                            </Button>
                          </Td>
                          {!isThread && (
                            <Td dataLabel={columns[0]}>
                              {isSource ? sourceType(row.source_type) : count(row.counts?.threads, 'thread')}
                            </Td>
                          )}
                          <Td dataLabel={columns.at(-1)}>
                            {isSource ? count(row.counts?.sessions, 'session') : count(row.counts?.exchanges, 'exchange')}
                          </Td>
                          <Td dataLabel="Last observed"><Observed value={row.last_observed_at} /></Td>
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
                    {isThread ? 'View exchanges' : `Open ${kind}`}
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
