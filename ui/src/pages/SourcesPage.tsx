import { useState } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import {
  Alert,
  Button,
  DescriptionList,
  DescriptionListDescription,
  DescriptionListGroup,
  DescriptionListTerm,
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

import { SourceContent, type ContentSelection } from './SourceContent';
import { NativeEntityLineage } from './SourceAnalysis';
import { SourceRaw } from './SourceRaw';
import { SourceNativeDetail, SourceNativeViews } from './SourceNative';
import { useSourceRead as useRead, sourceUiPath as uiPath, type Links, type Page, type ReadError } from '../lib/sourceRead';

type Phase = 'request' | 'response';
type HarnessClaim = { name: string; version?: string; literal: string; source: { name: string } };
type Metadata = {
  id: string;
  reported_id?: string;
  reported_phase_id?: string;
  affected_leg?: Phase;
  state?: string;
  activity?: string;
  response_state?: string;
  first_observed_at?: string;
  last_observed_at?: string;
  body_bytes?: number;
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
    <nav aria-label="Related Source views" className="pf-v5-u-display-flex pf-v5-u-gap-md">
      {names.map(([key, label]) => links[key] && <Link key={key} to={uiPath(links[key])}>{label}</Link>)}
    </nav>
  );
}

function Records({ url, heading, empty }: { url: string; heading: string; empty: string }) {
  const [nextUrl, showPage] = useState<string>();
  const query = useRead<Metadata>(nextUrl ?? url);
  if (query.isPending) return <Spinner aria-label={`Loading ${heading.toLowerCase()}`} />;
  if (query.isError) return (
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
      {(nextUrl || next) && (
        <StackItem>
          {nextUrl && <Button variant="secondary" onClick={() => showPage(undefined)}>First page</Button>}
          {next && <Button variant="secondary" onClick={() => showPage(next)}>Next page</Button>}
        </StackItem>
      )}
    </Stack>
  );
}

