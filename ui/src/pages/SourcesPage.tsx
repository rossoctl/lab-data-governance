import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, Navigate, useLocation, useNavigate, useNavigationType, useSearchParams } from 'react-router-dom';
import {
  Alert,
  Button,
  DescriptionList,
  DescriptionListDescription,
  DescriptionListGroup,
  DescriptionListTerm,
  Flex,
  Label,
  PageSection,
  Spinner,
  Stack,
  StackItem,
  Tab,
  Tabs,
  TabTitleText,
  Title,
} from '@patternfly/react-core';
import { Table, Tbody, Td, Th, Thead, Tr } from '@patternfly/react-table';

import { BackToCatalogue, SourceCatalogue } from './SourceCatalogue';
import { SourceCaptures } from './SourceCaptures';
import { SourceContent, type ContentSelection } from './SourceContent';
import { NativeEntityLineage } from './SourceAnalysis';
import { SourceRaw } from './SourceRaw';
import { SourceEntitiesView, SourceNativeDetail, SourceNativeViews, SourceSessionFlow, SourceSessionView } from './SourceNative';
import { useSourceLive } from '../lib/sourceLive';
import { sourceName, type CatalogueItem, useSourcePage, useSourcePageDisclosure, useSourceRead as useRead, sourceUiPath as uiPath, type Links, type Page, type ReadError } from '../lib/sourceRead';

type Phase = 'request' | 'response';
type HarnessClaim = { name: string; version?: string; literal: string; source: { name: string } };
type Metadata = {
  id: string;
  reported_id?: string;
  reported_phase_id?: string;
  producer_instance_id?: string;
  affected_leg?: Phase;
  state?: string;
  activity?: string;
  response_state?: string;
  first_observed_at?: string;
  last_observed_at?: string;
  body_bytes?: number;
  raw?: { availability: 'retained' | 'removed' };
  completed_at?: string | null;
  transport_eof_observed?: boolean;
  parsing_eligible?: boolean;
  history?: { items: { kind: string; observed_at: string }[]; count: number };
  capture_mode?: string;
  native_leg?: boolean;
  reason?: { message: string };
  counts?: Record<string, number>;
  phases?: Record<Phase, { saved: boolean; native_leg: boolean }>;
  interpretation?: { status: string; projection: string; analysis: string };
  permission?: { state: string };
  metadata?: { method: string; url: string; status_code?: number; headers: Record<string, string[]> };
  harness?: {
    state: string;
    name?: string;
    version?: string;
    claims: { count: number; items: HarnessClaim[]; page: Page };
  };
  links?: Links;
};
function showState(state: string): string {
  return state.replace(/_/g, ' ').replace(/^./, character => character.toUpperCase());
}

function Problem({ error, search }: { error: ReadError; search?: string }) {
  return (
    <Alert isInline variant={error.status === 409 ? 'warning' : 'danger'} title={error.message}>
      {error.links?.current && <Link to={uiPath(error.links.current, search)}>Open current address</Link>}
    </Alert>
  );
}

function Related({ links, names }: { links: Links; names: [string, string][] }) {
  return (
    <Flex component="nav" aria-label="Related Source views" gap={{ default: 'gapMd' }}>
      {names.map(([key, label]) => links[key] && <Link key={key} to={uiPath(links[key])}>{label}</Link>)}
    </Flex>
  );
}

function Records({ url, heading, empty }: { url: string; heading: string; empty: string }) {
  const [nextUrl, showPage] = useSourcePage(url, 'catalogue_page');
  const query = useRead<Metadata>(nextUrl ?? url);
  if (query.isPending) return <Spinner aria-label={`Loading ${heading.toLowerCase()}`} />;
  if (query.isError && !query.data) return (
    <Stack hasGutter>
      <StackItem><Problem error={query.error} /></StackItem>
      {nextUrl && <StackItem><Button variant="secondary" onClick={() => showPage(undefined)}>Restart list</Button></StackItem>}
    </Stack>
  );
  const items = query.data.items ?? [];
  const next = query.data.links.next;
  return (
    <Stack hasGutter>
      <StackItem>
        {items.length ? (
          <Table aria-label={heading} variant="compact">
            <Thead><Tr><Th>{heading}</Th><Th>Summary</Th><Th>Last observed</Th></Tr></Thead>
            <Tbody>
              {items.map(item => (
                <Tr key={item.id}>
                  <Td dataLabel={heading}>
                    {item.links?.self
                      ? <Link to={uiPath(item.links.self)}>{item.reported_id ?? item.reported_phase_id ?? item.id}</Link>
                      : item.reported_id ?? item.id}
                  </Td>
                  <Td dataLabel="Summary">
                    {item.response_state && <Label>{showState(item.response_state)}</Label>}
                    {item.state && <Label>{showState(item.state)}</Label>}
                    {item.counts && !item.phases && <span>{item.counts.exchanges} exchanges</span>}
                  </Td>
                  <Td dataLabel="Last observed">{item.last_observed_at ? new Date(item.last_observed_at).toLocaleString() : '—'}</Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        ) : <p>{empty}</p>}
      </StackItem>
      {query.isError && <StackItem><Problem error={query.error} /></StackItem>}
      {(nextUrl || next) && (
        <StackItem>
          {nextUrl && <Button variant="secondary" onClick={() => showPage(undefined)}>First page</Button>}
          {next && <Button variant="secondary" onClick={() => showPage(next)}>Next page</Button>}
        </StackItem>
      )}
    </Stack>
  );
}

function Harness({ url, initial, firstNext }: {
  url: string;
  initial: NonNullable<Metadata['harness']>;
  firstNext?: string;
}) {
  const [nextUrl, showPage] = useSourcePage(url, 'harness_page');
  const disclosure = useSourcePageDisclosure(nextUrl);
  const query = useRead<Metadata>(nextUrl);
  const harness = query.data?.data?.harness ?? initial;
  const next = nextUrl ? query.data?.links.harness_next : firstNext;
  return (
    <details ref={disclosure}>
      <summary>Reported harness · {showState(harness.state)}{harness.name ? ` · ${harness.name} ${harness.version ?? ''}` : ''}</summary>
      {nextUrl && query.isError && <Problem error={query.error} />}
      {nextUrl && query.isPending && <Spinner aria-label="Loading harness claims" />}
      {harness.claims.items.length > 0 && (
        <ul>{harness.claims.items.map(claim => (
          <li key={`${claim.source.name}:${claim.literal}`}>{claim.literal} ({claim.source.name})</li>
        ))}</ul>
      )}
      {nextUrl && <Button variant="secondary" onClick={() => showPage(undefined)}>First claims</Button>}
      {next && <Button variant="secondary" onClick={() => showPage(next)}>More claims</Button>}
    </details>
  );
}

function CaptureHistory({ url, initial, firstNext }: {
  url: string;
  initial?: Metadata['history'];
  firstNext?: string;
}) {
  const [nextUrl, showPage] = useSourcePage(url, 'history_page');
  const disclosure = useSourcePageDisclosure(nextUrl);
  const query = useRead<Metadata>(nextUrl);
  const history = query.data?.data?.history ?? initial;
  const next = nextUrl ? query.data?.links.history_next : firstNext;
  if (!history?.count) return null;

  return (
    <details ref={disclosure}>
      <summary>Capture history ({history.count})</summary>
      {nextUrl && query.isError && <Problem error={query.error} />}
      {nextUrl && query.isPending && <Spinner aria-label="Loading capture history" />}
      <ul>
        {history.items.map((event, index) => (
          <li key={`${event.kind}:${event.observed_at}:${index}`}>
            {showState(event.kind)} · <time dateTime={event.observed_at}>{new Date(event.observed_at).toLocaleString()}</time>
          </li>
        ))}
      </ul>
      {nextUrl && <Button variant="secondary" onClick={() => showPage(undefined)}>First observations</Button>}
      {next && <Button variant="secondary" onClick={() => showPage(next)}>More observations</Button>}
    </details>
  );
}

function PhaseView({ url, phase, contentSelection, selectContent, sourceCapture }: {
  url: string;
  phase: Phase;
  contentSelection?: ContentSelection;
  selectContent: (selection?: ContentSelection) => void;
  sourceCapture?: boolean;
}) {
  const query = useRead<Metadata>(url, { stayVisible: true });
  if (query.isPending) return <Spinner aria-label="Loading saved phase" />;
  if (query.isError && !query.data) return <Problem error={query.error} />;
  const { data, links } = query.data;
  if (!data) return null;
  const fields: [string, string | number | undefined][] = [
    ['Capture mode', data.capture_mode && showState(data.capture_mode)],
    ['Cortex permission', data.permission && showState(data.permission.state)],
    ['Received bytes', data.body_bytes],
    ['Transport EOF', data.transport_eof_observed === undefined ? undefined : data.transport_eof_observed ? 'Observed' : 'Not observed'],
    ['Provider status', data.metadata?.status_code || undefined],
    ['Parsing', data.parsing_eligible === false ? 'Awaiting capture end' : data.interpretation?.status && showState(data.interpretation.status)],
    ['DG analysis', data.interpretation?.analysis && showState(data.interpretation.analysis)],
  ];
  return (
    <Stack hasGutter>
      <StackItem>
        <Label>Saved phase</Label>{' '}
        <Label>{data.native_leg ? 'Native leg available' : 'Native leg unavailable'}</Label>{' '}
        {data.activity && <Label>{showState(data.activity)}</Label>}
      </StackItem>
      <StackItem>
        <DescriptionList isHorizontal isCompact>
          {fields.map(([label, value]) => value !== undefined && (
            <DescriptionListGroup key={label}>
              <DescriptionListTerm>{label}</DescriptionListTerm>
              <DescriptionListDescription>{value}</DescriptionListDescription>
            </DescriptionListGroup>
          ))}
        </DescriptionList>
      </StackItem>
      {data.metadata && (
        <StackItem>
          <details>
            <summary>Captured HTTP metadata</summary>
            <p style={{ overflowWrap: 'anywhere' }}>{data.metadata.method} {data.metadata.url}</p>
            <ul>
              {Object.entries(data.metadata.headers).map(([name, values]) => (
                <li key={name} style={{ overflowWrap: 'anywhere' }}>{name}: {values.join(', ')}</li>
              ))}
            </ul>
          </details>
        </StackItem>
      )}
      {links.raw && (
        <StackItem><SourceRaw url={links.raw_diagnostic ?? links.raw} complete={Boolean(data.completed_at)} /></StackItem>
      )}
      {sourceCapture && links.diagnostic && <StackItem><Link to={uiPath(links.diagnostic)}>Capture evidence</Link></StackItem>}
      {sourceCapture && links.context_phase && <StackItem><Link to={uiPath(links.context_phase)}>Open phase in session</Link></StackItem>}
      {links.interaction && <StackItem><Link to={uiPath(links.interaction)}>Native interaction and DG analysis</Link></StackItem>}
      <StackItem>
        <Title headingLevel="h3" size="lg">Content</Title>
        {data.raw?.availability === 'removed' ? <p>Captured content was removed.</p> : links.content ? <SourceContent url={links.content} phase={phase} selection={contentSelection} select={selectContent} /> : <p>Readable content unavailable.</p>}
      </StackItem>
    </Stack>
  );
}

function exchangeSelection(
  linkedValue: string | null, url: string, phase: Phase, sourceCapture?: boolean,
): ContentSelection | undefined {
  if (!linkedValue) return undefined;
  const path = linkedValue.split('?', 1)[0];
  const leg = `${url}/${phase}`;
  let suffix: string;
  if (sourceCapture) {
    if (!path.startsWith(leg + '/')) return undefined;
    suffix = path.slice(leg.length);
  } else {
    // Nested addresses can move when the request supplies the exchange context.
    const source = url.split('/').slice(0, 4).join('/');
    const exchange = url.split('/').at(-1);
    const parts = path.startsWith(source + '/') ? path.slice(source.length + 1).split('/') : [];
    const inExchange = parts[0] === 'sessions' && parts[2] === 'threads' &&
      parts[4] === 'exchanges' && parts[5] === exchange && parts[6] === phase &&
      [parts[1], parts[3]].every(id => /^[a-f0-9]{32}$/.test(id));
    if (!inExchange) return undefined;
    suffix = '/' + parts.slice(7).join('/');
  }
  if (/^\/content\/items\/[a-f0-9]{64}$/.test(suffix)) return { url: linkedValue, kind: 'item' };
  if (/^\/values\/[a-f0-9]{64}$/.test(suffix)) return { url: linkedValue, kind: 'value' };
  return undefined;
}

function Exchange({ url, sourceCapture }: { url: string; sourceCapture?: boolean }) {
  const query = useRead<Metadata>(url, { stayVisible: true });
  const { search, state } = useLocation();
  const navigate = useNavigate();
  const [parameters, setParameters] = useSearchParams();
  const selection = parameters.get('phase');
  const [initialPhase, setInitialPhase] = useState<Phase>();
  const moved = query.error?.code === 'context_changed' ? query.error.links?.current : undefined;
  const source = url.split('/').slice(0, 4).join('/');
  const exchange = url.split('/').at(-1);
  const phases = query.data?.data?.phases;
  const observedPhase = phases?.response.saved && !phases.request.saved ? 'response' : 'request';
  useEffect(() => {
    if (!sourceCapture && phases) setInitialPhase(previous => previous ?? observedPhase);
  }, [sourceCapture, phases, observedPhase]);
  const defaultPhase = sourceCapture ? observedPhase : initialPhase ?? observedPhase;
  useEffect(() => {
    if (!sourceCapture || !phases || selection === 'request' || selection === 'response') return;
    const current = new URLSearchParams(parameters);
    current.set('phase', observedPhase);
    setParameters(current, { replace: true, preventScrollReset: true, state });
  }, [sourceCapture, phases, selection, parameters, observedPhase, setParameters, state]);
  const phase = selection === 'request' || selection === 'response' ? selection : defaultPhase;
  useEffect(() => {
    if (moved && moved.startsWith(source + '/sessions/') && moved.endsWith('/exchanges/' + exchange)) {
      const current = new URLSearchParams(search);
      if (initialPhase) current.set('phase', phase);
      const next = current.toString();
      navigate(uiPath(moved, next ? '?' + next : ''), { replace: true, preventScrollReset: true });
    }
  }, [moved, source, exchange, search, initialPhase, phase, navigate]);
  if (query.isPending) return <Spinner aria-label="Loading exchange" />;
  if (query.isError && !query.data) return <Problem error={query.error} search={search} />;
  const { data, links } = query.data;
  if (!data) return null;
  const valueParameter = `${phase}_source_value`;
  const legacySelection = exchangeSelection(parameters.get('source_value'), url, phase, sourceCapture);
  const linkedSelection = exchangeSelection(parameters.get(valueParameter), url, phase, sourceCapture) ?? legacySelection;
  return (
    <Stack hasGutter>
      <StackItem><Title headingLevel={sourceCapture ? 'h3' : 'h2'}>Exchange {data.reported_id}</Title></StackItem>
      {sourceCapture && <StackItem><p>Producer instance {data.producer_instance_id}</p></StackItem>}
      {(links.session || links.thread || links.interaction || !sourceCapture) && (
        <StackItem>
          <Related links={links} names={sourceCapture
            ? [['session', 'Session'], ['thread', 'Thread'], ['interaction', 'Native interaction']]
            : [['source', 'Source'], ['session', 'Session'], ['thread', 'Thread'], ['interaction', 'Native interaction']]} />
        </StackItem>
      )}
      <StackItem><CaptureHistory url={url} initial={data.history} firstNext={links.history_next} /></StackItem>
      <StackItem>
        <Tabs aria-label="Exchange phases" activeKey={phase} onSelect={(_event, key) => {
          if ((key === 'request' || key === 'response') && key !== phase) {
            const next = new URLSearchParams(parameters);
            next.set('phase', key);
            setParameters(next, { state });
          }
        }}>
          <Tab eventKey="request" title={<TabTitleText>Request</TabTitleText>} />
          <Tab eventKey="response" title={<TabTitleText>Response</TabTitleText>} />
        </Tabs>
        {data.phases?.[phase].saved
          ? <PhaseView key={phase} url={links[phase]} phase={phase} contentSelection={linkedSelection} sourceCapture={sourceCapture}
            selectContent={item => {
              const next = new URLSearchParams(parameters);
              if (legacySelection) next.delete('source_value');
              if (item) {
                next.set('phase', phase);
                next.set(valueParameter, item.url);
              } else {
                next.delete(valueParameter);
              }
              setParameters(next, { state });
            }} />
          : <p>{phase === 'response' ? `Response ${showState(data.response_state ?? 'waiting').toLowerCase()}.` : 'Request not observed.'}</p>}
      </StackItem>
    </Stack>
  );
}

function DestinationTitle({ children }: { children: ReactNode }) {
  const { pathname, state } = useLocation();
  const navigation = useNavigationType();
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (navigation === 'PUSH' && state?.focusDestination === pathname) title.current?.focus();
  }, [navigation, pathname, state]);
  return <h2 className="pf-v5-c-title pf-m-xl dg-source-view-title" tabIndex={-1} ref={title}>{children}</h2>;
}

function SourceDestination({ url, native, captures }: { url: string; native: boolean; captures: boolean }) {
  const query = useRead<CatalogueItem & Metadata>(url);
  const { pathname, search, state } = useLocation();
  if (query.isPending) return <Spinner aria-label="Loading source" />;
  if (query.isError && !query.data) return <Problem error={query.error} />;
  const { data, links } = query.data;
  if (!data) return null;
  const sessions = links.sessions ?? `${url}/sessions`;
  const capturesUrl = links.captures ?? `${url}/captures`;
  const parameters = new URLSearchParams(search);
  const nativeTab = parameters.get('native_view');
  const entityPath = pathname.replace(/\/$/, '') === uiPath(links.entities ?? `${url}/entities`);
  const viewingEntities = nativeTab === 'entities' ||
    ((entityPath || parameters.has('entities_page')) &&
      !['interactions', 'graph', 'diagram'].includes(nativeTab ?? ''));
  const navigation: [string | undefined, string, boolean][] = [
    [links.self ?? url, 'Sessions', !native && !captures],
    [links.entities, 'Entities', native && viewingEntities],
    [capturesUrl, 'Captures', captures],
  ];
  return (
    <Stack hasGutter>
      <StackItem><DestinationTitle>{sourceName(data)}</DestinationTitle></StackItem>
      <StackItem><BackToCatalogue to="/sources" kind="source" /></StackItem>
      <StackItem>
        <Flex component="nav" aria-label="Source views" className="dg-source-view-nav" gap={{ default: 'gapMd' }}>
          {navigation.map(([link, label, current]) => link && (
            <Link key={label} to={uiPath(link)} state={state} aria-current={current ? 'page' : undefined}>{label}</Link>
          ))}
        </Flex>
      </StackItem>
      {query.isError && <StackItem><Problem error={query.error} /></StackItem>}
      {captures ? (
        <StackItem><SourceCaptures url={capturesUrl} renderExchange={exchange => <Exchange url={exchange} sourceCapture />} /></StackItem>
      ) : native ? (
        <>
          {data.harness && <StackItem><Harness key={url} url={url} initial={data.harness} firstNext={links.harness_next} /></StackItem>}
          {links.entities && viewingEntities ? (
            <StackItem><SourceEntitiesView url={links.entities} legacyInteractionsUrl={links.interactions} /></StackItem>
          ) : links.interactions && links.entities && (
            <StackItem>
              <SourceNativeViews interactionsUrl={links.interactions} entitiesUrl={links.entities} sessionsUrl={links.sessions} />
            </StackItem>
          )}
        </>
      ) : (
        <StackItem><SourceCatalogue url={sessions} kind="session" /></StackItem>
      )}
    </Stack>
  );
}

function SessionDestination({ url, source, tab }: {
  url: string;
  source: string;
  tab: 'threads' | 'entities' | 'interactions' | 'graph' | 'diagram';
}) {
  const sourceQuery = useRead<CatalogueItem>(source);
  const query = useRead<Metadata>(url);
  const { state } = useLocation();
  if (query.isPending) return <Spinner aria-label="Loading session" />;
  if (query.isError && !query.data) return <Problem error={query.error} />;
  const { data, links } = query.data;
  if (!data) return null;
  const interactions = links.interactions ?? `${url}/interactions`;
  const entities = links.entities ?? `${url}/entities`;
  const owningSource = sourceQuery.data?.data;
  return (
    <Stack hasGutter>
      <StackItem><DestinationTitle>Session {data.reported_id}</DestinationTitle></StackItem>
      {owningSource && <StackItem>{sourceName(owningSource)}</StackItem>}
      <StackItem><BackToCatalogue to={uiPath(links.source ?? source)} kind="session" /></StackItem>
      <StackItem>
        <Flex component="nav" aria-label="Session views" className="dg-source-view-nav" gap={{ default: 'gapMd' }}>
          <Link to={uiPath(links.self ?? url)} state={state} aria-current={tab === 'threads' ? 'page' : undefined}>Threads</Link>
          <Link to={uiPath(entities)} state={state} aria-current={tab === 'entities' ? 'page' : undefined}>Entities</Link>
          <Link to={uiPath(interactions)} state={state} aria-current={tab === 'interactions' ? 'page' : undefined}>Interactions</Link>
          <Link to={uiPath(url + '/graph')} state={state} aria-current={tab === 'graph' ? 'page' : undefined}>Graph</Link>
          <Link to={uiPath(url + '/diagram')} state={state} aria-current={tab === 'diagram' ? 'page' : undefined}>Diagram</Link>
        </Flex>
      </StackItem>
      {query.isError && <StackItem><Problem error={query.error} /></StackItem>}
      <StackItem>
        {tab === 'threads' && <SourceCatalogue url={links.threads ?? `${url}/threads`} kind="thread" />}
        {tab === 'entities' && <SourceEntitiesView url={entities} />}
        {tab === 'interactions' && <SourceSessionView url={interactions} source={source} />}
        {(tab === 'graph' || tab === 'diagram') && (
          <SourceSessionFlow url={links.flow ?? url + '/flow'} session={url} view={tab} />
        )}
      </StackItem>
    </Stack>
  );
}

function Detail({ url, kind }: { url: string; kind: 'thread' | 'diagnostic' }) {
  const query = useRead<Metadata>(url);
  if (query.isPending) return <Spinner aria-label={`Loading ${kind}`} />;
  if (query.isError && !query.data) return <Problem error={query.error} />;
  const { data, links } = query.data;
  if (!data) return null;
  return (
    <Stack hasGutter>
      <StackItem><DestinationTitle>{showState(kind)} {data.reported_id ?? data.reported_phase_id}</DestinationTitle></StackItem>
      <StackItem>
        <Related links={links} names={[
          ['source', 'Source'], ['session', 'Session'], ['sessions', 'Sessions'],
          ['threads', 'Threads'], ['diagnostics', 'Diagnostics'], ['phase', 'Exchange'], ['interaction', 'Native interaction'],
        ]} />
      </StackItem>
      <StackItem>
        {kind === 'diagnostic' && (
          <Stack hasGutter>
            <StackItem><p>{data.reason?.message} {data.body_bytes?.toLocaleString()} received bytes.</p></StackItem>
            {data.activity && <StackItem><Label>{showState(data.activity)}</Label></StackItem>}
            {links.raw && <StackItem><SourceRaw url={links.raw} complete={Boolean(data.completed_at)} /></StackItem>}
            <StackItem><CaptureHistory url={url} initial={data.history} firstNext={links.history_next} /></StackItem>
          </Stack>
        )}
        {links.exchanges && <Records key={links.exchanges} url={links.exchanges} heading="Exchanges" empty="No exchanges observed." />}
      </StackItem>
    </Stack>
  );
}

export function SourcesPage() {
  const { pathname, search, state } = useLocation();
  const url = `/api${pathname}`;
  const parts = pathname.split('/').filter(Boolean);
  const last = parts[parts.length - 1];
  const exchangeUrl = parts.length === 8 && parts[2] === 'sessions' && parts[4] === 'threads' &&
    parts[6] === 'exchanges' ? url : undefined;
  const { mode, last: refreshed, fetching, stale, unavailable } = useSourceLive(
    parts.length > 1 ? `/api/sources/${parts[1]}` : '/api/sources', exchangeUrl,
  );
  const source = `/api/sources/${parts[1]}`;
  let view;
  if (parts.length === 1) {
    view = (
      <Stack hasGutter>
        <StackItem><Title headingLevel="h2">Sources</Title></StackItem>
        <StackItem><SourceCatalogue url="/api/sources" kind="source" /></StackItem>
      </Stack>
    );
  } else if (parts.length === 2 || (parts.length === 3 && ['sessions', 'interactions', 'entities', 'captures'].includes(last))) {
    const parameters = new URLSearchParams(search);
    // The old source landing held the native tabs and the pinned session tree.
    const legacyNative = parts.length === 2 &&
      ['native_view', 'session', 'record', 'interaction_order', 'interactions_page', 'entities_page']
        .some(parameter => parameters.has(parameter));
    const captures = parts.length === 3 && last === 'captures';
    const native = legacyNative || (parts.length === 3 && !captures && last !== 'sessions');
    view = parts.length === 2 && !legacyNative
      ? <Navigate to={uiPath(source, search)} state={state} replace />
      : <SourceDestination key={source} url={source} native={native} captures={captures} />;
  } else if (parts[2] === 'sessions' &&
    (parts.length === 4 || (parts.length === 5 && ['threads', 'entities', 'interactions', 'graph', 'diagram'].includes(last)))) {
    const session = `${source}/sessions/${parts[3]}`;
    const parameters = new URLSearchParams(search);
    const legacySelection = parts.length === 4 && (parameters.has('record') || parameters.has('session_interactions_page'));
    const tab = parts.length === 5 && (last === 'entities' || last === 'interactions' || last === 'graph' || last === 'diagram')
      ? last : 'threads';
    view = parts.length === 4
      ? <Navigate to={uiPath(legacySelection ? `${session}/interactions` : session, search)} state={state} replace />
      : <SessionDestination key={session} url={session} source={source} tab={tab} />;
  } else if (parts.length === 7 && parts[2] === 'sessions' && parts[4] === 'threads' && last === 'exchanges') {
    view = <Detail key={url} url={url.slice(0, -'/exchanges'.length)} kind="thread" />;
  } else if (last === 'diagnostics') {
    const heading = showState(last);
    view = (
      <Stack hasGutter>
        <StackItem><Title headingLevel="h2">{heading}</Title></StackItem>
        {last === 'diagnostics' && <StackItem><Link to={uiPath(source)}>Source</Link></StackItem>}
        <StackItem><Records key={url} url={url} heading={heading} empty={`No ${last} observed.`} /></StackItem>
      </Stack>
    );
  } else if ((parts.length === 4 && ['interactions', 'entities'].includes(parts[2])) ||
    (parts.length === 6 && parts[2] === 'sessions' && ['entities', 'interactions'].includes(parts[4]))) {
    view = <SourceNativeDetail key={url} url={url} />;
  } else if (exchangeUrl) {
    view = <Exchange key={`${parts[1]}/${last}`} url={url} />;
  } else if (parts[2] === 'entities' && parts[4] === 'analysis' && last === 'lineage') {
    view = <NativeEntityLineage url={url + search} />;
  } else {
    const section = parts.at(-2);
    const kind = section === 'threads' ? 'thread' : 'diagnostic';
    view = <Detail key={url} url={url} kind={kind} />;
  }
  return (
    <PageSection>
      <div aria-label="Source refresh" role="status" className="pf-v5-u-mb-md">
        <Label color={mode === 'Live' ? 'green' : 'grey'}>{mode}</Label>{' '}
        {!!fetching && !!refreshed && <Label color="blue">Updating</Label>}{' '}
        {!!stale && <Label color="orange">Stale</Label>}{' '}
        {!!unavailable && <Label color="orange">Unavailable</Label>}{' '}
        {!!refreshed && <>Last refresh <time dateTime={new Date(refreshed).toISOString()}>{new Date(refreshed).toLocaleTimeString()}</time></>}
      </div>
      {view}
    </PageSection>
  );
}