function Harness({ initial, firstNext }: { initial: NonNullable<Metadata['harness']>; firstNext?: string }) {
  const [nextUrl, showPage] = useState<string>();
  const query = useRead<Metadata>(nextUrl);
  const harness = query.data?.data?.harness ?? initial;
  const next = nextUrl ? query.data?.links.harness_next : firstNext;
  return (
    <details>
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

function CaptureHistory({ initial, firstNext }: { initial?: Metadata['history']; firstNext?: string }) {
  const [nextUrl, showPage] = useState<string>();
  const query = useRead<Metadata>(nextUrl);
  const history = query.data?.data?.history ?? initial;
  const next = nextUrl ? query.data?.links.history_next : firstNext;
  if (!history?.count) return null;

  return (
    <details>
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

function PhaseView({ url, contentSelection, selectContent }: {
  url: string;
  contentSelection?: ContentSelection;
  selectContent: (selection?: ContentSelection) => void;
}) {
  const query = useRead<Metadata>(url);
  if (query.isPending) return <Spinner aria-label="Loading saved phase" />;
  if (query.isError) return <Problem error={query.error} />;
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
      {links.interaction && <StackItem><Link to={uiPath(links.interaction)}>Native interaction and DG analysis</Link></StackItem>}
      <StackItem>
        <Title headingLevel="h3" size="lg">Content</Title>
        {links.content ? <SourceContent url={links.content} selection={contentSelection} select={selectContent} /> : <p>Readable content unavailable.</p>}
      </StackItem>
    </Stack>
  );
}

function Exchange({ url }: { url: string }) {
  const query = useRead<Metadata>(url);
  const { search } = useLocation();
  const [parameters, setParameters] = useSearchParams();
  const [contentSelection, setContentSelection] = useState<Partial<Record<Phase, ContentSelection>>>({});
  const selection = parameters.get('phase');
  const phases = query.data?.data?.phases;
  const defaultPhase = phases?.response.saved && !phases.request.saved ? 'response' : 'request';
  const phase = selection === 'request' || selection === 'response' ? selection : defaultPhase;
  if (query.isPending) return <Spinner aria-label="Loading exchange" />;
  if (query.isError) return <Problem error={query.error} search={search} />;
  const { data, links } = query.data;
  if (!data) return null;
  const linkedValue = parameters.get('source_value');
  const linkedItem = linkedValue?.startsWith(links[phase] + '/content/items/');
  const linkedFullValue = linkedValue?.startsWith(links[phase] + '/values/');
  const linkedSelection: ContentSelection | undefined = linkedValue && (linkedItem || linkedFullValue)
    ? { url: linkedValue, kind: linkedItem ? 'item' : 'value', title: linkedItem ? 'Captured item' : 'Full value' }
    : undefined;
  return (
    <Stack hasGutter>
      <StackItem><Title headingLevel="h2">Exchange {data.reported_id}</Title></StackItem>
      <StackItem><Related links={links} names={[[ 'source', 'Source' ], [ 'session', 'Session' ], [ 'thread', 'Thread' ], [ 'interaction', 'Native interaction' ]]} /></StackItem>
      <StackItem><CaptureHistory initial={data.history} firstNext={links.history_next} /></StackItem>
      <StackItem>
        <Tabs aria-label="Exchange phases" activeKey={phase} onSelect={(_event, key) => {
          setParameters(previous => {
            const next = new URLSearchParams(previous);
            if (key === defaultPhase) next.delete('phase');
            else if (key === 'request' || key === 'response') next.set('phase', key);
            return next;
          });
        }}>
          <Tab eventKey="request" title={<TabTitleText>Request</TabTitleText>} />
          <Tab eventKey="response" title={<TabTitleText>Response</TabTitleText>} />
        </Tabs>
        {data.phases?.[phase].saved
          ? <PhaseView key={links[phase]} url={links[phase]} contentSelection={contentSelection[phase] ?? linkedSelection}
            selectContent={item => {
              setContentSelection(previous => ({ ...previous, [phase]: item }));
              if (!item && linkedSelection) {
                const next = new URLSearchParams(parameters);
                next.delete('source_value');
                setParameters(next, { replace: true });
              }
            }} />
          : <p>{phase === 'response' ? `Response ${showState(data.response_state ?? 'waiting').toLowerCase()}.` : 'Request not observed.'}</p>}
      </StackItem>
    </Stack>
  );
}

function Detail({ url, kind }: { url: string; kind: 'source' | 'session' | 'thread' | 'diagnostic' }) {
  const query = useRead<Metadata>(url);
  if (query.isPending) return <Spinner aria-label={`Loading ${kind}`} />;
  if (query.isError) return <Problem error={query.error} />;
  const { data, links } = query.data;
  if (!data) return null;
  return (
    <Stack hasGutter>
      <StackItem><Title headingLevel="h2">{showState(kind)} {data.reported_id ?? data.reported_phase_id}</Title></StackItem>
      <StackItem>
        <Related links={links} names={[
          ['source', 'Source'], ['session', 'Session'], ['sessions', 'Sessions'],
          ['threads', 'Threads'], ['diagnostics', 'Diagnostics'], ['phase', 'Exchange'], ['interaction', 'Native interaction'],
        ]} />
      </StackItem>
      <StackItem>
        {kind === 'source' && (
          <Stack hasGutter>
            {data.harness && <StackItem><Harness key={url} firstNext={links.harness_next} initial={data.harness} /></StackItem>}
            <StackItem>
              {links.interactions && links.entities && (
                <SourceNativeViews interactionsUrl={links.interactions} entitiesUrl={links.entities} />
              )}
            </StackItem>
          </Stack>
        )}
        {kind === 'diagnostic' && (
          <Stack hasGutter>
            <StackItem><p>{data.reason?.message} {data.body_bytes?.toLocaleString()} received bytes.</p></StackItem>
            {data.activity && <StackItem><Label>{showState(data.activity)}</Label></StackItem>}
            {links.raw && <StackItem><SourceRaw url={links.raw} complete={Boolean(data.completed_at)} /></StackItem>}
            <StackItem><CaptureHistory initial={data.history} firstNext={links.history_next} /></StackItem>
          </Stack>
        )}
        {links.exchanges && <Records key={links.exchanges} url={links.exchanges} heading="Exchanges" empty="No exchanges observed." />}
      </StackItem>
    </Stack>
  );
}

export function SourcesPage() {
  const { pathname, search } = useLocation();
  const url = `/api${pathname}`;
  const parts = pathname.split('/').filter(Boolean);
  const last = parts[parts.length - 1];
  let view;
  if (parts.length === 1 || ['sessions', 'threads', 'diagnostics'].includes(last)) {
    const heading = showState(last);
    view = (
      <Stack hasGutter>
        <StackItem><Title headingLevel="h2">{heading}</Title></StackItem>
        <StackItem><Records key={url} url={url} heading={heading} empty={`No ${last} observed.`} /></StackItem>
      </Stack>
    );
  } else if (parts.length === 4 && ['interactions', 'entities'].includes(parts[2])) {
    view = <SourceNativeDetail key={url} url={url} />;
  } else if (parts.length === 3 && ['interactions', 'entities'].includes(last)) {
    view = <Detail key={url} url={url.slice(0, url.lastIndexOf('/'))} kind="source" />;
  } else if (parts[parts.length - 2] === 'exchanges') {
    view = <Exchange key={`${parts[1]}/${last}`} url={url} />;
  } else if (parts[2] === 'entities' && parts[4] === 'analysis' && last === 'lineage') {
    view = <NativeEntityLineage url={url + search} />;
  } else {
    const section = parts[parts.length - 2];
    const kind = section === 'sessions' ? 'session' : section === 'threads' ? 'thread' : section === 'diagnostics' ? 'diagnostic' : 'source';
    view = <Detail key={url} url={url} kind={kind} />;
  }
  return <PageSection>{view}</PageSection>;
}
